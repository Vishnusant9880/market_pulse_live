from flask import Flask, jsonify, render_template, request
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


def clean_search_result(item):
    symbol = (item.get("symbol") or "").strip()
    if not symbol:
        return None
    return {
        "symbol": symbol,
        "name": item.get("shortname") or item.get("longname") or symbol,
        "exchange": item.get("exchDisp") or item.get("exchange") or "",
        "type": item.get("quoteType") or ""
    }

@app.route("/api/search")
def search_stocks():
    query = (request.args.get("q") or "").strip()
    if len(query) < 1:
        return jsonify({"results": []})
    try:
        found = yf.Search(query, max_results=12, news_count=0).quotes or []
        results = []
        seen = set()
        for item in found:
            item = clean_search_result(item)
            if item and item["symbol"] not in seen and item["type"] in ("EQUITY", "ETF", "INDEX", "MUTUALFUND"):
                seen.add(item["symbol"])
                results.append(item)
        # Direct ticker fallback for an exact symbol that Yahoo search did not return.
        if not results and len(query) <= 20 and " " not in query:
            candidate = query.upper()
            if "." not in candidate and not candidate.startswith("^"):
                candidate += ".NS"
            results.append({"symbol": candidate, "name": candidate, "exchange": "Direct symbol lookup", "type": "EQUITY"})
        return jsonify({"results": results})
    except Exception as exc:
        return jsonify({"results": [], "error": f"Search temporarily unavailable: {exc}"}), 502

@app.route("/stock/<path:symbol>")
def stock_page(symbol):
    symbol = symbol.strip().upper()
    try:
        ticker = yf.Ticker(symbol)
        history = ticker.history(period="1y", interval="1d", auto_adjust=False)
        info = {}
        try:
            info = ticker.get_info() or {}
        except Exception:
            pass
        if history is None or history.empty:
            return render_template("stock.html", unavailable=True, symbol=symbol, stock=None), 404
        latest = history.iloc[-1]
        previous = history.iloc[-2] if len(history) > 1 else latest
        price = float(latest["Close"])
        prev_close = float(previous["Close"])
        change = price - prev_close
        change_pct = (change / prev_close * 100) if prev_close else 0
        name = info.get("longName") or info.get("shortName") or symbol
        stock = {
            "symbol": symbol,
            "name": name,
            "exchange": info.get("fullExchangeName") or info.get("exchange") or "",
            "currency": info.get("currency") or ("INR" if symbol.endswith((".NS", ".BO")) else "USD"),
            "price": price,
            "change": change,
            "change_pct": change_pct,
            "open": float(latest["Open"]) if pd.notna(latest["Open"]) else None,
            "high": float(latest["High"]) if pd.notna(latest["High"]) else None,
            "low": float(latest["Low"]) if pd.notna(latest["Low"]) else None,
            "volume": int(latest["Volume"]) if pd.notna(latest["Volume"]) else 0,
            "previous_close": prev_close,
            "market_cap": info.get("marketCap"),
            "sector": info.get("sector") or "",
            "industry": info.get("industry") or "",
            "summary": info.get("longBusinessSummary") or "",
            "website": info.get("website") or "",
            # Yahoo Finance fundamentals are supplementary and may be missing for some tickers.
            "fundamentals": {
                "trailing_pe": info.get("trailingPE"),
                "forward_pe": info.get("forwardPE"),
                "price_to_book": info.get("priceToBook"),
                "eps": info.get("trailingEps"),
                "roe": info.get("returnOnEquity"),
                "roa": info.get("returnOnAssets"),
                "debt_equity": info.get("debtToEquity"),
                "revenue_growth": info.get("revenueGrowth"),
                "earnings_growth": info.get("earningsGrowth"),
                "profit_margin": info.get("profitMargins"),
                "operating_margin": info.get("operatingMargins"),
                "gross_margin": info.get("grossMargins"),
                "dividend_yield": info.get("dividendYield"),
                "free_cash_flow": info.get("freeCashflow"),
                "total_cash": info.get("totalCash"),
                "total_debt": info.get("totalDebt"),
                "shares_outstanding": info.get("sharesOutstanding")
            },
            "timestamp": latest.name.strftime("%d %b %Y")
        }
        tv_symbol = symbol
        if symbol.endswith(".NS"):
            tv_symbol = "NSE:" + symbol[:-3]
        elif symbol.endswith(".BO"):
            tv_symbol = "BSE:" + symbol[:-3]
        return render_template("stock.html", unavailable=False, symbol=symbol, stock=stock, tv_symbol=tv_symbol)
    except Exception as exc:
        return render_template("stock.html", unavailable=True, symbol=symbol, stock=None, error=str(exc)), 200


