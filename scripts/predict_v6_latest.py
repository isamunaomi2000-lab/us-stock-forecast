"""Latest V6 entry signals; never treat missing or stale data as a sell."""
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from simulate_trading_v6 import TICKERS, load_prices, signal_at

def main():
    root = Path("data/stocks")
    status = json.loads((root / "latest.json").read_text(encoding="utf-8-sig"))
    fresh = {s["ticker"]: s["date"] for s in status.get("stocks", [])}
    results = []
    for ticker in TICKERS:
        item = {"ticker": ticker, "buy_signal": None}
        try:
            rows = load_prices(ticker)
            item["as_of_date"] = rows[-1]["date"]
            if len(rows) < 200:
                item["status"] = "insufficient_history"
            elif fresh.get(ticker) != rows[-1]["date"]:
                item["status"] = "not_refreshed"
            elif any(not math.isfinite(r[k]) or r[k] <= 0 for r in rows[-200:] for k in ("open", "high", "low", "close")) or any(not math.isfinite(r["volume"]) or r["volume"] < 0 for r in rows[-200:]):
                item["status"] = "invalid_data"
            else:
                item["buy_signal"] = signal_at(rows, len(rows))
                item["status"] = "ok"
        except (OSError, ValueError, KeyError, IndexError) as exc:
            item["status"] = "error"
            item["error"] = str(exc)
        results.append(item)
    output = Path("data/predictions")
    output.mkdir(parents=True, exist_ok=True)
    target = output / "v6_latest.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"generated_at_utc": datetime.now(timezone.utc).isoformat(), "method": "experimental_v6_filtered", "signals": results}, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(target)

if __name__ == "__main__":
    main()
