import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as quote_app  # noqa: E402


class FakeAPI:
    """A real HTTP server on localhost that behaves like (or unlike) the quotes API."""

    def __init__(self):
        self.mode = "ok"
        self.quotes = [{"id": 1, "quote": "Stay hungry.", "author": "Steve"}]
        self.calls = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                outer.calls += 1
                mode = outer.mode
                if mode == "slow":
                    time.sleep(3)
                if mode == "500":
                    self.send_response(500)
                    self.end_headers()
                    return
                if mode == "badjson":
                    body = b"<html>not json</html>"
                elif mode == "missing":
                    body = json.dumps({"id": 1}).encode()
                elif mode == "wrongtype":
                    body = json.dumps({"quote": 123, "author": ["x"]}).encode()
                elif mode == "huge":
                    body = json.dumps({"quote": "x" * 200000, "author": "A"}).encode()
                else:
                    quote = outer.quotes[(outer.calls - 1) % len(outer.quotes)]
                    body = json.dumps(quote).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:%d/quotes/random" % self.server.server_address[1]
        threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.02), daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class QuoteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "test.db")
        self.api = FakeAPI()
        self.client = self.make_client()

    def tearDown(self):
        self.api.stop()
        self.tmp.cleanup()

    def make_client(self, url=None):
        return quote_app.create_app({
            "DATABASE": self.db,
            "QUOTE_API_URL": url or self.api.url,
            "API_TIMEOUT": (1, 1),
        }).test_client()

    def history(self, client=None):
        return (client or self.client).get("/history").get_json()

    # ---- happy path ----
    def test_home_page_loads(self):
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_new_quote_is_shown_and_saved(self):
        res = self.client.post("/quote")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["quote"]["text"], "Stay hungry.")
        self.assertEqual(data["quote"]["author"], "Steve")
        self.assertTrue(data["saved"])
        self.assertEqual(len(data["history"]), 1)
        self.assertIn("fetched_at", data["history"][0])

    def test_backend_calls_the_api_not_the_browser(self):
        self.client.post("/quote")
        self.assertEqual(self.api.calls, 1)

    def test_timeout_is_passed_to_requests(self):
        class Resp:
            content = b'{"quote": "Q", "author": "A"}'
            def raise_for_status(self): pass
            def json(self): return {"quote": "Q", "author": "A"}
        with mock.patch("app.requests.get", return_value=Resp()) as get:
            self.client.post("/quote")
        self.assertEqual(get.call_args.kwargs["timeout"], (1, 1))

    # ---- duplicates ----
    def test_same_quote_is_not_saved_twice(self):
        first = self.client.post("/quote").get_json()
        second = self.client.post("/quote").get_json()
        self.assertTrue(first["saved"])
        self.assertFalse(second["saved"])
        self.assertEqual(second["quote"]["text"], "Stay hungry.")  # still shown
        self.assertEqual(len(self.history()), 1)

    def test_same_text_different_author_is_a_different_quote(self):
        self.api.quotes = [{"quote": "Same words", "author": "A"},
                           {"quote": "Same words", "author": "B"}]
        self.client.post("/quote")
        self.client.post("/quote")
        self.assertEqual(len(self.history()), 2)

    def test_parallel_duplicates_saved_once(self):
        def worker():
            self.make_client().post("/quote")
        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(self.history()), 1)

    # ---- history ----
    def test_history_shows_last_10_newest_first(self):
        self.api.quotes = [{"quote": "Quote %d" % i, "author": "A"} for i in range(12)]
        for _ in range(12):
            self.client.post("/quote")
        items = self.history()
        self.assertEqual(len(items), 10)
        self.assertEqual(items[0]["text"], "Quote 11")
        self.assertEqual(items[-1]["text"], "Quote 2")

    def test_history_survives_restart(self):
        self.client.post("/quote")
        restarted = self.make_client()
        items = self.history(restarted)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "Stay hungry.")

    # ---- API failures: friendly message, page keeps working ----
    def assert_friendly_failure(self, expect_text=None):
        res = self.client.post("/quote")
        self.assertEqual(res.status_code, 503)
        data = res.get_json()
        self.assertIn("error", data)
        self.assertNotIn("Traceback", data["error"])
        if expect_text:
            self.assertIn(expect_text, data["error"])
        self.assertEqual(self.client.get("/").status_code, 200)       # page still works
        self.assertEqual(self.client.get("/history").status_code, 200)
        return data

    def test_timeout_gives_friendly_message(self):
        self.api.mode = "slow"
        start = time.time()
        self.assert_friendly_failure("too long")
        self.assertLess(time.time() - start, 2.5)  # did not wait for the slow server

    def test_api_down_gives_friendly_message(self):
        client = self.make_client("http://127.0.0.1:9/quotes/random")  # nothing listens there
        res = client.post("/quote")
        self.assertEqual(res.status_code, 503)
        self.assertIn("couldn't reach", res.get_json()["error"])

    def test_http_500_gives_friendly_message(self):
        self.api.mode = "500"
        self.assert_friendly_failure()

    def test_bad_json_gives_friendly_message(self):
        self.api.mode = "badjson"
        self.assert_friendly_failure("unexpected")

    def test_missing_or_wrong_fields_give_friendly_message(self):
        for mode in ("missing", "wrongtype", "huge"):
            self.api.mode = mode
            self.assert_friendly_failure("unexpected")

    def test_failure_does_not_lose_or_add_history(self):
        self.client.post("/quote")
        self.api.mode = "500"
        data = self.client.post("/quote").get_json()
        self.assertEqual(len(data["history"]), 1)
        self.assertEqual(len(self.history()), 1)

    def test_recovers_after_failure(self):
        self.api.mode = "500"
        self.client.post("/quote")
        self.api.mode = "ok"
        self.assertEqual(self.client.post("/quote").status_code, 200)

    # ---- safety ----
    def test_html_in_quote_is_stored_as_text(self):
        self.api.quotes = [{"quote": "<script>alert(1)</script>", "author": "<b>x</b>"}]
        data = self.client.post("/quote").get_json()
        self.assertEqual(data["quote"]["text"], "<script>alert(1)</script>")
        self.assertEqual(data["quote"]["author"], "<b>x</b>")

    def test_security_headers(self):
        res = self.client.get("/")
        self.assertIn("script-src 'self'", res.headers["Content-Security-Policy"])
        self.assertEqual(res.headers["X-Content-Type-Options"], "nosniff")

    def test_pages_have_no_inline_scripts_or_handlers(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("onclick=", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)

    def test_quote_needs_post(self):
        self.assertEqual(self.client.get("/quote").status_code, 405)


if __name__ == "__main__":
    unittest.main()
