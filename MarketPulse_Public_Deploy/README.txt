# MarketPulse Live (free-data edition)

## Run on Windows
1. Install Python 3.10+ from https://www.python.org/downloads/
2. Extract this ZIP.
3. Open Command Prompt in the extracted `marketpulse_live` folder.
4. Run:
   ```bat
   py -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python app.py
   ```
5. Open http://127.0.0.1:5000 in Chrome.

## What it does
- Fetches a watchlist of NSE stocks and major indices through `yfinance`.
- Refreshes the backend cache every 30 seconds.
- The browser refreshes displayed values every 30 seconds.
- Includes an interactive TradingView chart.

## Important limitations
- `yfinance` is an unofficial community library using Yahoo Finance data. It is intended for research/educational and personal use; consult Yahoo's terms for permitted use.
- Indian quotes are commonly delayed by around 15 minutes. A 30-second refresh interval does not make delayed source data real-time.
- Historical/intraday availability, rate limits and quote availability are controlled by the upstream source. When the market is closed, prices will not change.
- This is not a licensed exchange feed and should not be used for trade execution or commercial redistribution.