@app.route("/api/portfolio/prices")
def portfolio_prices():
    raw = (request.args.get("symbols") or "").split(",")
    symbols = []
    for item in raw[:30]:
        symbol = item.strip().upper()
        if symbol.endswith((".NS", ".BO")) and all(c.isalnum() or c in ".^-" for c in symbol):
            if symbol not in symbols:
                symbols.append(symbol)
    if not symbols:
        return jsonify({"prices": {}})
    try:
        data = yf.download(tickers=symbols, period="5d", interval="1d", group_by="ticker",
                           auto_adjust=False, progress=False, threads=True, timeout=15)
        prices = {}
        for symbol in symbols:
            try:
                frame = data[symbol] if isinstance(data.columns, pd.MultiIndex) else data
                frame = frame.dropna(subset=["Close"])
                if not frame.empty:
                    prices[symbol] = float(frame.iloc[-1]["Close"])
            except Exception:
                continue
        return jsonify({"prices": prices})
    except Exception as exc:
        return jsonify({"prices": {}, "error": str(exc)}), 502


@app.route("/portfolio")
def portfolio_page():
    return render_template("portfolio.html")


# MarketPulse Discovery Centre: cached public-market research endpoints.
DISCOVERY_UNIVERSE = {
    "RELIANCE.NS": ("Reliance Industries", "Energy"),
    "TCS.NS": ("Tata Consultancy Services", "IT"),
    "HDFCBANK.NS": ("HDFC Bank", "Banking"),
    "ICICIBANK.NS": ("ICICI Bank", "Banking"),
    "INFY.NS": ("Infosys", "IT"),
    "ITC.NS": ("ITC", "FMCG"),
    "SBIN.NS": ("State Bank of India", "Banking"),
    "BHARTIARTL.NS": ("Bharti Airtel", "Telecom"),
    "LT.NS": ("Larsen & Toubro", "Industrials"),
    "AXISBANK.NS": ("Axis Bank", "Banking"),
    "KOTAKBANK.NS": ("Kotak Mahindra Bank", "Banking"),
    "HINDUNILVR.NS": ("Hindustan Unilever", "FMCG"),
    "BAJFINANCE.NS": ("Bajaj Finance", "Financial Services"),
    "MARUTI.NS": ("Maruti Suzuki", "Automobile"),
    "SUNPHARMA.NS": ("Sun Pharmaceutical", "Pharma"),
    "TATAMOTORS.NS": ("Tata Motors", "Automobile"),
    "TATASTEEL.NS": ("Tata Steel", "Metals"),
    "NTPC.NS": ("NTPC", "Power"),
    "POWERGRID.NS": ("Power Grid", "Power"),
    "ONGC.NS": ("ONGC", "Energy"),
    "WIPRO.NS": ("Wipro", "IT"),
    "HCLTECH.NS": ("HCL Technologies", "IT"),
    "TECHM.NS": ("Tech Mahindra", "IT"),
    "ADANIENT.NS": ("Adani Enterprises", "Industrials"),
    "ADANIPORTS.NS": ("Adani Ports", "Industrials"),
    "TITAN.NS": ("Titan Company", "Consumer"),
    "ASIANPAINT.NS": ("Asian Paints", "Consumer"),
    "ULTRACEMCO.NS": ("UltraTech Cement", "Materials"),
    "JSWSTEEL.NS": ("JSW Steel", "Metals"),
    "COALINDIA.NS": ("Coal India", "Energy"),
    "BAJAJFINSV.NS": ("Bajaj Finserv", "Financial Services"),
    "DRREDDY.NS": ("Dr Reddy's Laboratories", "Pharma"),
    "CIPLA.NS": ("Cipla", "Pharma"),
    "EICHERMOT.NS": ("Eicher Motors", "Automobile"),
    "GRASIM.NS": ("Grasim Industries", "Materials"),
    "NESTLEIND.NS": ("Nestle India", "FMCG"),
    "BRITANNIA.NS": ("Britannia Industries", "FMCG"),
    "APOLLOHOSP.NS": ("Apollo Hospitals", "Healthcare"),
    "INDUSINDBK.NS": ("IndusInd Bank", "Banking"),
    "DIVISLAB.NS": ("Divi's Laboratories", "Pharma"),
}

