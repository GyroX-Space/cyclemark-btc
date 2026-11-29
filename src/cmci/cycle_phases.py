"""R1 candidate phase labels for historical BTC cycles.

The six phases are descriptive, retrospective labels. Boundaries use explicit
price-structure rules and are reported with confidence, alternatives and
limitations. They are not model outputs and must not be used as real-time
signals or as causal evidence.
"""

from __future__ import annotations

import math
import statistics
from datetime import date, timedelta
from typing import Any, Iterable

PHASES: tuple[tuple[int, str], ...] = (
    (1, "底部形成与积累"),
    (2, "趋势启动与早期扩张"),
    (3, "全面扩张与繁荣"),
    (4, "顶部形成与分配"),
    (5, "趋势反转与下行"),
    (6, "深度调整与底部重构"),
)

# 2013-12 public-record high, outside the dataset that starts 2014-09-17.
PRIOR_ATH_FOR_FIRST_CYCLE = 1163.0
TREND_WINDOW = 200
TREND_HOLD_DAYS = 20
TOP_WINDOW_DAYS = 60
BOTTOM_WINDOW_DAYS = 60
TRANSITION_DAYS = 14
# DefiLlama's historical aggregate stablecoin series is visibly incomplete
# before 2020 (USDT itself is reported far below public records), so capital
# evidence is withheld for earlier phases instead of publishing misleading
# percentage changes.
STABLECOIN_RELIABLE_START = date(2020, 1, 1)


def load_series(registry: Any, code: str) -> list[tuple[date, float]]:
    indicator = registry.get_indicator(code)
    rows = registry.conn.execute(
        "SELECT observation_period_start, value FROM observations "
        "WHERE indicator_id = ? AND value IS NOT NULL "
        "ORDER BY observation_period_start, vintage_time_utc",
        (indicator.indicator_id,),
    ).fetchall()
    latest: dict[str, float] = {}
    for row in rows:
        latest[str(row["observation_period_start"])[:10]] = float(row["value"])
    return sorted((date.fromisoformat(day), value) for day, value in latest.items())


def moving_average(
    points: list[tuple[date, float]], window: int = TREND_WINDOW
) -> dict[date, float]:
    values: dict[date, float] = {}
    closes = [value for _, value in points]
    for index in range(window - 1, len(points)):
        values[points[index][0]] = sum(closes[index - window + 1 : index + 1]) / window
    return values


def trend_confirmation(
    points: list[tuple[date, float]],
    start: date,
    *,
    window: int = TREND_WINDOW,
    hold: int = TREND_HOLD_DAYS,
) -> date | None:
    averages = moving_average(points, window)
    run = 0
    for day, close in points:
        if day < start:
            continue
        average = averages.get(day)
        if average is None:
            continue
        if close > average:
            run += 1
            if run >= hold:
                return day
        else:
            run = 0
    return None


def first_close_above(
    points: list[tuple[date, float]], start: date, level: float
) -> date | None:
    for day, close in points:
        if day >= start and close > level:
            return day
    return None


def _close_on_or_before(points: list[tuple[date, float]], day: date) -> float | None:
    result = None
    for point_day, close in points:
        if point_day > day:
            break
        result = close
    return result


def _value_on_or_before(series: list[tuple[date, float]], day: date) -> float | None:
    return _close_on_or_before(series, day)


def phase_stats(
    points: list[tuple[date, float]],
    start: date,
    end: date,
    *,
    volume: list[tuple[date, float]] | None = None,
) -> dict[str, Any]:
    window = [(day, close) for day, close in points if start <= day <= end]
    if len(window) < 2:
        return {"days": len(window), "return_pct": None, "max_drawdown_pct": None,
                "annualized_vol_pct": None, "avg_volume": None}
    returns = [
        math.log(window[index][1] / window[index - 1][1])
        for index in range(1, len(window))
        if window[index - 1][1] > 0 and window[index][1] > 0
    ]
    peak = window[0][1]
    max_drawdown = 0.0
    for _, close in window:
        peak = max(peak, close)
        max_drawdown = min(max_drawdown, close / peak - 1.0)
    volumes = [
        value for day, value in (volume or []) if start <= day <= end and value > 0
    ]
    return {
        "days": len(window),
        "return_pct": round((window[-1][1] / window[0][1] - 1.0) * 100.0, 2),
        "max_drawdown_pct": round(max_drawdown * 100.0, 2),
        "annualized_vol_pct": (
            round(statistics.pstdev(returns) * math.sqrt(365.0) * 100.0, 2)
            if len(returns) > 1
            else None
        ),
        "avg_volume": round(statistics.fmean(volumes), 2) if volumes else None,
    }


