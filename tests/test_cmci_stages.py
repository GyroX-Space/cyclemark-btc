"""Market stage rules: macro regime, crypto phase, posture."""

from __future__ import annotations

from datetime import date, timedelta

from cmci import stages


def _points(values: list[float], *, start: date = date(2024, 1, 1)) -> list[stages.SeriesPoint]:
    return [
        stages.SeriesPoint(start + timedelta(days=index), start + timedelta(days=index), value)
        for index, value in enumerate(values)
    ]


def test_macro_expansion_when_liquidity_eases_and_stress_is_low():
    start = date(2024, 1, 1)
    days = 120
    real = [3.0 - 0.02 * index for index in range(days)]
    dollar = [120.0 - 0.03 * index for index in range(days)]
    balance = [7000.0 + 5.0 * index for index in range(days)]
    funds = [5.0] * days
    vix = [15.0] * days
    hy = [3.0] * days
    points = {
        "US_10Y_REAL_YIELD": _points(real, start=start),
        "USD_BROAD_INDEX": _points(dollar, start=start),
        "FED_BALANCE_SHEET": _points(balance, start=start),
        "FED_FUNDS_RATE": _points(funds, start=start),
        "VIX": _points(vix, start=start),
        "HY_CREDIT_SPREAD": _points(hy, start=start),
    }
    result = stages._macro_at(points, start + timedelta(days=days - 1))
    assert result is not None
    assert result["liquidity"] == "easing"
    assert result["stress"] == "low"
    assert result["stage"] == "Expansion"


def test_macro_contraction_when_liquidity_tightens_and_stress_is_high():
    start = date(2024, 1, 1)
    days = 120
    real = [1.0 + 0.03 * index for index in range(days)]
    dollar = [110.0 + 0.05 * index for index in range(days)]
    balance = [8000.0 - 8.0 * index for index in range(days)]
    funds = [4.0 + 0.01 * index for index in range(days)]
    vix = [32.0] * days
    points = {
        "US_10Y_REAL_YIELD": _points(real, start=start),
        "USD_BROAD_INDEX": _points(dollar, start=start),
        "FED_BALANCE_SHEET": _points(balance, start=start),
        "FED_FUNDS_RATE": _points(funds, start=start),
        "VIX": _points(vix, start=start),
        "HY_CREDIT_SPREAD": [],
    }
    result = stages._macro_at(points, start + timedelta(days=days - 1))
    assert result is not None
    assert result["liquidity"] == "tightening"
    assert result["stress"] == "high"
    assert result["stage"] == "Contraction"


def test_crypto_markup_with_rising_trend_and_capital():
    prices = _points([100.0 + index for index in range(320)])
    stable = _points([1000.0 + 5.0 * index for index in range(320)])
    etf = _points([10.0] * 320)
    result = stages._crypto_at(prices, stable, etf, date(2024, 1, 1) + timedelta(days=319))
    assert result is not None
    assert result["phase"] == "Markup"
    assert result["confidence"] == "high"


def test_crypto_markdown_with_falling_trend_and_capital():
    prices = _points([400.0 - index for index in range(320)])
    stable = _points([2000.0 - 5.0 * index for index in range(320)])
    result = stages._crypto_at(prices, stable, [], date(2024, 1, 1) + timedelta(days=319))
    assert result is not None
    assert result["phase"] == "Markdown"


def test_posture_maps_combined_scores():
    assert stages._posture(1.0, 1.0)["key"] == "offensive"
    assert stages._posture(0.5, -0.5)["key"] == "neutral"
    assert stages._posture(-1.0, -1.0)["key"] == "defensive"