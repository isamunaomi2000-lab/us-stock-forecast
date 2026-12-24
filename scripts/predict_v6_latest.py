"""Latest V6 entry signals; never treat missing or stale data as a sell."""
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from simulate_trading_v6 import TICKERS, load_prices, signal_at

LIVE_TICKERS = [*TICKERS, 'AMD', 'PLTR', 'MRVL']

def main():
    root = Path("data/stocks")
    status = json.loads((root / "latest.json").read_text(encoding="utf-8-sig"))
    fresh = {s["ticker"]: s["date"] for s in status.get("stocks", [])}
    results = []
    collected = datetime.fromisoformat(status['updated_at_utc']).astimezone(ZoneInfo('America/New_York'))
    collection_day = collected.date().isoformat()
    for ticker in LIVE_TICKERS:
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
                # Conservatively exclude same-day bars collected before 16:15 ET,
                # including early-close sessions. Never label stale input current.
                provisional = rows[-1]["date"] == collection_day and (collected.hour, collected.minute) < (16, 15)
                completed = rows[:-1] if provisional else rows
                if len(completed) < 200:
                    item["status"] = "insufficient_history"
                else:
                    item["as_of_date"] = completed[-1]["date"]
                    item["buy_signal"] = signal_at(completed, len(completed))
                    item["status"] = "prior_completed_session" if provisional or completed[-1]["date"] != collection_day else "ok"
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