def _capital_evidence(
    end: date,
    stablecoin: list[tuple[date, float]],
    etf_flow: list[tuple[date, float]],
    phase_start: date,
) -> list[str]:
    notes: list[str] = []
    if end >= STABLECOIN_RELIABLE_START:
        current = _value_on_or_before(stablecoin, end)
        prior = _value_on_or_before(stablecoin, end - timedelta(days=91))
        if current is not None and prior not in (None, 0):
            notes.append(
                f"稳定币总供应 13 周变化 {(current / prior - 1.0) * 100.0:+.2f}%"
            )
    flows = [value for day, value in etf_flow if phase_start <= day <= end]
    if flows:
        notes.append(f"区间 ETF 净流入合计 {sum(flows) / 1e8:+.2f} 亿美元")
    return notes


def label_cycle(
    *,
    cycle_id: str,
    start: date,
    peak: date,
    trough: date | None,
    prior_ath: float,
    points: list[tuple[date, float]],
    volume: list[tuple[date, float]],
    stablecoin: list[tuple[date, float]],
    etf_flow: list[tuple[date, float]],
    status: str,
) -> list[dict[str, Any]]:
    """Build candidate phase windows for one cycle."""
    confirmation = trend_confirmation(points, start)
    breakout = first_close_above(points, start, prior_ath)
    peak_pullback_start = peak - timedelta(days=TOP_WINDOW_DAYS)

    boundaries: list[tuple[int, str, date | None, date | None, str, list[str]]] = []
    boundaries.append(
        (
            1,
            "底部形成与积累",
            start,
            confirmation,
            "中",
            ["200 日均线上方连续 20 日确认趋势"],
        )
    )
    boundaries.append(
        (
            2,
            "趋势启动与早期扩张",
            confirmation,
            breakout,
            "中",
            [f"收盘首次突破上一轮周期高点 {prior_ath:.2f}"],
        )
    )
    boundaries.append(
        (
            3,
            "全面扩张与繁荣",
            breakout,
            peak_pullback_start,
            "中",
            ["突破前高后至顶部前 60 日"],
        )
    )
    boundaries.append(
        (
            4,
            "顶部形成与分配",
            peak_pullback_start,
            peak,
            "低",
            ["事后以顶部前 60 日标注，顶部日期来自收盘价序列"],
        )
    )

    last_day = points[-1][0]
    if trough is not None:
        deep_start = trough - timedelta(days=BOTTOM_WINDOW_DAYS)
        boundaries.append(
            (
                5,
                "趋势反转与下行",
                peak,
                deep_start,
                "中",
                ["顶部后至底部前 60 日"],
            )
        )
        boundaries.append(
            (
                6,
                "深度调整与底部重构",
                deep_start,
                trough,
                "低",
                ["事后以底部前 60 日标注"],
            )
        )
    else:
        boundaries.append(
            (
                5,
                "趋势反转与下行（未确认）",
                peak,
                last_day,
                "低",
                ["尚未达到 70% 回撤阈值，也未创出新高"],
            )
        )

    labels: list[dict[str, Any]] = []
    for phase_id, name, phase_start, phase_end, confidence, evidence in boundaries:
        if phase_start is None or phase_end is None or phase_end < phase_start:
            continue
        stats = phase_stats(points, phase_start, phase_end, volume=volume)
        evidence = list(evidence) + _capital_evidence(
            phase_end, stablecoin, etf_flow, phase_start
        )
        alternatives = [
            f"顶部窗口可改为 {TOP_WINDOW_DAYS}±30 日",
            f"底部窗口可改为 {BOTTOM_WINDOW_DAYS} 或 90 日",
        ]
        if (
            phase_id <= 3
            and stats["max_drawdown_pct"] is not None
            and stats["max_drawdown_pct"] <= -40.0
        ):
            confidence = "低"
            evidence.append(
                f"区间内最大回撤 {stats['max_drawdown_pct']}%，包含失败突破或二次探底"
            )
            alternatives.append("可将本阶段延长至下一次持续突破，失败突破不单独视为扩张确认")
        labels.append(
            {
                "cycle_id": cycle_id,
                "phase_id": phase_id,
                "phase_name": name,
                "phase_start": phase_start.isoformat(),
                "phase_end": phase_end.isoformat(),
                "boundary_confidence": confidence,
                "label_type": "retrospective",
                "label_method": "R1-v0.1 price structure + available capital series",
                "transition_days": TRANSITION_DAYS,
                "status": status,
                "evidence": evidence,
                "alternative_labels": alternatives,
                "limitations": [
                    "阶段边界是候选规则，不是自然规律",
                    "缺少长期持有者、杠杆与完整链上结构数据",
                    "事后标签可使用未来信息，不能用于实时信号",
                    *(
                        ["DefiLlama 稳定币历史在 2020 年前明显低估，未用于本阶段资金证据"]
                        if phase_end < STABLECOIN_RELIABLE_START
                        else []
                    ),
                ],
                "stats": stats,
            }
        )
    return labels


def windows_overlap(labels: Iterable[dict[str, Any]]) -> bool:
    ordered = sorted(labels, key=lambda item: item["phase_start"])
    for previous, current in zip(ordered, ordered[1:]):
        if current["phase_start"] < previous["phase_end"]:
            return True
    return False