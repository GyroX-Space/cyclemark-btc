"""D2 market-data comparison: Yahoo Finance vs Binance reference series.

The comparison works only on registered observations. It answers the questions
the data plan asks for: coverage, missing days, duplicate vintages, close-price
differences and the resulting primary/backup decision.

Kraken full-history OHLCVT requires a manual CSV export and has no public
keyless endpoint. It is recorded as unavailable rather than approximated.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .registry import Registry

PAIRS: tuple[dict[str, str], ...] = (
    {
        "asset": "BTC",
        "yahoo": "BTC_USD_OHLCV",
        "binance": "BTC_USDT_CLOSE_BINANCE",
        "yahoo_volume": "BTC_VOLUME",
        "binance_volume": "BTC_USDT_VOLUME_BINANCE",
    },
    {
        "asset": "ETH",
        "yahoo": "ETH_USD_OHLCV",
        "binance": "ETH_USDT_CLOSE_BINANCE",
        "yahoo_volume": "",
        "binance_volume": "ETH_USDT_VOLUME_BINANCE",
    },
)

YAHOO_PROVIDER = "Yahoo Finance"
BINANCE_PROVIDER = "Binance"
ANOMALY_THRESHOLD = 0.02
TOP_ANOMALIES = 10

KRAKEN = {
    "status": "unavailable",
    "series": ["BTC/USD", "ETH/USD"],
    "reason": (
        "Kraken 完整历史 OHLCVT 仅提供手动导出 CSV，且没有无需密钥的公开历史接口；"
        "本轮未取得数据，不做估算或模拟。"
    ),
    "next_step": "如需加入，先手动导出 BTCUSD/ETHUSD 全历史 OHLCVT CSV，再运行 D2-Kraken 导入。",
}

DECISION = {
    "BTC": {
        "primary": "BTC_USDT_CLOSE_BINANCE",
        "primary_scope": "Binance BTCUSDT 现货单一场所，USDT 计价，UTC 日线",
        "backup": "BTC_USD_OHLCV",
        "backup_scope": "Yahoo Finance BTC-USD 参考序列，USD 计价",
        "usage": (
            "2017-08-17 起重叠区间以 Binance 为主序列，用于日频收益、波动与回撤；"
            "2014-09-17 至 2017-08-16 仅使用 Yahoo 延伸，并在数据集中标记为不同场所/计价口径。"
        ),
    },
    "ETH": {
        "primary": "ETH_USDT_CLOSE_BINANCE",
        "primary_scope": "Binance ETHUSDT 现货单一场所，USDT 计价，UTC 日线",
        "backup": "ETH_USD_OHLCV",
        "backup_scope": "Yahoo Finance ETH-USD 参考序列，USD 计价",
        "usage": (
            "2017-08-17 起重叠区间以 Binance 为主序列；Yahoo ETH 覆盖起点较晚，"
            "不用于补充 2015-2017 的空缺，缺失区间按不可用处理。"
        ),
    },
}


def _percentile(values: list[float], fraction: float) -> float | None:
    """Linear-interpolated percentile; fraction in [0, 1]."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _iso(day: date) -> str:
    return day.isoformat()


def _load_series(
    conn: Any, code: str, provider: str
) -> tuple[dict[date, float], list[date]]:
    """Latest vintage per day for one indicator/provider pair."""
    if not code:
        return {}, []
    rows = conn.execute(
        """
        SELECT o.observation_period_start AS period,
               o.vintage_time_utc AS vintage,
               o.value AS value
        FROM observations o
        JOIN indicators i ON i.indicator_id = o.indicator_id
        JOIN data_sources s ON s.source_id = o.source_id
        WHERE i.indicator_code = ? AND s.provider = ? AND o.value IS NOT NULL
        ORDER BY o.observation_period_start, o.vintage_time_utc
        """,
        (code, provider),
    ).fetchall()
    series: dict[date, float] = {}
    counts: dict[date, int] = {}
    for row in rows:
        day = date.fromisoformat(str(row["period"])[:10])
        series[day] = float(row["value"])
        counts[day] = counts.get(day, 0) + 1
    duplicates = sorted(day for day, count in counts.items() if count > 1)
    return series, duplicates


