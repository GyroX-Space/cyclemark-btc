"""Run a full-range historical replay for the sealed CMCI dataset.

Month-end snapshots cover 2015-01-01 through the latest complete data day;
explicit key windows are added for audit review. Every snapshot is recorded in
``replay_jobs`` with a deterministic hash, and a compact summary is written for
the acceptance report.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cmci.replay import ReplayService  # noqa: E402
from cmci.registry import Registry  # noqa: E402

DEFAULT_KEY_WINDOWS = (
    "2015-12-31",  # 2015-2016 market backdrop
    "2017-12-31",  # 2017 expansion peak
    "2018-12-31",  # 2018 drawdown
    "2020-03-12",  # global liquidity shock
    "2021-12-31",  # 2021 expansion peak
    "2022-12-31",  # tightening and drawdown
    "2023-12-31",  # repair
    "2024-01-11",  # spot ETF approval
    "2024-04-21",  # first post-halving day
    "2026-11-28",  # latest complete data day
)


def month_end_days(start: date, end: date) -> list[date]:
    days: list[date] = []
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        if cursor.month == 12:
            following = date(cursor.year + 1, 1, 1)
        else:
            following = date(cursor.year, cursor.month + 1, 1)
        last = following - timedelta(days=1)
        day = min(last, end)
        if day >= start:
            days.append(day)
        cursor = following
    return days


def latest_complete_day(registry: Registry) -> date:
    row = registry.conn.execute(
        "SELECT MAX(observation_period_end) AS latest FROM observations"
    ).fetchone()
    if row is None or row["latest"] is None:
        raise SystemExit("数据库没有可用观测，无法确定回放终点")
    return date.fromisoformat(str(row["latest"])[:10])


def parse_days(value: str) -> list[date]:
    return [date.fromisoformat(item.strip()) for item in value.split(",") if item.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="CMCI full-range replay")
    parser.add_argument("--db", default=str(ROOT / "data" / "cmci" / "cmci.db"))
    parser.add_argument("--dataset", default="CMCI-CORE-2015")
    parser.add_argument("--version", type=int, default=None)
    parser.add_argument("--start", default="2015-01-01")
    parser.add_argument("--end", default=None, help="default: latest complete data day")
    parser.add_argument(
        "--key-windows", default=",".join(DEFAULT_KEY_WINDOWS),
        help="comma separated as-of dates for audit spot checks",
    )
    parser.add_argument(
        "--output-dir", default=str(ROOT / "data" / "cmci" / "replays" / "full-range")
    )
    parser.add_argument(
        "--keep-snapshots",
        action="store_true",
        help="persist per-point CSV snapshots; off by default to limit disk use",
    )
    parser.add_argument(
        "--summary", default=str(ROOT / "data" / "cmci" / "replay-full-range.json")
    )
    parser.add_argument("--created-by", default="cmci_replay_range")
    args = parser.parse_args()

    registry = Registry(args.db)
    try:
        service = ReplayService(registry)
        start = date.fromisoformat(args.start)
        end = date.fromisoformat(args.end) if args.end else latest_complete_day(registry)
        if end < start:
            raise SystemExit("回放终点早于起点")

        dates = set(month_end_days(start, end))
        dates.add(start)
        dates.update(parse_days(args.key_windows))
        dates = sorted(day for day in dates if start <= day <= end)

        points: list[dict[str, object]] = []
        for index, day in enumerate(dates, start=1):
            as_of = f"{day.isoformat()}T23:59:59Z"
            result = service.replay_dataset(
                args.dataset,
                as_of=as_of,
                version_no=args.version,
                created_by=args.created_by,
                output_dir=args.output_dir if args.keep_snapshots else None,
                write_snapshot=args.keep_snapshots,
            )
            report = result.report
            points.append(
                {
                    "as_of": report["as_of_utc"],
                    "replay_job_id": result.job.replay_job_id,
                    "row_count": report["row_count"],
                    "replay_result_hash": report["replay_result_hash"],
                    "partition_counts": report["partition_counts"],
                    "members_without_data": len(report["members_without_data"]),
                }
            )
            print(
                f"[{index}/{len(dates)}] {day.isoformat()} rows={report['row_count']} "
                f"missing_members={len(report['members_without_data'])}",
                flush=True,
            )

        version = service.resolve_version(args.dataset, args.version)
        summary = {
            "dataset": args.dataset,
            "version_no": version.version_no,
            "dataset_version_id": version.dataset_version_id,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "snapshot_count": len(points),
            "snapshot_dir": str(args.output_dir) if args.keep_snapshots else None,
            "min_row_count": min(point["row_count"] for point in points),
            "max_row_count": max(point["row_count"] for point in points),
            "points": points,
        }
        target = Path(args.summary)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"snapshots={len(points)} rows={summary['min_row_count']}.."
            f"{summary['max_row_count']} summary={target}"
        )
        return 0
    finally:
        registry.close()


if __name__ == "__main__":
    raise SystemExit(main())