"""Market stage classification for CMCI.

Two levels are produced from point-in-time data:

- Level 1, macro regime: liquidity direction (easing / neutral / tightening)
  crossed with stress (low / elevated / high).
- Level 2, crypto cycle phase: accumulation / markup / distribution / markdown,
  derived from trend, momentum and capital-flow confirmation.

The rules are explicit and intentionally simple. They are descriptive, not a
forecast, and every current label ships with the inputs that produced it.
"""

from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable

from .registry import Registry

MACRO_CODES = (
    "US_10Y_REAL_YIELD",
    "USD_BROAD_INDEX",
    "FED_BALANCE_SHEET",
    "FED_FUNDS_RATE",
    "VIX",
    "HY_CREDIT_SPREAD",
)
PRICE_CODE = "BTC_USD_OHLCV"
STABLECOIN_CODE = "STABLECOIN_TOTAL_SUPPLY"
ETF_FLOW_CODE = "BTC_SPOT_ETF_NET_FLOW"

MACRO_START = date(2015, 1, 1)
WEEK = 7
HALVING_DAYS = 1460
MACRO_LIQUIDITY_THRESHOLD = 2.0
MACRO_CONFIRM_WEEKS = 4

STAGE_KEYS = {
    "Expansion": "expansion",
    "Late cycle": "late_cycle",
    "Contraction": "contraction",
    "Repair": "repair",
    "Neutral": "neutral",
    "Stress": "stress",
}
PHASE_KEYS = {
    "Accumulation": "accumulation",
    "Markup": "markup",
    "Distribution": "distribution",
    "Markdown": "markdown",
}
# DefiLlama's aggregate history before 2020 is visibly incomplete; capital-flow
# votes and drivers are withheld before this date rather than publishing a
# misleading confidence boost.
STABLECOIN_RELIABLE_START = date(2020, 1, 1)

MACRO_RISK = {
    "expansion": 1.0,
    "repair": 0.5,
    "neutral": 0.0,
    "stress": -0.5,
    "late_cycle": -0.5,
    "contraction": -1.0,
}
PHASE_RISK = {
    "markup": 1.0,
    "accumulation": 0.5,
    "distribution": -0.5,
    "markdown": -1.0,
}


@dataclass(frozen=True, slots=True)
class SeriesPoint:
    period: date
    available: date
    value: float


def _parse_day(value: Any) -> date:
    return date.fromisoformat(str(value)[:10])


def _pct_change(new: float, old: float) -> float | None:
    if old == 0:
        return None
    return (new / old - 1.0) * 100.0


def _load_series(conn, code: str) -> list[SeriesPoint]:
    rows = conn.execute(
        """
        SELECT o.observation_period_start, o.available_time_utc, o.value
        FROM observations o
        JOIN indicators i ON i.indicator_id = o.indicator_id
        WHERE i.indicator_code = ? AND o.value IS NOT NULL
        ORDER BY o.observation_period_start, o.available_time_utc
        """,
        (code,),
    ).fetchall()
    points = [
        SeriesPoint(_parse_day(row[0]), _parse_day(row[1]), float(row[2]))
        for row in rows
    ]
    points.sort(key=lambda p: (p.period, p.available))
    return points


def _as_of(points: list[SeriesPoint], day: date) -> float | None:
    """Latest value whose period and availability are both known by ``day``."""
    for point in reversed(points):
        if point.period <= day and point.available <= day:
            return point.value
    return None


def _value_on_or_before(points: list[SeriesPoint], day: date) -> float | None:
    for point in reversed(points):
        if point.period <= day:
            return point.value
    return None


def _week_ends(start: date, end: date) -> list[date]:
    cursor = start
    while cursor.weekday() != 6:
        cursor += timedelta(days=1)
    weeks: list[date] = []
    while cursor <= end:
        weeks.append(cursor)
        cursor += timedelta(days=WEEK)
    return weeks


def _confirm_stages(raw: list[str | None], min_weeks: int) -> list[str | None]:
    """Hold the previous label until a new raw label persists for ``min_weeks``."""
    confirmed: list[str | None] = []
    current: str | None = None
    candidate: str | None = None
    streak = 0
    for key in raw:
        if key is None:
            confirmed.append(current)
            continue
        if current is None:
            current = key
        elif key == current:
            candidate = None
            streak = 0
        else:
            if key == candidate:
                streak += 1
            else:
                candidate = key
                streak = 1
            if streak >= min_weeks:
                current = key
                candidate = None
                streak = 0
        confirmed.append(current)
    return confirmed