_discovery_cache = {"at": 0, "rows": [], "error": None}
_discovery_lock = threading.Lock()

def fetch_discovery_rows():
    symbols = list(DISCOVERY_UNIVERSE)
    data = yf.download(tickers=symbols, period="5d", interval="1d", group_by="ticker",
                       auto_adjust=False, progress=False, threads=True, timeout=25)
    rows = []
    for symbol, (name, sector) in DISCOVERY_UNIVERSE.items():
        try:
            frame = data[symbol] if isinstance(data.columns, pd.MultiIndex) else data
            frame = frame.dropna(subset=["Close"])
            if frame.empty:
                continue
            last = frame.iloc[-1]
            prev = frame.iloc[-2]["Close"] if len(frame) > 1 else last["Open"]
            price = float(last["Close"])
            change = price - float(prev)
            pct = change / float(prev) * 100 if float(prev) else 0
            volume = int(last["Volume"]) if pd.notna(last["Volume"]) else 0
            # Fundamentals are supplementary and can be unavailable/rate-limited.
            info = {}
            try:
                info = yf.Ticker(symbol).get_info() or {}
            except Exception:
                pass
            rows.append({
                "symbol": symbol, "name": name, "sector": sector,
                "price": price, "change": change, "change_pct": pct,
                "volume": volume, "market_cap": info.get("marketCap"),
                "pe": info.get("trailingPE"), "pb": info.get("priceToBook"),
                "roe": info.get("returnOnEquity"), "roce": None,
                "debt_equity": info.get("debtToEquity"),
                "eps": info.get("trailingEps"),
                "dividend_yield": info.get("dividendYield"),
                "currency": "INR"
            })
        except Exception:
            continue
    return rows

@app.route("/discover")
def discovery_page():
    return render_template("discover.html")

@app.route("/api/discover")
def discovery_data():
    now = time.time()
    with _discovery_lock:
        if _discovery_cache["rows"] and now - _discovery_cache["at"] < 900:
            return jsonify({"rows": _discovery_cache["rows"], "cached": True,
                            "updated_at": _discovery_cache["at"], "error": _discovery_cache["error"]})
    try:
        rows = fetch_discovery_rows()
        with _discovery_lock:
            _discovery_cache.update({"rows": rows, "at": now, "error": None if rows else "Market data provider returned no rows."})
        return jsonify({"rows": rows, "cached": False, "updated_at": now, "error": _discovery_cache["error"]})
    except Exception as exc:
        with _discovery_lock:
            _discovery_cache["error"] = str(exc)
            stale = _discovery_cache["rows"]
        return jsonify({"rows": stale, "cached": True, "error": str(exc)}), 200


if __name__ == "__main__":
    # Initial fetch before serving, then background refresh every 30 seconds.
    try:
        cache["quotes"] = fetch_quotes()
        cache["updated_at"] = datetime.now(timezone.utc).isoformat()
    except Exception as exc:
        cache["error"] = str(exc)
    threading.Thread(target=refresh_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(__import__("os").environ.get("PORT", "5000")), debug=False)
