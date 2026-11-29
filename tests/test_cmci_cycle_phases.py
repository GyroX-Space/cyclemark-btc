"""R1 candidate cycle phase helpers."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from cmci.cycle_phases import (
    first_close_above,
    phase_stats,
    trend_confirmation,
    windows_overlap,
)


def _series(values: list[float]) -> list[tuple[date, float]]:
    start = date(2020, 1, 1)
    return [(start + timedelta(days=index), value) for index, value in enumerate(values)]


def test_trend_confirmation_requires_sustained_break_above_average():
    points = _series([100.0] * 200 + [110.0] * 19 + [90.0])
    assert trend_confirmation(points, points[0][0], hold=20) is None
    points = _series([100.0] * 200 + [110.0] * 20)
    confirmed = trend_confirmation(points, points[0][0], hold=20)
    assert confirmed == points[219][0]


def test_first_close_above_uses_strict_breakout():
    points = _series([90.0, 100.0, 101.0])
    assert first_close_above(points, points[0][0], 100.0) == points[2][0]
    assert first_close_above(points, points[0][0], 200.0) is None


def test_phase_stats_return_and_drawdown():
    points = _series([100.0, 120.0, 60.0, 90.0])
    stats = phase_stats(points, points[0][0], points[-1][0])
    assert stats["days"] == 4
    assert stats["return_pct"] == pytest.approx(-10.0)
    assert stats["max_drawdown_pct"] == pytest.approx(-50.0)
    assert stats["annualized_vol_pct"] > 0


def test_windows_overlap_allows_adjacent_boundaries():
    labels = [
        {"phase_start": "2020-01-01", "phase_end": "2020-02-01"},
        {"phase_start": "2020-02-01", "phase_end": "2020-03-01"},
    ]
    assert windows_overlap(labels) is False
    labels[1]["phase_start"] = "2020-01-31"
    assert windows_overlap(labels) is True