def _macro_at(points: dict[str, list[SeriesPoint]], day: date) -> dict[str, Any] | None:
    prior = day - timedelta(days=91)
    real = _as_of(points["US_10Y_REAL_YIELD"], day)
    real_prev = _as_of(points["US_10Y_REAL_YIELD"], prior)
    dollar = _as_of(points["USD_BROAD_INDEX"], day)
    dollar_prev = _as_of(points["USD_BROAD_INDEX"], prior)
    balance = _as_of(points["FED_BALANCE_SHEET"], day)
    balance_prev = _as_of(points["FED_BALANCE_SHEET"], prior)
    funds = _as_of(points["FED_FUNDS_RATE"], day)
    funds_prev = _as_of(points["FED_FUNDS_RATE"], prior)
    vix = _as_of(points["VIX"], day)
    hy = _as_of(points["HY_CREDIT_SPREAD"], day)
    if None in (real, real_prev, dollar, dollar_prev, balance, balance_prev, vix):
        return None

    real_chg = real - real_prev
    dollar_chg = _pct_change(dollar, dollar_prev)
    balance_chg = _pct_change(balance, balance_prev)
    funds_chg = (funds - funds_prev) if funds is not None and funds_prev is not None else None

    score = 0.0
    if real_chg <= -0.20:
        score += 1.0
    elif real_chg >= 0.20:
        score -= 1.0
    if dollar_chg is not None:
        if dollar_chg <= -1.5:
            score += 1.0
        elif dollar_chg >= 1.5:
            score -= 1.0
    if balance_chg is not None:
        if balance_chg >= 1.0:
            score += 1.0
        elif balance_chg <= -1.0:
            score -= 1.0
    if funds_chg is not None:
        if funds_chg <= -0.25:
            score += 0.5
        elif funds_chg >= 0.25:
            score -= 0.5

    liquidity = (
        "easing"
        if score >= MACRO_LIQUIDITY_THRESHOLD
        else ("tightening" if score <= -MACRO_LIQUIDITY_THRESHOLD else "neutral")
    )
    if vix >= 28 or (hy is not None and hy >= 5.5):
        stress = "high"
    elif vix >= 22 or (hy is not None and hy >= 4.5):
        stress = "elevated"
    else:
        stress = "low"

    if liquidity == "easing" and stress == "low":
        stage = "Expansion"
    elif liquidity == "easing":
        stage = "Repair"
    elif liquidity == "neutral" and stress == "low":
        stage = "Neutral"
    elif liquidity == "neutral":
        stage = "Stress"
    elif stress == "low":
        stage = "Late cycle"
    else:
        stage = "Contraction"

    drivers = [
        {
            "key": "real_yield",
            "value": round(real, 3),
            "change": round(real_chg, 3),
            "stance": "supportive" if real_chg <= -0.20 else ("restrictive" if real_chg >= 0.20 else "neutral"),
        },
        {
            "key": "dollar",
            "value": round(dollar, 3),
            "change": round(dollar_chg, 2) if dollar_chg is not None else None,
            "stance": "supportive" if dollar_chg is not None and dollar_chg <= -1.5 else ("restrictive" if dollar_chg is not None and dollar_chg >= 1.5 else "neutral"),
        },
        {
            "key": "fed_balance",
            "value": round(balance, 1),
            "change": round(balance_chg, 2) if balance_chg is not None else None,
            "stance": "supportive" if balance_chg is not None and balance_chg >= 1.0 else ("restrictive" if balance_chg is not None and balance_chg <= -1.0 else "neutral"),
        },
        {
            "key": "vix",
            "value": round(vix, 2),
            "change": None,
            "stance": "restrictive" if vix >= 28 else ("caution" if vix >= 22 else "supportive"),
        },
    ]
    if hy is not None:
        drivers.append(
            {
                "key": "hy_spread",
                "value": round(hy, 3),
                "change": None,
                "stance": "restrictive" if hy >= 5.5 else ("caution" if hy >= 4.5 else "supportive"),
            }
        )

    return {
        "stage": stage,
        "stage_key": STAGE_KEYS[stage],
        "liquidity": liquidity,
        "stress": stress,
        "liquidity_score": round(score, 1),
        "confidence": "high" if abs(score) >= 3.0 else ("medium" if abs(score) >= 2.0 else "low"),
        "drivers": drivers,
        "risk_score": MACRO_RISK[STAGE_KEYS[stage]],
    }


