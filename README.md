# Quote Generator with History

A small Flask app that fetches a random quote from a free API, shows it, and saves every quote in a SQLite history table. The page shows the new quote and the last 10 saved quotes.

## Features
- The Flask backend (not the browser) calls the API with the `requests` library and a timeout (3.05 s connect, 5 s read)
- API used: `https://dummyjson.com/quotes/random`
- Every quote is saved in a SQLite table `history` (`id`, `text`, `author`, `fetched_at`)
- The page shows the new quote and the last 10 quotes from the history (newest first)
- If the API fails (timeout, network error, bad reply) the user sees a friendly message and the page keeps working
- The same quote is never saved twice: the table has `UNIQUE (text, author)` and the insert uses `INSERT OR IGNORE`, so it is safe even with simultaneous requests
- The history survives a restart (it is stored in `quotes.db`)
- Quote text is shown with `textContent` (never as HTML) and the pages send a strict Content-Security-Policy
- Tests run against a real local HTTP server that simulates a slow API, a dead API, HTTP 500 and broken replies

## Setup
```bash
git clone https://github.com/ushanadhinic-debug/quote-generator
cd quote-generator
python -m venv venv
# Windows: venv\Scripts\activate
source venv/bin/activate
pip install -r requirements.txt
```

## Run
```bash
python app.py
```
Open http://127.0.0.1:5000 and press **New quote**. `quotes.db` is created automatically.

## Try the "API fails" case
Point the app at an address where nothing is listening:
```bash
# Linux / macOS / Termux
QUOTE_API_URL=http://127.0.0.1:9/quotes/random python app.py
# Windows (Command Prompt)
set QUOTE_API_URL=http://127.0.0.1:9/quotes/random && python app.py
```
Pressing **New quote** now shows a friendly message instead of an error page, and the history is still shown. (Turning off the internet connection does the same.)

## Run the tests
```bash
python -m unittest discover tests
```

## Endpoints
| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | The page |
| POST | `/quote` | Fetch a quote, save it (once) and return it with the last 10 |
| GET | `/history` | Last 10 saved quotes as JSON |

## Screenshot
![Screenshot](Screenshot_20261211_203607.jpg)

## Project structure
```
app.py              Flask app, API call, database, routes
requirements.txt
templates/
  base.html
  home.html
static/
  style.css
  app.js            button, rendering, error messages
tests/
  test_app.py
```
