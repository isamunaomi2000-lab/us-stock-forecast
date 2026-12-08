import json, time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import yfinance as yf
import exchange_calendars as xc
import pandas as pd

TICKERS = "FCEL APA NCNA SPCX NVDA MCHP AMD PLTR".split()
NY = ZoneInfo("America/New_York")
CAL = xc.get_calendar("XNYS")

def quote(symbol):
    now = datetime.now(timezone.utc)
    day = now.astimezone(NY).date().isoformat()
    session = pd.Timestamp(day)
    if not CAL.is_session(session):
        raise ValueError("market holiday")
    if not CAL.session_open(session) <= pd.Timestamp(now) <= CAL.session_close(session):
        raise ValueError("outside regular session")
    t = yf.Ticker(symbol)
    bars = t.history(period="1d", interval="1m", prepost=False, auto_adjust=False)
    daily = t.history(period="10d", interval="1d", auto_adjust=False)
    bars = bars[bars.index.tz_convert(NY).date == now.astimezone(NY).date()]
    prev = CAL.previous_session(session).date()
    daily = daily[daily.index.tz_convert(NY).date == prev]
    if bars.empty or daily.empty:
        raise ValueError("missing bars or previous close")
    bars = bars.dropna(subset=["Close", "Volume"])
    stamp = bars.index[-1].to_pydatetime()
    now = datetime.now(timezone.utc)
    age = (now-stamp).total_seconds()
    price, close = float(bars.Close.iloc[-1]), float(daily.Close.iloc[-1])
    volume = int(bars.Volume.sum())
    if not 0 <= age <= 900 or min(price, close, volume) <= 0:
        raise ValueError("stale or invalid quote")
    return dict(ticker=symbol, trade_date=day, market_time=stamp.isoformat(),
                fetched_at=now.isoformat(), session="regular", price=price,
                previous_close=close, change_pct=100*(price/close-1),
                observed_bar_volume=volume, age_seconds=age, source="Yahoo Finance via yfinance")

def main():
    started = time.monotonic()
    results, errors = {}, {}
    for minute in [0,1,3,8,13,18,23,28,33,38,43,48,53,58]:
        time.sleep(max(0, minute*60-(time.monotonic()-started)))
        for s in TICKERS:
            try:
                results[s] = quote(s)
                errors.pop(s, None)
            except Exception as e:
                results.pop(s, None)
                errors[s] = str(e)
        out = Path("data/intraday/latest.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(dict(generated_at=datetime.now(timezone.utc).isoformat(),
            quotes=list(results.values()), errors=errors, complete=not errors), indent=2))
        if not errors:
            break
        if all(e in ("market holiday","outside regular session") for e in errors.values()):
            break

if __name__ == "__main__":
    main()