def _crypto_at(
    prices: list[SeriesPoint],
    stablecoins: list[SeriesPoint],
    etf: list[SeriesPoint],
    day: date,
) -> dict[str, Any] | None:
    closes = [p.value for p in prices if p.period <= day and p.available <= day]
    if len(closes) < 200:
        return None
    close = closes[-1]
    ma50 = statistics.fmean(closes[-50:])
    ma200 = statistics.fmean(closes[-200:])
    high = max(closes[-365:]) if len(closes) >= 365 else max(closes)
    drawdown = _pct_change(close, high)
    ret30 = _pct_change(close, closes[-31]) if len(closes) >= 31 else None
    ret90 = _pct_change(close, closes[-91]) if len(closes) >= 91 else None
    if ret90 is None:
        return None

    stable_now = _as_of(stablecoins, day) if day >= STABLECOIN_RELIABLE_START else None
    stable_prev = (
        _as_of(stablecoins, day - timedelta(days=91))
        if day >= STABLECOIN_RELIABLE_START
        else None
    )
    stable_chg = _pct_change(stable_now, stable_prev) if stable_now and stable_prev else None

    etf_rows = [p.value for p in etf if day - timedelta(days=91) < p.period <= day]
    etf_flow = sum(etf_rows) if etf_rows else None

    trend_up = close > ma200 and ma50 > ma200
    trend_down = close < ma200
    momentum_up = ret90 > 0
    capital_votes: list[bool] = []
    if stable_chg is not None:
        capital_votes.append(stable_chg > 0)
    if etf_flow is not None:
        capital_votes.append(etf_flow > 0)
    capital_up = bool(capital_votes) and all(capital_votes)
    capital_down = bool(capital_votes) and not any(capital_votes)

    if trend_up and momentum_up:
        phase = "Markup"
    elif trend_up:
        phase = "Distribution"
    elif trend_down and momentum_up:
        phase = "Accumulation"
    else:
        phase = "Markdown"

    signals = [trend_up if phase in ("Markup", "Distribution") else trend_down, momentum_up if phase in ("Markup", "Accumulation") else not momentum_up]
    if stable_chg is not None or etf_flow is not None:
        signals.append(capital_up if phase in ("Markup", "Accumulation") else capital_down)
    aligned = sum(1 for flag in signals if flag)
    ratio = aligned / len(signals) if signals else 0.0
    confidence = "high" if ratio >= 0.99 else ("medium" if ratio >= 0.5 else "low")

    drivers = [
        {
            "key": "price_vs_ma200",
            "value": round((close / ma200 - 1.0) * 100.0, 2),
            "stance": "supportive" if close > ma200 else "restrictive",
        },
        {
            "key": "return_90d",
            "value": round(ret90, 2),
            "stance": "supportive" if ret90 > 0 else "restrictive",
        },
        {
            "key": "drawdown_365d",
            "value": round(drawdown, 2) if drawdown is not None else None,
            "stance": "supportive" if drawdown is not None and drawdown > -20 else "restrictive",
        },
    ]
    if stable_chg is not None:
        drivers.append(
            {
                "key": "stablecoin_13w",
                "value": round(stable_chg, 2),
                "stance": "supportive" if stable_chg > 0 else "restrictive",
            }
        )
    if etf_flow is not None:
        drivers.append(
            {
                "key": "etf_13w",
                "value": round(etf_flow, 0),
                "stance": "supportive" if etf_flow > 0 else "restrictive",
            }
        )

    return {
        "phase": phase,
        "phase_key": PHASE_KEYS[phase],
        "confidence": confidence,
        "drivers": drivers,
        "risk_score": PHASE_RISK[PHASE_KEYS[phase]],
    }


def _posture(macro_score: float, crypto_score: float) -> dict[str, Any]:
    score = macro_score + crypto_score
    if score >= 1.5:
        key, label = "offensive", "Offensive"
    elif score >= 0.5:
        key, label = "constructive", "Constructive"
    elif score > -0.5:
        key, label = "neutral", "Neutral"
    elif score > -1.5:
        key, label = "cautious", "Cautious"
    else:
        key, label = "defensive", "Defensive"
    return {"key": key, "label": label, "score": round(score, 1)}


def _phase_stats(timeline: list[dict[str, Any]], prices: list[SeriesPoint]) -> list[dict[str, Any]]:
    price_by_day = {p.period: p.value for p in prices}
    ordered = sorted(price_by_day)
    samples: dict[str, list[float]] = {}
    for item in timeline:
        phase = item.get("crypto")
        if not phase:
            continue
        start = _parse_day(item["date"])
        target = start + timedelta(days=90)
        forward = next((value for day, value in price_by_day.items() if day >= target), None)
        base = price_by_day.get(start)
        if forward is None or not base:
            continue
        samples.setdefault(phase, []).append((forward / base - 1.0) * 100.0)
    rows: list[dict[str, Any]] = []
    for phase in ("accumulation", "markup", "distribution", "markdown"):
        values = samples.get(phase, [])
        if not values:
            continue
        rows.append(
            {
                "phase": phase,
                "observations": len(values),
                "median_forward_90d_pct": round(statistics.median(values), 2),
                "positive_share_pct": round(sum(1 for v in values if v > 0) / len(values) * 100.0, 1),
                "best_pct": round(max(values), 2),
                "worst_pct": round(min(values), 2),
            }
        )
    return rows


