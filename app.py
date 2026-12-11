"""Quote Generator with History - Flask + SQLite + requests.

The Flask backend (not the browser) calls a free quotes API with a timeout,
saves every new quote in a SQLite history table and returns the latest ones.

POST /quote    fetch a random quote, save it (never twice), return it + history
GET  /history  the last 10 saved quotes (newest first)
"""
import os
import sqlite3
from datetime import datetime, timezone

import requests
from flask import Flask, g, jsonify, render_template

DEFAULT_API_URL = "https://dummyjson.com/quotes/random"
HISTORY_LIMIT = 10
MAX_TEXT = 1000
MAX_AUTHOR = 200
MAX_BODY_BYTES = 64 * 1024  # never read more than 64 KB from the API


class QuoteError(Exception):
    """The quotes API could not give us a usable quote. The message is user-friendly."""


def fetch_quote(url, timeout):
    """Call the quotes API and return (text, author). Raises QuoteError on any problem."""
    try:
        response = requests.get(url, timeout=timeout, headers={"Accept": "application/json"})
        response.raise_for_status()
    except requests.Timeout:
        raise QuoteError("The quote service is taking too long to answer. Please try again in a moment.")
    except requests.RequestException:
        raise QuoteError("We couldn't reach the quote service right now. Please try again in a moment.")

    if len(response.content) > MAX_BODY_BYTES:
        raise QuoteError("The quote service sent an unexpected reply. Please try again.")
    try:
        data = response.json()
    except ValueError:
        raise QuoteError("The quote service sent an unexpected reply. Please try again.")

    text = data.get("quote") if isinstance(data, dict) else None
    author = data.get("author") if isinstance(data, dict) else None
    if not isinstance(text, str) or not isinstance(author, str):
        raise QuoteError("The quote service sent an unexpected reply. Please try again.")
    text, author = text.strip(), author.strip()
    if not text or not author or len(text) > MAX_TEXT or len(author) > MAX_AUTHOR:
        raise QuoteError("The quote service sent an unexpected reply. Please try again.")
    return text, author


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        DATABASE=os.path.join(app.root_path, "quotes.db"),
        QUOTE_API_URL=os.environ.get("QUOTE_API_URL", DEFAULT_API_URL),
        API_TIMEOUT=(3.05, 5),  # (connect seconds, read seconds)
    )
    if test_config:
        app.config.update(test_config)

    # ---------- database ----------
    def connect():
        conn = sqlite3.connect(app.config["DATABASE"], timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def get_db():
        if "db" not in g:
            g.db = connect()
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    conn = connect()
    try:
        with conn:
            # UNIQUE(text, author): the database itself refuses a duplicate quote
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS history (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    text       TEXT NOT NULL,
                    author     TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    UNIQUE (text, author)
                )
                """
            )
    finally:
        conn.close()

    def latest_history():
        rows = get_db().execute(
            "SELECT text, author, fetched_at FROM history ORDER BY id DESC LIMIT ?",
            (HISTORY_LIMIT,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ---------- routes ----------
    @app.route("/")
    def home():
        return render_template("home.html")

    @app.route("/history", methods=["GET"])
    def history():
        return jsonify(latest_history())

    @app.route("/quote", methods=["POST"])
    def new_quote():
        try:
            text, author = fetch_quote(app.config["QUOTE_API_URL"], app.config["API_TIMEOUT"])
        except QuoteError as err:
            # Friendly message, and the page keeps working (history is still returned)
            return jsonify({"error": str(err), "history": latest_history()}), 503

        fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        db = get_db()
        with db:
            cur = db.execute(
                "INSERT OR IGNORE INTO history (text, author, fetched_at) VALUES (?, ?, ?)",
                (text, author, fetched_at),
            )
        saved = cur.rowcount == 1
        return jsonify({
            "quote": {"text": text, "author": author, "fetched_at": fetched_at},
            "saved": saved,
            "history": latest_history(),
        })

    @app.errorhandler(404)
    def not_found(err):
        return err

    @app.after_request
    def add_security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' https://stackpath.bootstrapcdn.com; "
            "script-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'"
        )
        return resp

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