def _summary(series: dict[date, float], duplicates: list[date]) -> dict[str, Any]:
    if not series:
        return {
            "observations": 0,
            "first_day": None,
            "last_day": None,
            "duplicate_days": 0,
            "duplicate_examples": [],
        }
    days = sorted(series)
    return {
        "observations": len(days),
        "first_day": _iso(days[0]),
        "last_day": _iso(days[-1]),
        "duplicate_days": len(duplicates),
        "duplicate_examples": [_iso(day) for day in duplicates[:5]],
    }


def _calendar_days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def _change_stats(
    pairs: list[tuple[date, float]]
) -> dict[str, Any]:
    if not pairs:
        return {
            "samples": 0,
            "median_abs_pct": None,
            "p95_abs_pct": None,
            "max_abs_pct": None,
            "max_abs_day": None,
            "worst_signed_pct": None,
            "over_1pct": 0,
            "over_2pct": 0,
            "over_5pct": 0,
        }
    signed = [value for _, value in pairs]
    absolute = [abs(value) for value in signed]
    worst_day, worst_value = max(pairs, key=lambda item: abs(item[1]))
    return {
        "samples": len(pairs),
        "median_abs_pct": round((_percentile(absolute, 0.5) or 0.0) * 100.0, 4),
        "p95_abs_pct": round((_percentile(absolute, 0.95) or 0.0) * 100.0, 4),
        "max_abs_pct": round(abs(worst_value) * 100.0, 4),
        "max_abs_day": _iso(worst_day),
        "worst_signed_pct": round(worst_value * 100.0, 4),
        "over_1pct": sum(1 for value in absolute if value > 0.01),
        "over_2pct": sum(1 for value in absolute if value > 0.02),
        "over_5pct": sum(1 for value in absolute if value > 0.05),
    }


def compare_series(
    yahoo: dict[date, float],
    binance: dict[date, float],
) -> dict[str, Any]:
    """Compare two close series on their overlapping calendar window."""
    if not yahoo or not binance:
        return {
            "overlap": None,
            "missing": {},
            "differences": {"samples": 0},
            "lag_one_differences": {"samples": 0},
            "anomalies": [],
        }

    start = max(min(yahoo), min(binance))
    end = min(max(yahoo), max(binance))
    if start > end:
        return {
            "overlap": None,
            "missing": {},
            "differences": {"samples": 0},
            "lag_one_differences": {"samples": 0},
            "anomalies": [],
        }

    calendar = _calendar_days(start, end)
    missing_yahoo = [day for day in calendar if day not in yahoo]
    missing_binance = [day for day in calendar if day not in binance]
    common = sorted(set(yahoo) & set(binance) & set(calendar))

    same_day = [
        (day, binance[day] / yahoo[day] - 1.0)
        for day in common
        if yahoo[day] > 0
    ]
    lag_one = [
        (day, binance[day] / yahoo[day - timedelta(days=1)] - 1.0)
        for day in common
        if (day - timedelta(days=1)) in yahoo and yahoo[day - timedelta(days=1)] > 0
    ]
    anomalies = [
        {
            "day": _iso(day),
            "binance_div_yahoo_minus_1_pct": round(change * 100.0, 4),
            "yahoo_close": round(yahoo[day], 6),
            "binance_close": round(binance[day], 6),
        }
        for day, change in sorted(same_day, key=lambda item: abs(item[1]), reverse=True)
        if abs(change) >= ANOMALY_THRESHOLD
    ][:TOP_ANOMALIES]

    return {
        "overlap": {
            "start": _iso(start),
            "end": _iso(end),
            "calendar_days": len(calendar),
            "common_days": len(common),
            "common_share_pct": round(len(common) / len(calendar) * 100.0, 2),
        },
        "missing": {
            "yahoo_days": len(missing_yahoo),
            "binance_days": len(missing_binance),
            "both_days": len(set(missing_yahoo) & set(missing_binance)),
            "yahoo_first": [_iso(day) for day in missing_yahoo[:5]],
            "binance_first": [_iso(day) for day in missing_binance[:5]],
        },
        "differences": _change_stats(same_day),
        "lag_one_differences": _change_stats(lag_one),
        "anomalies": anomalies,
    }


