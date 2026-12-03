"""Export the public CMCI website payload from the research database.

The public page shows product, methodology and evidence-backed conclusions only.
Internal pipeline status is deliberately excluded. The payload is committed so
the GitHub Pages mirror and the production host serve the same numbers.

Usage (on the research host, where data/cmci/cmci.db lives):
    python scripts/cmci_export_web.py
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cmci.cycle_framework import detect_episodes  # noqa: E402
from cmci.stages import build_stages  # noqa: E402

DEFAULT_DB = ROOT / "data" / "cmci" / "cmci.db"
DEFAULT_CYCLES = ROOT / "data" / "cmci" / "cycles" / "btc-cycle-table.json"
DEFAULT_EVIDENCE = ROOT / "data" / "cmci" / "relationships" / "relationship-tests.json"
DEFAULT_OUTPUT = ROOT / "web" / "data" / "cmci.json"

PRICE_CODE = "BTC_USD_OHLCV"
BINANCE_CODE = "BTC_USDT_CLOSE_BINANCE"
STABLECOIN_CODE = "STABLECOIN_TOTAL_SUPPLY"
# DefiLlama's aggregate history before 2020 is visibly incomplete; the public
# chart starts at the first reliable date instead of showing misleading values.
STABLECOIN_RELIABLE_START = "2020-01-01"
# Protocol-fixed next halving height; the calendar date is an estimate, so the
# page labels the countdown as an estimate rather than a confirmed event.
NEXT_HALVING_DATE = date(2028, 4, 20)
ETF_FLOW_CODE = "BTC_SPOT_ETF_NET_FLOW"

CONCLUSION_CODES = {
    "成立": "supported",
    "不成立": "rejected",
    "证据不足": "inconclusive",
}


def _series(con: sqlite3.Connection, code: str) -> list[list[Any]]:
    """Latest known value per period, as compact [YYYY-MM-DD, value] pairs."""
    rows = con.execute(
        """
        SELECT o.observation_period_start AS period, o.value AS value
        FROM observations o
        JOIN indicators i ON i.indicator_id = o.indicator_id
        WHERE i.indicator_code = ? AND o.value IS NOT NULL
        ORDER BY o.observation_period_start,
                 o.vintage_time_utc, o.ingested_at_utc, o.observation_id
        """,
        (code,),
    ).fetchall()
    latest: dict[str, float] = {}
    for period, value in rows:
        latest[str(period)[:10]] = float(value)
    return [[day, latest[day]] for day in sorted(latest)]


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_cycles(path: Path) -> list[dict[str, Any]]:
    payload = _read_json(path)
    if not payload:
        return []
    cycles: list[dict[str, Any]] = []
    for item in payload.get("cycles", []):
        cycles.append(
            {
                "label": item.get("label"),
                "start": str(item.get("start_utc") or "")[:10],
                "end": str(item.get("end_utc") or "")[:10],
                "days": item.get("days"),
                "return_pct": item.get("return_pct"),
                "max_drawdown_pct": item.get("max_drawdown_pct"),
                "annualized_vol_pct": item.get("annualized_vol_pct"),
                "issuance_change_pct": item.get("issuance_change_pct"),
                "stablecoin_start": item.get("stablecoin_supply_at_start"),
                "stablecoin_end": item.get("stablecoin_supply_at_end"),
                "etf_net_flow": item.get("etf_net_flow_in_cycle"),
                "current": "进行中" in str(item.get("data_note") or ""),
            }
        )
    return cycles


def _load_evidence(path: Path) -> list[dict[str, Any]]:
    payload = _read_json(path)
    if not payload:
        return []
    rows: list[dict[str, Any]] = []
    for item in payload.get("conclusions", []):
        rows.append(
            {
                "driver": item.get("driver"),
                "channel": item.get("channel"),
                "lag_weeks": item.get("best_lag_weeks"),
                "spearman_r": item.get("spearman_r"),
                "q_value": item.get("q_value"),
                "ci_low": item.get("ci_low"),
                "ci_high": item.get("ci_high"),
                "n_pairs": item.get("n_pairs"),
                "identification_r": item.get("identification_r"),
                "identification_n": item.get("identification_n"),
                "validation_r": item.get("validation_r"),
                "validation_n": item.get("validation_n"),
                "conclusion": CONCLUSION_CODES.get(str(item.get("conclusion")), "inconclusive"),
            }
        )
    return rows


def _cumulative(rows: list[list[Any]]) -> list[list[Any]]:
    total = 0.0
    result: list[list[Any]] = []
    for day, value in rows:
        total += float(value)
        result.append([day, total])
    return result


def _value_on_or_after(rows: list[list[Any]], day: str) -> float | None:
    for period, value in rows:
        if period >= day:
            return float(value)
    return None


def build_payload(
    db_path: Path,
    cycles_path: Path,
    evidence_path: Path,
) -> dict[str, Any]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        # Only completed UTC days are published. A still-forming session must
        # never become the displayed close, even if a partial row exists from an
        # earlier ingestion run.
        today = date.today().isoformat()

        def completed_rows(rows: list[list[Any]]) -> list[list[Any]]:
            return [row for row in rows if row[0] < today]

        price = completed_rows(_series(con, PRICE_CODE))
        price_binance = completed_rows(_series(con, BINANCE_CODE))
        stablecoin = [
            row
            for row in completed_rows(_series(con, STABLECOIN_CODE))
            if row[0] >= STABLECOIN_RELIABLE_START
        ]
        etf_daily = completed_rows(_series(con, ETF_FLOW_CODE))
    finally:
        con.close()
    if not price:
        raise ValueError(f"{PRICE_CODE} 没有可用观测，无法导出官网数据")

    cycles = _load_cycles(cycles_path)
    evidence = _load_evidence(evidence_path)
    etf_cumulative = _cumulative(etf_daily)
    try:
        stages = build_stages(db_path)
    except Exception as exc:  # noqa: BLE001 - the page still works without stages
        print(f"stage build skipped: {exc}", file=sys.stderr)
        stages = None

    current_cycle = cycles[-1] if cycles else {}
    current_start = str(current_cycle.get("start") or "")
    stablecoin_at_start = (
        _value_on_or_after(stablecoin, current_start) if current_start else None
    )
    latest_stablecoin = stablecoin[-1][1] if stablecoin else None
    latest_binance = price_binance[-1][1] if price_binance else None
    latest_price = price[-1][1]
    # The as-of date must match the displayed price series, otherwise the page
    # would claim a fresher date than the close it shows.
    as_of = price[-1][0] if price else price_binance[-1][0]

    points = [(date.fromisoformat(day), value) for day, value in price]
    completed, current_r0 = detect_episodes(points, threshold=0.70)
    cycle_state: dict[str, Any] = {}
    if current_r0 is not None:
        start_day = completed[-1].trough_day if completed else points[0][0]
        drawdown = float(current_r0["drawdown_pct"])
        downturn = drawdown <= -20.0
        cycle_state = {
            "cycle_id": f"C{len(completed) + 1}",
            "start_date": start_day.isoformat(),
            "peak_date": current_r0["peak_day"],
            "peak_price": round(float(current_r0["peak_close"]), 2),
            "trough_date": current_r0["trough_day"],
            "drawdown_pct": round(drawdown, 2),
            "phase_id": 5 if downturn else 3,
            "phase_key": "downturn" if downturn else "expansion",
            "status": "unconfirmed",
            "label_type": "retrospective_candidate",
        }

    if stages and stages.get("cycle_clock"):
        stages["cycle_clock"]["next_halving"] = NEXT_HALVING_DATE.isoformat()
        stages["cycle_clock"]["days_until"] = (
            NEXT_HALVING_DATE - date.fromisoformat(as_of)
        ).days

    return {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": as_of,
        "price": {"source": "Yahoo Finance reference series", "rows": price},
        "binance": {"source": "Binance BTCUSDT", "rows": price_binance},
        "stablecoin": {
            "source": "DefiLlama",
            "reliable_from": STABLECOIN_RELIABLE_START,
            "rows": stablecoin,
        },
        "etf": {
            "source": "TFTC Bitcoin ETF Tracker",
            "daily": etf_daily,
            "cumulative": etf_cumulative,
        },
        "cycles": cycles,
        "current": {
            "label": current_cycle.get("label"),
            "start": current_start,
            "days": current_cycle.get("days"),
            "btc_price": latest_binance if latest_binance is not None else latest_price,
            "return_pct": current_cycle.get("return_pct"),
            "max_drawdown_pct": current_cycle.get("max_drawdown_pct"),
            "stablecoin_now": latest_stablecoin,
            "stablecoin_at_start": stablecoin_at_start,
            "etf_net_flow": current_cycle.get("etf_net_flow"),
        },
        "evidence": {
            "rows": evidence,
        },
        "stages": stages,
        "cycle_state": cycle_state,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export the public CMCI website payload")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--cycles", default=str(DEFAULT_CYCLES))
    parser.add_argument("--evidence", default=str(DEFAULT_EVIDENCE))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    payload = build_payload(Path(args.db), Path(args.cycles), Path(args.evidence))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "output": str(output),
                "bytes": output.stat().st_size,
                "as_of": payload["as_of"],
                "price_rows": len(payload["price"]["rows"]),
                "binance_rows": len(payload["binance"]["rows"]),
                "stablecoin_rows": len(payload["stablecoin"]["rows"]),
                "etf_rows": len(payload["etf"]["daily"]),
                "cycles": len(payload["cycles"]),
                "evidence": len(payload["evidence"]["rows"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())