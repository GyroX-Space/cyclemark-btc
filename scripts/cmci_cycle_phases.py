"""Generate R1 candidate phase labels for historical BTC cycles."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cmci.cycle_framework import detect_episodes  # noqa: E402
from cmci.cycle_phases import (  # noqa: E402
    PRIOR_ATH_FOR_FIRST_CYCLE,
    label_cycle,
    load_series,
    windows_overlap,
)
from cmci.registry import Registry  # noqa: E402
from cmci.stages import build_stages  # noqa: E402

PRICE_CODE = "BTC_USD_OHLCV"
VOLUME_CODE = "BTC_VOLUME"
STABLECOIN_CODE = "STABLECOIN_TOTAL_SUPPLY"
ETF_FLOW_CODE = "BTC_SPOT_ETF_NET_FLOW"


def cycle_start(points: list[tuple[date, float]], peak: date, previous_trough: date | None) -> tuple[date, float]:
    if previous_trough is not None:
        for day, close in points:
            if day == previous_trough:
                return day, close
    day, close = min(
        (point for point in points if point[0] <= peak), key=lambda point: point[1]
    )
    return day, close


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# BTC 大周期六阶段候选标签 v0.1（R1）",
        "",
        f"生成时间（UTC）：{report['generated_at_utc']}",
        "",
        f"方法：{report['method']}",
        "",
        "本文件是历史事后标签，不是实时模型信号，也不是因果证据。每个周期允许阶段缺失、过渡区与替代划分。",
        "",
    ]
    for cycle in report["cycles"]:
        lines.append(f"## {cycle['cycle_id']}（{cycle['status']}）")
        lines.append("")
        lines.append(
            f"候选区间：{cycle['start_day']} → {cycle['peak_day']}"
            + (f" → {cycle['trough_day']}" if cycle.get("trough_day") else " → 底部未确认")
        )
        lines.append("")
        lines.append("| 阶段 | 区间 | 天数 | 区间收益 | 最大回撤 | 年化波动 | 边界置信度 | 当时 L2 |")
        lines.append("|---|---|---:|---:|---:|---:|---|---|")
        for label in cycle["phases"]:
            stats = label["stats"]
            lines.append(
                f"| {label['phase_id']}. {label['phase_name']} | "
                f"{label['phase_start']} → {label['phase_end']} | {stats['days']} | "
                f"{stats['return_pct']}% | {stats['max_drawdown_pct']}% | "
                f"{stats['annualized_vol_pct']}% | {label['boundary_confidence']} | "
                f"{label.get('realtime_l2') or '—'} |"
            )
        lines.append("")
        for label in cycle["phases"]:
            notes = "；".join(label["evidence"])
            lines.append(f"- {label['phase_id']}. {label['phase_name']}：{notes}")
        lines.append("")
    lines.append("## 使用限制")
    lines.append("")
    lines.append("- 顶部/底部窗口是候选规则；替代窗口见 JSON 的 `alternative_labels`。")
    lines.append("- 阶段 1–3 内若最大回撤 ≤ -40%，边界置信度降为“低”，视为包含失败突破或二次探底，应结合替代划分使用。")
    lines.append("- 2015 年以前不在样本内；C1 的“上一轮周期高点”使用公开记录的 2013-12 高点。")
    lines.append("- 当前周期未达到 70% 回撤阈值，阶段 5 标记为未确认，不构成底部判断。")
    lines.append("- DefiLlama 稳定币历史在 2020 年前明显低估（USDT 自身即远低于公开记录），因此 2020 年前的阶段不引用稳定币资金证据。")
    lines.append("- 阶段标签只用于历史分组，不得作为实时信号或同一窗口的因果证明。")
    lines.append("- “当时 L2”是同一日期只使用可得数据的实时模型标签，与事后六阶段不一致是正常现象，两者不能互相替代。")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="CMCI candidate cycle phase labels")
    parser.add_argument("--db", default=str(ROOT / "data" / "cmci" / "cmci.db"))
    parser.add_argument(
        "--json", default=str(ROOT / "data" / "cmci" / "cycles" / "cycle-phases.json")
    )
    parser.add_argument(
        "--csv", default=str(ROOT / "data" / "cmci" / "cycles" / "cycle-phases.csv")
    )
    parser.add_argument(
        "--markdown", default=str(ROOT / "docs" / "cmci-btc-cycle-phases-v0.1.md")
    )
    args = parser.parse_args()

    registry = Registry(args.db)
    try:
        points = load_series(registry, PRICE_CODE)
        volume = load_series(registry, VOLUME_CODE)
        stablecoin = load_series(registry, STABLECOIN_CODE)
        etf_flow = load_series(registry, ETF_FLOW_CODE)
    finally:
        registry.close()

    episodes, current = detect_episodes(points, threshold=0.70)
    cycles: list[dict[str, Any]] = []
    previous_trough: date | None = None
    for index, episode in enumerate(episodes):
        start_day, start_close = cycle_start(points, episode.peak_day, previous_trough)
        prior_ath = (
            PRIOR_ATH_FOR_FIRST_CYCLE if index == 0 else episodes[index - 1].peak_close
        )
        phases = label_cycle(
            cycle_id=f"C{index + 1}",
            start=start_day,
            peak=episode.peak_day,
            trough=episode.trough_day,
            prior_ath=prior_ath,
            points=points,
            volume=volume,
            stablecoin=stablecoin,
            etf_flow=etf_flow,
            status="completed",
        )
        cycles.append(
            {
                "cycle_id": f"C{index + 1}",
                "status": "completed",
                "start_day": start_day.isoformat(),
                "start_close": round(start_close, 4),
                "peak_day": episode.peak_day.isoformat(),
                "peak_close": round(episode.peak_close, 4),
                "trough_day": episode.trough_day.isoformat(),
                "trough_close": round(episode.trough_close, 4),
                "drawdown_pct": round(episode.drawdown * 100.0, 4),
                "phases": phases,
            }
        )
        previous_trough = episode.trough_day

    if current is not None:
        peak_day = date.fromisoformat(current["peak_day"])
        start_day, start_close = cycle_start(points, peak_day, previous_trough)
        prior_ath = episodes[-1].peak_close if episodes else PRIOR_ATH_FOR_FIRST_CYCLE
        phases = label_cycle(
            cycle_id=f"C{len(episodes) + 1}",
            start=start_day,
            peak=peak_day,
            trough=None,
            prior_ath=prior_ath,
            points=points,
            volume=volume,
            stablecoin=stablecoin,
            etf_flow=etf_flow,
            status="unconfirmed",
        )
        cycles.append(
            {
                "cycle_id": f"C{len(episodes) + 1}",
                "status": "unconfirmed",
                "start_day": start_day.isoformat(),
                "start_close": round(start_close, 4),
                "peak_day": current["peak_day"],
                "peak_close": round(current["peak_close"], 4),
                "trough_day": current["trough_day"],
                "trough_close": round(current["trough_close"], 4),
                "drawdown_pct": current["drawdown_pct"],
                "phases": phases,
            }
        )

    try:
        timeline = build_stages(args.db)["timeline"]
    except Exception as exc:  # noqa: BLE001 - labels still work without L2
        print(f"stage timeline skipped: {exc}", file=sys.stderr)
        timeline = []

    def l2_at(day: str) -> str | None:
        key = None
        for item in timeline:
            if item["date"] <= day:
                key = item["crypto"]
            else:
                break
        return key

    for cycle in cycles:
        for label in cycle["phases"]:
            label["realtime_l2"] = l2_at(label["phase_start"])

    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": (
            "事后候选标签：阶段 1 以 200 日均线上方连续 20 日确认趋势；阶段 2 至首次"
            "突破上一轮周期高点；阶段 3 至顶部前 60 日；阶段 4 为顶部前 60 日；"
            "阶段 5 为顶部后至底部前 60 日；阶段 6 为底部前 60 日。"
        ),
        "cycles": cycles,
    }
    if any(windows_overlap(cycle["phases"]) for cycle in cycles):
        raise SystemExit("阶段窗口出现重叠，拒绝输出")

    json_target = Path(args.json)
    json_target.parent.mkdir(parents=True, exist_ok=True)
    json_target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    csv_target = Path(args.csv)
    with csv_target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "cycle_id", "status", "phase_id", "phase_name", "phase_start",
                "phase_end", "days", "return_pct", "max_drawdown_pct",
                "annualized_vol_pct", "boundary_confidence",
            ]
        )
        for cycle in cycles:
            for label in cycle["phases"]:
                stats = label["stats"]
                writer.writerow(
                    [
                        cycle["cycle_id"], cycle["status"], label["phase_id"],
                        label["phase_name"], label["phase_start"], label["phase_end"],
                        stats["days"], stats["return_pct"], stats["max_drawdown_pct"],
                        stats["annualized_vol_pct"], label["boundary_confidence"],
                    ]
                )

    markdown_target = Path(args.markdown)
    markdown_target.parent.mkdir(parents=True, exist_ok=True)
    markdown_target.write_text(render_markdown(report), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"\njson={json_target}\ncsv={csv_target}\nmarkdown={markdown_target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())