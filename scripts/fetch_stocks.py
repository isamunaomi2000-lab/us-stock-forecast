import csv
import io
import json
import math
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf

TICKERS = ["FCEL", "APA", "NCNA", "SPCX", "NVDA", "MCHP", "SPY", "AMD", "PLTR", "MRVL"]
OUTPUT = Path("data/stocks")
OUTPUT.mkdir(parents=True, exist_ok=True)
MAX_RETRIES = 10
RETRY_SECONDS = 300


def atomic_write(path, content):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8-sig", newline="",
        dir=path.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def collect(ticker):
    history = yf.Ticker(ticker).history(
        period="max", interval="1d", auto_adjust=True
    )
    if history.empty:
        raise ValueError("No price history returned")
    if not history.index.is_monotonic_increasing or history.index.has_duplicates:
        raise ValueError("Price history dates are unordered or duplicated")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["date", "open", "high", "low", "close", "volume"])
    for date, row in history.iterrows():
        prices = [float(row[field]) for field in ("Open", "High", "Low", "Close")]
        volume = float(row["Volume"])
        if any(not math.isfinite(price) or price <= 0 for price in prices):
            raise ValueError(f"Invalid OHLC at {date.date()}")
        if not math.isfinite(volume) or volume < 0 or not volume.is_integer():
            raise ValueError(f"Invalid volume at {date.date()}")
        opening, high, low, close = prices
        if low > min(opening, close) and not math.isclose(low, min(opening, close), rel_tol=1e-6) or high < max(opening, close) and not math.isclose(high, max(opening, close), rel_tol=1e-6):
            raise ValueError(f"Inconsistent OHLC at {date.date()}")
        prices = [opening, max(high, opening, close), min(low, opening, close), close]
        writer.writerow([date.strftime("%Y-%m-%d"), *[round(p, 4) for p in prices], int(volume)])
    content = buffer.getvalue()
    reread = list(csv.DictReader(io.StringIO(content)))
    if len(reread) != len(history):
        raise ValueError("CSV readback row count differs")
    if any(
        not math.isfinite(float(row[field])) or float(row[field]) <= 0
        for row in reread for field in ("open", "high", "low", "close")
    ):
        raise ValueError("CSV readback contains invalid rounded prices")
    atomic_write(OUTPUT / f"{ticker}.csv", content)
    saved = list(csv.DictReader(io.StringIO(
        (OUTPUT / f"{ticker}.csv").read_text(encoding="utf-8-sig")
    )))
    if saved != reread:
        raise ValueError("Saved CSV differs on readback")
    latest = saved[-1]
    return {
        "ticker": ticker, "date": latest["date"],
        "close": float(latest["close"]), "volume": int(latest["volume"]),
        "rows": len(saved), "first_date": saved[0]["date"],
    }


def main():
    pending = list(TICKERS)
    stocks = {}
    attempts = []
    stop_reason = None
    retry_due = {}
    for round_number in range(MAX_RETRIES + 1):
        for ticker in list(pending):
            if ticker in retry_due:
                time.sleep(max(0, retry_due[ticker] - time.monotonic()))
            attempt = {
                "ticker": ticker, "retry": round_number,
                "started_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            try:
                stocks[ticker] = collect(ticker)
                pending.remove(ticker)
                attempt["status"] = "ok"
            except Exception as error:
                attempt["status"] = "error"
                attempt["error"] = str(error)
                retry_due[ticker] = time.monotonic() + RETRY_SECONDS
                status = getattr(getattr(error, "response", None), "status_code", None)
                if status in (401, 403, 429) or any(
                    text in str(error).lower()
                    for text in ("too many requests", "rate limit", "unauthorized", "forbidden")
                ):
                    stop_reason = "Source authorization or rate limit requires stopping"
            attempt["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
            attempts.append(attempt)
            print(json.dumps(attempt, ensure_ascii=False, allow_nan=False), flush=True)
            if stop_reason:
                break
        result = {
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "stocks": [stocks[ticker] for ticker in TICKERS if ticker in stocks],
            "status": "ok" if not pending else "incomplete",
            "pending_tickers": pending,
            "attempts": attempts,
            "stop_reason": stop_reason,
        }
        atomic_write(
            OUTPUT / "latest.json",
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )
        if not pending or stop_reason or round_number == MAX_RETRIES:
            break
    if pending:
        raise SystemExit("Stock collection incomplete: " + ", ".join(pending))


if __name__ == "__main__":
    main()
