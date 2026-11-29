"""Candidate BTC cycle boundaries from long-horizon drawdowns.

This is R0 research groundwork, not a validated cycle model. It implements one
transparent, price-only candidate rule: a peak-to-trough decline of at least
``threshold`` (default 70%) marks a major cycle episode. The rule is
deliberately simple so the resulting labels can be reviewed, challenged and
replaced without hidden assumptions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable

DEFAULT_THRESHOLD = 0.70


@dataclass(frozen=True, slots=True)
class DrawdownEpisode:
    peak_day: date
    peak_close: float
    trough_day: date
    trough_close: float

    @property
    def drawdown(self) -> float:
        return self.trough_close / self.peak_close - 1.0

    @property
    def decline_days(self) -> int:
        return (self.trough_day - self.peak_day).days

    def to_dict(self) -> dict[str, Any]:
        return {
            "peak_day": self.peak_day.isoformat(),
            "peak_close": round(self.peak_close, 4),
            "trough_day": self.trough_day.isoformat(),
            "trough_close": round(self.trough_close, 4),
            "drawdown_pct": round(self.drawdown * 100.0, 4),
            "decline_days": self.decline_days,
        }


def detect_episodes(
    points: Iterable[tuple[date, float]], *, threshold: float = DEFAULT_THRESHOLD
) -> tuple[list[DrawdownEpisode], dict[str, Any] | None]:
    """Return completed drawdown episodes and the current unfinished status.

    A completed episode is confirmed only after price makes a new high above
    the prior peak. The current leg is reported separately, with an explicit
    ``threshold_met`` flag, so an unconfirmed decline is never presented as a
    completed cycle.
    """
    ordered = sorted(points)
    if not ordered:
        return [], None
    if not 0 < threshold < 1:
        raise ValueError("threshold must be between 0 and 1")

    peak_day, peak_close = ordered[0]
    trough_day, trough_close = ordered[0]
    episodes: list[DrawdownEpisode] = []

    for day, close in ordered[1:]:
        if close > peak_close:
            if trough_close <= peak_close * (1.0 - threshold):
                episodes.append(
                    DrawdownEpisode(peak_day, peak_close, trough_day, trough_close)
                )
            peak_day, peak_close = day, close
            trough_day, trough_close = day, close
            continue
        if close < trough_close:
            trough_day, trough_close = day, close

    current = {
        "peak_day": peak_day.isoformat(),
        "peak_close": peak_close,
        "trough_day": trough_day.isoformat(),
        "trough_close": trough_close,
        "drawdown_pct": round((trough_close / peak_close - 1.0) * 100.0, 4),
        "threshold_met": trough_close <= peak_close * (1.0 - threshold),
        "threshold_pct": round(threshold * 100.0, 2),
        "provisional": True,
    }
    return episodes, current