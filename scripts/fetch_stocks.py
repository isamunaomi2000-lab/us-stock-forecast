import csv
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf

# SPY is used as a broad US market trend indicator.
TICKERS = [
    "FCEL",
    "APA",
    "NCNA",
    "SPCX",
    "NVDA",
    "MCHP",
    "SPY",
]

OUTPUT = Path("data/stocks")
OUTPUT.mkdir(parents=True, exist_ok=True)

summary = []
pending_files = {}

for ticker in TICKERS:
    print(f"Fetching all available history: {ticker}...")

    try:
        stock = yf.Ticker(ticker)
        history = stock.history(
            period="max",
            interval="1d",
            auto_adjust=True
        )

        if history.empty:
            print(f"No data: {ticker}")
            continue

        latest = history.iloc[-1]
        if not all(
            math.isfinite(float(latest[field])) and float(latest[field]) > 0
            for field in ("Open", "High", "Low", "Close")
        ):
            raise SystemExit(f"Invalid OHLC prices for {ticker} on {history.index[-1].date()}")

        output_file = OUTPUT / f"{ticker}.csv"
        with io.StringIO(newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "date", "open", "high", "low",
                "close", "volume"
            ])

            for date, row in history.iterrows():
                writer.writerow([
                    date.strftime("%Y-%m-%d"),
                    round(float(row["Open"]), 4),
                    round(float(row["High"]), 4),
                    round(float(row["Low"]), 4),
                    round(float(row["Close"]), 4),
                    int(row["Volume"]),
                ])

            pending_files[output_file] = f.getvalue()

        summary.append({
            "ticker": ticker,
            "date": history.index[-1].strftime("%Y-%m-%d"),
            "close": round(float(latest["Close"]), 4),
            "volume": int(latest["Volume"]),
            "rows": len(history),
            "first_date": history.index[0].strftime("%Y-%m-%d"),
        })

        print(
            f"Saved {ticker}: {len(history)} rows "
            f"from {history.index[0].date()}"
        )

    except Exception as error:
        print(f"Error {ticker}: {error}")

result = {
    "updated_at_utc": datetime.now(
        timezone.utc
    ).isoformat(),
    "stocks": summary,
}

serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
for path, content in pending_files.items():
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        f.write(content)
(OUTPUT / "latest.json").write_text(serialized, encoding="utf-8")
print(serialized)
