"""Save dated official Treasury yields without replacing good data on failure."""
import json
import math
import os
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

OUTPUT = Path("data/market")
MAX_RETRIES = 10
RETRY_SECONDS = 300
NS = {
    "d": "http://schemas.microsoft.com/ado/2007/08/dataservices",
    "m": "http://schemas.microsoft.com/ado/2007/08/dataservices/metadata",
}
FIELDS = ("BC_2YEAR", "BC_10YEAR", "BC_30YEAR")


class NoObservations(ValueError):
    pass


def parse_rates(raw, now):
    observations = []
    for properties in ET.fromstring(raw).findall(".//m:properties", NS):
        node = properties.find("d:NEW_DATE", NS)
        if node is not None and node.text:
            day = datetime.fromisoformat(node.text).date()
            observations.append((day, properties))
    if not observations:
        raise NoObservations("Official feed has no dated observations")
    day, properties = max(observations, key=lambda item: item[0])
    if not 0 <= (now.date() - day).days <= 10:
        raise ValueError(f"Official observation date needs review: {day}")
    rates = {}
    for field in FIELDS:
        node = properties.find("d:" + field, NS)
        if node is None or not node.text:
            raise ValueError(f"Latest official observation lacks {field}")
        value = float(node.text)
        if not math.isfinite(value):
            raise ValueError(f"Latest official observation has invalid {field}")
        rates[field] = value
    return day.isoformat(), rates


def collect(now):
    for year in (now.year, now.year - 1):
        source = (
            "https://home.treasury.gov/resource-center/data-chart-center/"
            "interest-rates/pages/xml?data=daily_treasury_yield_curve"
            f"&field_tdr_date_value={year}"
        )
        with urlopen(source, timeout=25) as response:
            raw = response.read()
        try:
            day, rates = parse_rates(raw, now)
        except NoObservations:
            if year == now.year:
                continue
            raise
        if day[:4] != str(year):
            raise ValueError("Official observation year differs from the requested feed")
        return {
            "source": source,
            "source_name": "U.S. Department of the Treasury daily par yield curve",
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "observation_date": day,
            "unit": "percent",
            "rates": rates,
            "retrieval_mode": "official_xml_collector",
            "collector_run_id": os.environ.get("GITHUB_RUN_ID"),
            "freshness_note": "Compare observation_date with the required market date; retrieval time is not market time.",
        }
    raise NoObservations("Official feeds have no observations")


def save_verified(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if json.loads(temporary.read_text(encoding="utf-8")) != data:
            raise ValueError("Temporary JSON readback differs")
        temporary.replace(path)
        if json.loads(path.read_text(encoding="utf-8")) != data:
            raise ValueError("Saved JSON readback differs")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    attempts = []
    for retry in range(MAX_RETRIES + 1):
        attempt = {"retry": retry, "started_at_utc": datetime.now(timezone.utc).isoformat()}
        stop_reason = None
        try:
            result = collect(datetime.now(timezone.utc))
            save_verified(OUTPUT / "treasury_yields.json", result)
            attempt.update(status="ok", observation_date=result["observation_date"])
        except Exception as error:
            attempt.update(status="error", error=str(error))
            if isinstance(error, HTTPError):
                attempt["http_status"] = error.code
                if error.code in (401, 403, 429):
                    stop_reason = "Source authorization or rate limit requires stopping"
        attempt["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
        attempts.append(attempt)
        status = {"status": attempt["status"], "attempts": attempts, "stop_reason": stop_reason,
                  "collector_run_id": os.environ.get("GITHUB_RUN_ID")}
        save_verified(OUTPUT / "treasury_yields_status.json", status)
        print(json.dumps(status, ensure_ascii=False, allow_nan=False), flush=True)
        if attempt["status"] == "ok":
            return
        if stop_reason or retry == MAX_RETRIES:
            raise SystemExit("Treasury collection incomplete; previous observation retained")
        time.sleep(RETRY_SECONDS)


if __name__ == "__main__":
    main()