def build_report(registry: Registry) -> dict[str, Any]:
    conn = registry.conn
    pairs: dict[str, Any] = {}
    for spec in PAIRS:
        asset = spec["asset"]
        yahoo, yahoo_duplicates = _load_series(conn, spec["yahoo"], YAHOO_PROVIDER)
        binance, binance_duplicates = _load_series(conn, spec["binance"], BINANCE_PROVIDER)
        comparison = compare_series(yahoo, binance)
        pairs[asset] = {
            "codes": {
                "yahoo": spec["yahoo"],
                "binance": spec["binance"],
            },
            "sources": {
                "yahoo": _summary(yahoo, yahoo_duplicates),
                "binance": _summary(binance, binance_duplicates),
            },
            **comparison,
            "decision": DECISION[asset],
        }

    volumes = {
        "BTC": _volume_summary(conn, PAIRS[0]["yahoo_volume"], PAIRS[0]["binance_volume"]),
        "ETH": _volume_summary(conn, PAIRS[1]["yahoo_volume"], PAIRS[1]["binance_volume"]),
        "caveat": (
            "Yahoo 成交量与 Binance 成交量计价单位不同（Yahoo BTC-USD 报价口径 vs Binance 基础币数量），"
            "且均为单一场内口径，不能互相替代或加总；本报告只核对覆盖，不比较数值大小。"
        ),
    }

    return {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "method": (
            "按 UTC 日对齐；同一指标同一日存在多个 vintage 时取最新 vintage。"
            "价格差异定义为 Binance / Yahoo - 1（%），仅在同一日历日内比较。"
        ),
        "pairs": pairs,
        "volumes": volumes,
        "kraken": KRAKEN,
    }


def _volume_summary(conn: Any, yahoo_code: str, binance_code: str) -> dict[str, Any]:
    yahoo, yahoo_duplicates = _load_series(conn, yahoo_code, YAHOO_PROVIDER)
    binance, binance_duplicates = _load_series(conn, binance_code, BINANCE_PROVIDER)
    return {
        "yahoo": _summary(yahoo, yahoo_duplicates) if yahoo_code else {"observations": 0},
        "binance": _summary(binance, binance_duplicates),
    }


