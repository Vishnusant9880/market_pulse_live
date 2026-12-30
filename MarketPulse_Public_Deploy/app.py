from flask import Flask, jsonify, render_template
import yfinance as yf
import pandas as pd
from datetime import datetime, timezone
import threading, time

app = Flask(__name__)

# Yahoo Finance symbols: NSE stocks use .NS; indices use Yahoo's index symbols.
WATCHLIST = {
    "NIFTY 50": "^NSEI",
    "SENSEX": "^BSESN",
    "BANK NIFTY": "^NSEBANK",
    "RELIANCE": "RELIANCE.NS",
    "TCS": "TCS.NS",
    "HDFCBANK": "HDFCBANK.NS",
    "INFY": "INFY.NS",
    "ICICIBANK": "ICICIBANK.NS",
    "ITC": "ITC.NS",
    "SBIN": "SBIN.NS",
    "BHARTIARTL": "BHARTIARTL.NS",
    "AAPL": "AAPL",
    "MSFT": "MSFT",
    "NVDA": "NVDA",
    "GOOGL": "GOOGL",
    "^GSPC": "^GSPC",
    "^IXIC": "^IXIC",
    "^DJI": "^DJI",
}

cache = {"quotes": [], "updated_at": None, "error": None}
lock = threading.Lock()

def fetch_quotes():
    symbols = list(WATCHLIST.values())
    intraday = yf.download(
        tickers=symbols, period="5d", interval="1m", group_by="ticker",
        auto_adjust=False, progress=False, threads=True, timeout=20
    )
    daily = yf.download(
        tickers=symbols, period="5d", interval="1d", group_by="ticker",
        auto_adjust=False, progress=False, threads=True, timeout=20
    )

    def symbol_frame(dataset, symbol):
        if dataset is None or dataset.empty:
            return pd.DataFrame()
        if isinstance(dataset.columns, pd.MultiIndex):
            if symbol not in dataset.columns.get_level_values(0):
                return pd.DataFrame()
            return dataset[symbol]
        return dataset

    rows = []
    for label, symbol in WATCHLIST.items():
        try:
            frame = symbol_frame(intraday, symbol).dropna(subset=["Close"])
            day_frame = symbol_frame(daily, symbol).dropna(subset=["Close"])
            if frame.empty:
                continue
            last = frame.iloc[-1]
            price = float(last["Close"])
            if len(day_frame) >= 2:
                previous = float(day_frame["Close"].iloc[-2])
            elif not day_frame.empty:
                previous = float(day_frame["Open"].iloc[-1])
            else:
                previous = price
            change = price - previous
            pct = (change / previous * 100) if previous else 0
            volume = int(last["Volume"]) if pd.notna(last["Volume"]) else 0
            rows.append({
                "name": label, "symbol": symbol, "price": price,
                "change": change, "change_pct": pct, "volume": volume,
                "timestamp": last.name.isoformat()
            })
        except Exception:
            continue
    return rows

def refresh_loop():
    while True:
        try:
            rows = fetch_quotes()
            with lock:
                cache["quotes"] = rows
                cache["updated_at"] = datetime.now(timezone.utc).isoformat()
                cache["error"] = None if rows else "No quote data returned. Check connection or market availability."
        except Exception as exc:
            with lock:
                cache["error"] = str(exc)
        time.sleep(30)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/quotes")
def quotes():
    with lock:
        return jsonify(cache.copy())

@app.route("/api/refresh", methods=["POST"])
def refresh_now():
    try:
        rows = fetch_quotes()
        with lock:
            cache["quotes"] = rows
            cache["updated_at"] = datetime.now(timezone.utc).isoformat()
            cache["error"] = None if rows else "No quote data returned."
        return jsonify(cache)
    except Exception as exc:
        return jsonify({"quotes": [], "error": str(exc)}), 502

if __name__ == "__main__":
    # Initial fetch before serving, then background refresh every 30 seconds.
    try:
        cache["quotes"] = fetch_quotes()
        cache["updated_at"] = datetime.now(timezone.utc).isoformat()
    except Exception as exc:
        cache["error"] = str(exc)
    threading.Thread(target=refresh_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(__import__("os").environ.get("PORT", "5000")), debug=False)
