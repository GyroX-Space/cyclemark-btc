"""R0 candidate cycle boundary detection."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from cmci.cycle_framework import detect_episodes


def _series(values: list[float]) -> list[tuple[date, float]]:
    start = date(2020, 1, 1)
    return [(start + timedelta(days=index), value) for index, value in enumerate(values)]


def test_completed_episode_requires_new_high_and_measures_drawdown():
    episodes, current = detect_episodes(
        _series([100.0, 120.0, 60.0, 80.0, 130.0, 125.0]), threshold=0.30
    )
    assert len(episodes) == 1
    episode = episodes[0]
    assert episode.peak_close == 120.0
    assert episode.trough_close == 60.0
    assert episode.drawdown == pytest.approx(-0.5)
    assert current is not None
    assert current["peak_close"] == 130.0
    assert current["trough_close"] == 125.0
    assert current["threshold_met"] is False


def test_shallow_decline_is_not_a_completed_episode():
    episodes, current = detect_episodes(
        _series([100.0, 90.0, 105.0, 95.0]), threshold=0.30
    )
    assert episodes == []
    assert current is not None
    assert current["threshold_met"] is False
    assert current["provisional"] is True


def test_threshold_is_validated_and_empty_input_is_safe():
    assert detect_episodes([]) == ([], None)
    with pytest.raises(ValueError):
        detect_episodes(_series([100.0]), threshold=0.0)