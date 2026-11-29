"""D2 market comparison calculations."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from cmci.market_comparison import _percentile, compare_series, render_markdown


def test_percentile_interpolates_and_handles_empty():
    assert _percentile([], 0.5) is None
    assert _percentile([4.0], 0.95) == 4.0
    assert _percentile([0.0, 10.0], 0.5) == pytest.approx(5.0)
    assert _percentile([0.0, 10.0, 20.0, 30.0], 0.5) == pytest.approx(15.0)


def test_compare_series_reports_overlap_missing_and_differences():
    start = date(2020, 1, 1)
    yahoo = {
        start: 100.0,
        start + timedelta(days=1): 110.0,
        start + timedelta(days=2): 121.0,
    }
    binance = {
        start: 101.0,
        start + timedelta(days=2): 121.0,
        start + timedelta(days=3): 130.0,
    }
    result = compare_series(yahoo, binance)

    assert result["overlap"]["start"] == "2020-01-01"
    assert result["overlap"]["end"] == "2020-01-03"
    assert result["overlap"]["calendar_days"] == 3
    assert result["overlap"]["common_days"] == 2
    assert result["missing"]["yahoo_days"] == 0
    assert result["missing"]["binance_days"] == 1
    assert result["differences"]["samples"] == 2
    assert result["differences"]["max_abs_pct"] == pytest.approx(1.0)
    assert result["differences"]["max_abs_day"] == "2020-01-01"
    assert result["anomalies"] == []


def test_compare_series_records_anomalies_and_handles_no_overlap():
    yahoo = {date(2020, 1, 1): 100.0}
    binance = {date(2020, 1, 1): 105.0}
    result = compare_series(yahoo, binance)
    assert result["anomalies"][0]["day"] == "2020-01-01"
    assert result["anomalies"][0]["binance_div_yahoo_minus_1_pct"] == pytest.approx(5.0)

    empty = compare_series({}, yahoo)
    assert empty["overlap"] is None

    report = {
        "generated_at_utc": "2026-11-29T00:00:00Z",
        "method": "test",
        "pairs": {
            "BTC": {
                "codes": {"yahoo": "A", "binance": "B"},
                "sources": {
                    "yahoo": {"first_day": "2020-01-01", "last_day": "2020-01-01", "observations": 1},
                    "binance": {"first_day": "2020-01-01", "last_day": "2020-01-01", "observations": 1},
                },
                "overlap": None,
                "missing": {},
                "differences": {"samples": 0},
                "lag_one_differences": {"samples": 0},
                "anomalies": [],
                "decision": {
                    "primary": "B",
                    "primary_scope": "scope",
                    "backup": "A",
                    "backup_scope": "scope",
                    "usage": "usage",
                },
            }
        },
        "volumes": {
            "BTC": {"yahoo": {"observations": 1}, "binance": {"observations": 1}},
            "ETH": {"yahoo": {"observations": 0}, "binance": {"observations": 1}},
            "caveat": "caveat",
        },
        "kraken": {"status": "unavailable", "reason": "reason", "next_step": "step"},
    }
    markdown = render_markdown(report)
    assert "D2 行情数据源比较" in markdown
    assert "两序列没有重叠区间" in markdown
    assert "Kraken" in markdown