class StageService:
    def __init__(self, registry: Registry) -> None:
        self.registry = registry

    def build(self) -> dict[str, Any]:
        conn = self.registry.conn
        points = {code: _load_series(conn, code) for code in MACRO_CODES}
        prices = _load_series(conn, PRICE_CODE)
        stablecoins = _load_series(conn, STABLECOIN_CODE)
        etf = _load_series(conn, ETF_FLOW_CODE)
        if not prices:
            raise ValueError(f"{PRICE_CODE} 没有观测，无法判断周期阶段")

        end = max(p.period for p in prices)
        weeks = _week_ends(MACRO_START, end)
        raw_macro = [_macro_at(points, week) for week in weeks]
        raw_crypto = [_crypto_at(prices, stablecoins, etf, week) for week in weeks]
        confirmed_macro = _confirm_stages(
            [item["stage_key"] if item else None for item in raw_macro],
            MACRO_CONFIRM_WEEKS,
        )
        stage_labels = {value: key for key, value in STAGE_KEYS.items()}

        timeline: list[dict[str, Any]] = []
        last_macro: dict[str, Any] | None = None
        last_crypto: dict[str, Any] | None = None
        macro_since = ""
        crypto_since = ""
        for week, raw_m, raw_c, macro_key in zip(weeks, raw_macro, raw_crypto, confirmed_macro):
            if raw_m and macro_key:
                published = dict(raw_m)
                published["stage_key"] = macro_key
                published["stage"] = stage_labels[macro_key]
                published["risk_score"] = MACRO_RISK[macro_key]
                published["raw_stage_key"] = raw_m["stage_key"]
                published["raw_stage"] = raw_m["stage"]
                published["confirmed"] = macro_key == raw_m["stage_key"]
                if last_macro is None or macro_key != last_macro["stage_key"]:
                    macro_since = week.isoformat()
                last_macro = published
            if raw_c:
                if last_crypto is None or raw_c["phase_key"] != last_crypto["phase_key"]:
                    crypto_since = week.isoformat()
                last_crypto = dict(raw_c)
            timeline.append(
                {
                    "date": week.isoformat(),
                    "macro": macro_key,
                    "crypto": raw_c["phase_key"] if raw_c else None,
                }
            )

        if last_macro is None or last_crypto is None:
            raise ValueError("数据不足，无法判断当前市场阶段")

        last_macro["since"] = macro_since
        last_crypto["since"] = crypto_since
        last_macro["weeks_in_stage"] = _weeks_since(timeline, "macro", last_macro["stage_key"])
        last_crypto["weeks_in_stage"] = _weeks_since(timeline, "crypto", last_crypto["phase_key"])
        last_crypto["provisional"] = last_crypto["weeks_in_stage"] < 2

        halving = conn.execute(
            """
            SELECT MAX(event_effective_time_utc)
            FROM known_future_events
            WHERE event_type = 'btc_halving' AND event_effective_time_utc <= ?
            """,
            (f"{end.isoformat()}T23:59:59Z",),
        ).fetchone()
        last_halving = _parse_day(halving[0]) if halving and halving[0] else None
        cycle_clock = {}
        if last_halving:
            days = (end - last_halving).days
            cycle_clock = {
                "last_halving": last_halving.isoformat(),
                "days_since": days,
                "pct_of_4y": round(days / HALVING_DAYS * 100.0, 1),
            }

        return {
            "as_of": end.isoformat(),
            "macro": last_macro,
            "crypto": last_crypto,
            "risk_posture": _posture(last_macro["risk_score"], last_crypto["risk_score"]),
            "cycle_clock": cycle_clock,
            "timeline": timeline,
            "phase_stats": _phase_stats(timeline, prices),
        }


def _weeks_since(timeline: Iterable[dict[str, Any]], key: str, current: str) -> int:
    count = 0
    for item in reversed(list(timeline)):
        if item.get(key) != current:
            break
        count += 1
    return count


class _ConnRegistry:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn


def build_stages(db_path: str | Path) -> dict[str, Any]:
    """Read-only convenience wrapper used by the web exporter and CLI."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return StageService(_ConnRegistry(conn)).build()
    finally:
        conn.close()