def _format_day(value: Any) -> str:
    return str(value) if value else "—"


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# D2 行情数据源比较：Yahoo vs Binance")
    lines.append("")
    lines.append(f"生成时间（UTC）：{report['generated_at_utc']}")
    lines.append("")
    lines.append(f"方法：{report['method']}")
    lines.append("")

    for asset, item in report["pairs"].items():
        yahoo = item["sources"]["yahoo"]
        binance = item["sources"]["binance"]
        overlap = item["overlap"] or {}
        differences = item["differences"]
        lag_one = item["lag_one_differences"]
        missing = item["missing"]
        lines.append(f"## {asset}")
        lines.append("")
        lines.append("| 数据源 | 指标 | 起点 | 终点 | 观测日 | 重复 vintage 日 |")
        lines.append("|---|---|---|---|---|---|")
        lines.append(
            f"| Yahoo | `{item['codes']['yahoo']}` | {_format_day(yahoo.get('first_day'))} | "
            f"{_format_day(yahoo.get('last_day'))} | {yahoo.get('observations', 0)} | "
            f"{yahoo.get('duplicate_days', 0)} |"
        )
        lines.append(
            f"| Binance | `{item['codes']['binance']}` | {_format_day(binance.get('first_day'))} | "
            f"{_format_day(binance.get('last_day'))} | {binance.get('observations', 0)} | "
            f"{binance.get('duplicate_days', 0)} |"
        )
        lines.append("")
        if not overlap:
            lines.append("两序列没有重叠区间，无法比较收盘价。")
            lines.append("")
            continue
        lines.append(
            f"重叠区间：{overlap['start']} 至 {overlap['end']}，"
            f"自然日 {overlap['calendar_days']} 天，共同观测 {overlap['common_days']} 天"
            f"（{overlap['common_share_pct']}%）。"
        )
        lines.append("")
        lines.append("| 项目 | 数值 |")
        lines.append("|---|---|")
        lines.append(f"| Yahoo 缺失日 | {missing['yahoo_days']} |")
        lines.append(f"| Binance 缺失日 | {missing['binance_days']} |")
        lines.append(f"| 双方同时缺失 | {missing['both_days']} |")
        lines.append(f"| 同日差异中位数（绝对值） | {differences['median_abs_pct']}% |")
        lines.append(f"| 同日差异 P95（绝对值） | {differences['p95_abs_pct']}% |")
        lines.append(
            f"| 同日差异最大值 | {differences['max_abs_pct']}%（{differences['max_abs_day']}） |"
        )
        lines.append(f"| 差异超过 1% 的天数 | {differences['over_1pct']} |")
        lines.append(f"| 差异超过 2% 的天数 | {differences['over_2pct']} |")
        lines.append(f"| 差异超过 5% 的天数 | {differences['over_5pct']} |")
        lines.append(
            f"| 错一日对照中位数（绝对值） | {lag_one['median_abs_pct']}% "
            f"（样本 {lag_one['samples']}） |"
        )
        lines.append("")
        if item["anomalies"]:
            lines.append("差异最大的交易日（|差异| ≥ 2%）：")
            lines.append("")
            lines.append("| 日期 | Binance / Yahoo - 1 | Yahoo 收盘 | Binance 收盘 |")
            lines.append("|---|---|---|---|")
            for anomaly in item["anomalies"]:
                lines.append(
                    f"| {anomaly['day']} | {anomaly['binance_div_yahoo_minus_1_pct']}% | "
                    f"{anomaly['yahoo_close']} | {anomaly['binance_close']} |"
                )
            lines.append("")
        else:
            lines.append("没有 |差异| ≥ 2% 的交易日。")
            lines.append("")
        decision = item["decision"]
        lines.append("口径决定：")
        lines.append("")
        lines.append(f"- 主序列：`{decision['primary']}`（{decision['primary_scope']}）")
        lines.append(f"- 备序列：`{decision['backup']}`（{decision['backup_scope']}）")
        lines.append(f"- 使用方式：{decision['usage']}")
        lines.append("")

    lines.append("## 成交量口径")
    lines.append("")
    lines.append(report["volumes"]["caveat"])
    lines.append("")
    for asset, item in report["volumes"].items():
        if asset == "caveat":
            continue
        yahoo = item["yahoo"]
        binance = item["binance"]
        lines.append(
            f"- {asset}：Yahoo 观测 {yahoo.get('observations', 0)} 日"
            f"（{_format_day(yahoo.get('first_day'))} 至 {_format_day(yahoo.get('last_day'))}）；"
            f"Binance 观测 {binance.get('observations', 0)} 日"
            f"（{_format_day(binance.get('first_day'))} 至 {_format_day(binance.get('last_day'))}）。"
        )
    lines.append("")
    lines.append("## Kraken")
    lines.append("")
    lines.append(f"状态：{report['kraken']['status']}")
    lines.append("")
    lines.append(report["kraken"]["reason"])
    lines.append("")
    lines.append(report["kraken"]["next_step"])
    lines.append("")
    return "\n".join(lines)


def write_outputs(
    report: dict[str, Any], json_path: str | Path, markdown_path: str | Path
) -> tuple[Path, Path]:
    json_target = Path(json_path)
    markdown_target = Path(markdown_path)
    json_target.parent.mkdir(parents=True, exist_ok=True)
    markdown_target.parent.mkdir(parents=True, exist_ok=True)
    json_target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    markdown_target.write_text(render_markdown(report), encoding="utf-8")
    return json_target, markdown_target