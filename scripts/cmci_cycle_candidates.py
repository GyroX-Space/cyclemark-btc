"""Print and store candidate BTC cycle boundaries (R0 research groundwork)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cmci.cycle_framework import detect_episodes  # noqa: E402
from cmci.registry import Registry  # noqa: E402

PRICE_CODE = "BTC_USD_OHLCV"


def load_closes(registry: Registry) -> list[tuple[date, float]]:
    indicator = registry.get_indicator(PRICE_CODE)
    rows = registry.conn.execute(
        "SELECT observation_period_start, value FROM observations "
        "WHERE indicator_id = ? AND value IS NOT NULL "
        "ORDER BY observation_period_start, vintage_time_utc",
        (indicator.indicator_id,),
    ).fetchall()
    latest: dict[str, float] = {}
    for row in rows:
        latest[str(row["observation_period_start"])[:10]] = float(row["value"])
    return sorted(
        (date.fromisoformat(day), close) for day, close in latest.items()
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="CMCI candidate cycle boundaries")
    parser.add_argument("--db", default=str(ROOT / "data" / "cmci" / "cmci.db"))
    parser.add_argument("--threshold", type=float, default=0.70)
    parser.add_argument(
        "--output", default=str(ROOT / "data" / "cmci" / "cycles" / "cycle-candidates.json")
    )
    args = parser.parse_args()

    registry = Registry(args.db)
    try:
        points = load_closes(registry)
    finally:
        registry.close()

    episodes, current = detect_episodes(points, threshold=args.threshold)
    cycles: list[dict[str, object]] = []
    previous_trough: date | None = None
    for index, episode in enumerate(episodes, start=1):
        if previous_trough is None:
            start_day, start_close = min(
                (point for point in points if point[0] <= episode.peak_day),
                key=lambda point: point[1],
            )
        else:
            start_day, start_close = previous_trough, episode_start_close(
                points, previous_trough
            )
        cycles.append(
            {
                "cycle_id": f"C{index}",
                "start_day": start_day.isoformat(),
                "start_close": round(start_close, 4),
                **episode.to_dict(),
                "status": "completed",
            }
        )
        previous_trough = episode.trough_day

    if current is not None:
        if previous_trough is None:
            start_day, start_close = min(
                (point for point in points if point[0] <= date.fromisoformat(current["peak_day"])),
                key=lambda point: point[1],
            )
        else:
            start_day, start_close = previous_trough, episode_start_close(
                points, previous_trough
            )
        cycles.append(
            {
                "cycle_id": f"C{len(episodes) + 1}",
                "start_day": start_day.isoformat(),
                "start_close": round(start_close, 4),
                "peak_day": current["peak_day"],
                "peak_close": round(current["peak_close"], 4),
                "trough_day": current["trough_day"],
                "trough_close": round(current["trough_close"], 4),
                "drawdown_pct": current["drawdown_pct"],
                "decline_days": (
                    date.fromisoformat(current["trough_day"])
                    - date.fromisoformat(current["peak_day"])
                ).days,
                "status": "unconfirmed",
                "threshold_met": current["threshold_met"],
            }
        )

    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "price_code": PRICE_CODE,
        "method": (
            "Price-only candidate rule: a peak-to-trough close decline of at least "
            f"{args.threshold * 100:.0f}% defines a major drawdown; an episode is "
            "completed only after a new high above the prior peak."
        ),
        "first_day": points[0][0].isoformat() if points else None,
        "last_day": points[-1][0].isoformat() if points else None,
        "cycles": cycles,
    }
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\noutput={target}")
    return 0


def episode_start_close(points: list[tuple[date, float]], day: date) -> float:
    for point_day, close in points:
        if point_day == day:
            return close
    raise LookupError(f"missing price for {day}")


if __name__ == "__main__":
    raise SystemExit(main())