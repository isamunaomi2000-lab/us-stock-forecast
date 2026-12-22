import json
import math
from datetime import datetime, timezone
from pathlib import Path
import yfinance as yf
import csv
import io
import urllib.request
from zoneinfo import ZoneInfo


def fallback_daily(ticker):
    if ticker not in ["FCEL", "APA", "NCNA", "SPCX", "NVDA", "MCHP", "AMD", "PLTR", "MRVL", "SPY", "QQQ"]:
        raise ValueError("No alternate symbol mapping")
    url = "https://stooq.com/q/d/l/?s=" + ticker.lower() + ".us&i=d"
    with urllib.request.urlopen(url, timeout=8) as response:
        records = list(csv.DictReader(io.StringIO(response.read().decode("utf-8"))))
    if not records:
        raise ValueError("No alternate daily data")
    last = records[-1]
    price = float(last["Close"])
    if not math.isfinite(price) or price <= 0:
        raise ValueError("Invalid alternate price")
    return {"price": price, "session_date": last["Date"], "session_volume": int(float(last["Volume"])), "source": "Stooq", "interval": "1d", "intraday": False, "freshness": "daily_only"}

TICKERS = ["FCEL", "APA", "NCNA", "SPCX", "NVDA", "MCHP", "AMD", "PLTR", "MRVL", "SPY", "QQQ", "^SOX", "^TNX", "JPY=X"]
out = Path("data/intraday")
out.mkdir(parents=True, exist_ok=True)
rows = {}
errors = {}
for ticker in TICKERS:
    try:
        history = yf.Ticker(ticker).history(period="1d", interval="5m", auto_adjust=False, prepost=False, timeout=10, raise_errors=True)
        history = history.dropna(subset=["Close"])
        if history.empty:
            raise ValueError("No intraday data")
        last = history.iloc[-1]
        price = float(last["Close"])
        if not math.isfinite(price) or price <= 0:
            raise ValueError("Invalid price")
        timestamp = history.index[-1].to_pydatetime().astimezone(timezone.utc)
        rows[ticker] = {"price": price, "bar_time_utc": timestamp.isoformat(), "bar_volume": int(last["Volume"]), "session_volume": int(history["Volume"].sum()), "age_seconds": max(0, int((datetime.now(timezone.utc)-timestamp).total_seconds())), "source": "Yahoo Finance via yfinance"}
    except Exception as exc:
        errors[ticker] = str(exc)
        if any(s in str(exc).lower() for s in ("rate limit", "too many requests", "429", "forbidden", "unauthorized")):
            break
fallback = {}
for ticker in TICKERS:
    if ticker not in rows:
        try:
            fallback[ticker] = fallback_daily(ticker)
        except Exception as exc:
            errors[ticker] = errors.get(ticker, "") + "; alternate: " + str(exc)
            if any(s in str(exc).lower() for s in ("429", "403", "401", "rate limit")):
                break
result = {"fallback_daily": fallback, "collected_at_utc": datetime.now(timezone.utc).isoformat(), "stocks": rows, "errors": errors, "missing": [t for t in TICKERS if t not in rows]}
tmp = out / "latest.tmp"
tmp.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
tmp.replace(out / "latest.json")
if result["missing"]:
    raise SystemExit("Incomplete snapshot")
