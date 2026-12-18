import csv
import io
import json
import math
from datetime import datetime, timedelta, timezone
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


def valid_prices(row):
    return all(
        row[field] is not None
        and math.isfinite(float(row[field]))
        and float(row[field]) > 0
        for field in ("Open", "High", "Low", "Close")
    )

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

        latest_index = history.index[-1]
        latest = history.iloc[-1]
        if not valid_prices(latest):
            trading_date = latest_index.date()
            try:
                retry = stock.history(
                    start=trading_date.isoformat(),
                    end=(trading_date + timedelta(days=1)).isoformat(),
                    interval="1d",
                    auto_adjust=True,
                )
            except Exception as error:
                raise SystemExit(f"Cannot retry {ticker} prices on {trading_date}: {error}") from error

            if retry.empty or len(retry) != 1 or retry.index[0].date() != trading_date:
                raise SystemExit(f"Expected one replacement bar for {ticker} on {trading_date}")
            latest = retry.iloc[0]
            if not valid_prices(latest):
                raise SystemExit(f"Invalid OHLC prices after retry for {ticker} on {trading_date}")
            print(f"Recovered {ticker} prices for {trading_date} with a date-specific request")

        output_file = OUTPUT / f"{ticker}.csv"
        with io.StringIO(newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "date", "open", "high", "low",
                "close", "volume"
            ])

            for date, row in history.iterrows():
                if date == latest_index:
                    row = latest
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
            f"Validated {ticker}: {len(history)} rows "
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
