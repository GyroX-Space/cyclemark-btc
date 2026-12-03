"""Daily incremental refresh of the CMCI research database.

The batch services re-fetch each source's full history and append only rows
that changed, so this is safe to run daily. Availability stays conservative:
daily bars become available at the end of the following day, so the published
as-of date normally lags real time by one day.

Blockchain.com charts are fetched weekly by default because their full-history
payload is large and they are not used by the public site.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cmci.db import Database  # noqa: E402
from cmci.first_batch import FirstBatchService  # noqa: E402
from cmci.registry import Registry  # noqa: E402

DAILY_BATCHES = "d2,d2b,d3b,d4,d4b,d5,derived"
KEY_SERIES = {
    "BTC_USD_OHLCV": "BTC price (Binance)",
    "ETH_USD_OHLCV": "ETH price (Binance)",
    "STABLECOIN_TOTAL_SUPPLY": "Stablecoin total supply",
    "BTC_SPOT_ETF_NET_FLOW": "US spot ETF net flow",
    "BTC_ISSUANCE": "BTC protocol issuance",
    "US_10Y_REAL_YIELD": "US 10Y real yield",
    "FED_BALANCE_SHEET": "Fed balance sheet",
}


def fred_key_from_env_file(path: Path) -> str:
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line.startswith("FRED_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def latest_observation(conn, code: str) -> tuple[str | None, str | None]:
    row = conn.execute(
        "SELECT MAX(o.observation_period_start) AS period, MAX(o.available_time_utc) AS avail "
        "FROM observations o JOIN indicators i ON i.indicator_id = o.indicator_id "
        "WHERE i.indicator_code = ?",
        (code,),
    ).fetchone()
    if row is None:
        return None, None
    return (
        str(row["period"])[:10] if row["period"] else None,
        str(row["avail"])[:10] if row["avail"] else None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="CMCI daily incremental data refresh")
    parser.add_argument("--db", default=str(ROOT / "data" / "cmci" / "cmci.db"))
    parser.add_argument("--batches", default=DAILY_BATCHES)
    parser.add_argument(
        "--weekly-onchain",
        action="store_true",
        help="also refresh Blockchain.com charts (large payload; run weekly)",
    )
    parser.add_argument(
        "--fred-key",
        default=os.environ.get("FRED_API_KEY", "")
        or fred_key_from_env_file(Path.home() / ".config" / "cmci" / "fred.env"),
    )
    parser.add_argument(
        "--report", default=str(ROOT / "data" / "cmci" / "last_update.json")
    )
    args = parser.parse_args()

    database = Database(args.db)
    registry = Registry(database)
    service = FirstBatchService(registry)
    service.ensure_registered()

    selected = [item.strip().lower() for item in args.batches.split(",") if item.strip()]
    report: dict[str, object] = {
        "run_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    # FRED updates only when a new vintage appears; running it daily is safe and
    # keeps the L1 macro regime from going stale.
    if args.fred_key:
        report["D1"] = service.run_d1_fred(args.fred_key, sampling="month_end").__dict__
    else:
        report["D1"] = {"skipped": ["FRED_API_KEY not available"]}

    for batch in selected:
        if batch == "d1":
            continue
        elif batch == "d2":
            # BTC_USD_OHLCV (Yahoo) is the long price history used for cycle
            # detection and the public chart; Binance is the primary daily feed.
            report["D2-Yahoo"] = service.run_d2_yahoo().__dict__
        elif batch == "d2b":
            report["D2-Binance"] = service.run_d2_binance().__dict__
        elif batch == "d3":
            report["D3"] = service.run_d3_blockchain().__dict__
        elif batch == "d3b":
            report["D3b"] = service.run_d3_coinmetrics().__dict__
        elif batch == "d4":
            report["D4"] = service.run_d4_stablecoins().__dict__
        elif batch == "d4b":
            report["D4b"] = service.run_d4b_stablecoin_coins().__dict__
        elif batch == "d5":
            report["D5"] = service.run_d5_etf().__dict__
        elif batch == "derived":
            report["derived"] = service.run_derived().__dict__
        else:
            report.setdefault("unknown_batches", []).append(batch)

    if args.weekly_onchain and "d3" not in selected:
        report["D3-weekly"] = service.run_d3_blockchain().__dict__

    report["coverage"] = {
        code: {"label": label, "latest_period": latest[0], "latest_available": latest[1]}
        for code, label in KEY_SERIES.items()
        for latest in [latest_observation(registry.conn, code)]
    }
    report["as_of"] = latest_observation(registry.conn, "BTC_USD_OHLCV")[0]

    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))

    registry.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())