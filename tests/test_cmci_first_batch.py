"""First real-data batch: connectors, provenance, governance."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone

import pytest

from cmci import connectors
from cmci.first_batch import FirstBatchService
from cmci.governance import GovernanceService
from cmci.importers import ColumnMapping
from cmci.ingestion import IngestionService
from cmci.registry import Registry

MAPPING = ColumnMapping(
    period_start="period_start",
    period_end="period_end",
    value="value",
    value_text="value_text",
    available_time="available_time",
    available_time_precision="available_time_precision",
    available_time_method="available_time_method",
    vintage_time="vintage_time",
)


def test_first_batch_registers_governance_and_licenses():
    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()

    governance = GovernanceService(registry)
    gov = governance.get_indicator_governance("BTC_USD_OHLCV")
    assert gov.source_grade == "A"
    assert gov.coverage_status == "full_target_coverage"
    assert registry.get_indicator("VIX").layer == "L1"
    assert registry.get_indicator("BTC_USD_OHLCV").usage_partition_policy

    tftc = governance.get_source_license(service.sources["TFTC"])
    assert tftc.attribution_required is True
    assert tftc.commercial_use_allowed is True

    fred = governance.get_source_license(service.sources["FRED"])
    assert fred.commercial_use_allowed is False
    assert fred.redistribution_allowed is False


def test_observation_provenance_is_per_row():
    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()
    ingestion = IngestionService(registry)
    registry.link_source("BTC_USD_OHLCV", service.sources["YAHOO"], actor="test")

    rows = [
        {
            "period_start": "2018-01-01",
            "period_end": "2018-01-01",
            "value": 100,
            "available_time": "2018-01-02T23:59:59Z",
            "available_time_precision": "date",
            "available_time_method": "conservative_lag",
            "vintage_time": "2018-01-02T23:59:59Z",
        },
        {
            "period_start": "2018-01-02",
            "period_end": "2018-01-02",
            "value": 101,
            "available_time": "2018-01-03T23:59:59Z",
            "available_time_precision": "date",
            "available_time_method": "conservative_lag",
            "vintage_time": "2018-01-03T23:59:59Z",
        },
    ]
    ingestion.ingest_rows(
        "BTC_USD_OHLCV", service.sources["YAHOO"], rows, MAPPING, actor="test"
    )
    stored = registry.conn.execute(
        "SELECT observation_period_start, available_time_utc, available_time_precision, "
        "available_time_method, ingested_at_utc FROM observations "
        "ORDER BY observation_period_start"
    ).fetchall()
    assert [row["available_time_utc"] for row in stored] == [
        "2018-01-02T23:59:59Z",
        "2018-01-03T23:59:59Z",
    ]
    assert all(row["available_time_precision"] == "date" for row in stored)
    assert all(row["available_time_method"] == "conservative_lag" for row in stored)
    assert all(row["ingested_at_utc"] for row in stored)


def test_blockchain_rows_collapse_to_one_value_per_day():
    payload = {
        "values": [
            {"x": 1420070400, "y": 1.0},  # 2015-01-01
            {"x": 1420074000, "y": 2.0},
            {"x": 1420156800, "y": 3.0},  # 2015-01-02
        ]
    }
    rows = connectors.blockchain_rows(payload)
    assert len(rows) == 2
    assert rows[0]["value"] == 2.0
    assert rows[0]["available_time"] == "2015-01-02T23:59:59Z"
    assert rows[1]["value"] == 3.0


def test_block_subsidy_follows_halving_heights():
    assert connectors.block_subsidy(0) == 50.0
    assert connectors.block_subsidy(209_999) == 50.0
    assert connectors.block_subsidy(210_000) == 25.0
    assert connectors.block_subsidy(839_999) == 6.25
    assert connectors.block_subsidy(840_000) == 3.125
    assert connectors.block_subsidy(1_050_000) == 1.5625


def test_coinmetrics_rows_keep_metric_provenance():
    points = [
        {"asset": "btc", "time": "2024-04-20T00:00:00.000000000Z", "IssTotNtv": "406.25"},
        {"asset": "btc", "time": "2024-04-21T00:00:00.000000000Z", "IssTotNtv": None},
    ]
    rows = connectors.coinmetrics_rows(points, metric="IssTotNtv")
    assert len(rows) == 1
    assert rows[0]["value"] == 406.25
    assert rows[0]["period_start"] == "2024-04-20T00:00:00Z"
    assert rows[0]["available_time"] == "2024-04-21T23:59:59Z"
    assert json.loads(rows[0]["value_text"])["metric"] == "IssTotNtv"


def test_issuance_verification_checks_blocks_supply_and_halving_day():
    points = [
        {"time": "2024-04-19T00:00:00Z", "BlkCnt": "145", "IssTotNtv": "906.25",
         "SplyCur": "1000.0"},
        {"time": "2024-04-20T00:00:00Z", "BlkCnt": "130", "IssTotNtv": "406.25",
         "SplyCur": "1406.25"},
        {"time": "2024-04-21T00:00:00Z", "BlkCnt": "140", "IssTotNtv": "437.5",
         "SplyCur": "1843.75"},
    ]
    result = connectors.issuance_verification(
        points,
        halvings=[
            (date(2016, 7, 9), 25.0, 12.5),
            (date(2020, 5, 11), 12.5, 6.25),
            (date(2024, 4, 20), 6.25, 3.125),
        ],
    )
    assert result["days_checked"] == 3
    assert result["issuance_mismatches"] == 0
    assert result["supply_days_checked"] == 2
    assert result["supply_mismatches"] == 0
    assert result["halving_days_checked"][0]["ok"] is True


def test_issuance_verification_flags_subsidy_mismatch():
    points = [{"time": "2024-04-21T00:00:00Z", "BlkCnt": "140", "IssTotNtv": "500"}]
    result = connectors.issuance_verification(
        points,
        halvings=[
            (date(2016, 7, 9), 25.0, 12.5),
            (date(2020, 5, 11), 12.5, 6.25),
            (date(2024, 4, 20), 6.25, 3.125),
        ],
    )
    assert result["issuance_mismatches"] == 1
    assert result["issuance_mismatch_examples"][0]["date"] == "2024-04-21"


def test_halving_event_table_marks_scheduled_future_event():
    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()

    rows = registry.conn.execute(
        "SELECT halving_number, block_height, verification_status, known_future_event "
        "FROM btc_halving_events ORDER BY halving_number"
    ).fetchall()
    assert len(rows) == 5
    assert rows[3]["block_height"] == 840000
    assert rows[3]["verification_status"] == "verified"
    assert rows[3]["known_future_event"] == 0
    assert rows[4]["block_height"] == 1050000
    assert rows[4]["verification_status"] == "protocol_scheduled"
    assert rows[4]["known_future_event"] == 1


def test_issuance_governance_is_direct_and_fees_are_separate():
    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()
    governance = GovernanceService(registry)

    issuance = governance.get_indicator_governance("BTC_ISSUANCE")
    assert issuance.proxy_flag is False
    assert "subsidy" in issuance.measurement_scope
    assert "fees" in issuance.measurement_scope
    assert governance.get_indicator_governance("BTC_TX_FEES").proxy_flag is False
    assert (
        governance.get_indicator_governance("BTC_BLOCK_COUNT").coverage_status
        == "full_target_coverage"
    )


def test_coinmetrics_replaces_legacy_issuance_primary():
    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()
    registry.link_source("BTC_ISSUANCE", service.sources["DERIVED"], actor="test")

    service._ensure_primary("BTC_ISSUANCE", "COINMETRICS")

    active = registry.list_indicator_sources("BTC_ISSUANCE", active_only=True)
    assert [link.source_name for link in active] == ["Coin Metrics Community API"]


def test_defillama_and_tftc_rows():
    llama = [
        {"date": "1511913600", "totalCirculatingUSD": {"peggedUSD": 100.0, "peggedEUR": 5.0}},
        {"date": "1512000000", "totalCirculatingUSD": {"peggedUSD": 110.0}},
    ]
    rows = connectors.defillama_total_rows(llama)
    assert [row["value"] for row in rows] == [105.0, 110.0]
    assert rows[0]["available_time_method"] == "conservative_lag"

    tftc = {
        "days": [
            {"date": "2024-01-11", "netFlowUsd": 123.0, "totalNetAssetsUsd": 456.0},
            {"date": "2024-01-12", "netFlowUsd": -50.0, "totalNetAssetsUsd": None},
        ]
    }
    flow_rows = connectors.tftc_rows(tftc, field="netFlowUsd")
    assert len(flow_rows) == 2
    assert flow_rows[0]["available_time"] == "2024-01-13T23:59:59Z"
    aum_rows = connectors.tftc_rows(tftc, field="totalNetAssetsUsd")
    assert len(aum_rows) == 1


def test_yahoo_rows_and_derived_series():
    payload = {
        "chart": {
            "result": [
                {
                    "timestamp": [1420070400, 1420156800, 1420243200],
                    "indicators": {
                        "quote": [
                            {
                                "open": [1, 2, 3],
                                "high": [2, 3, 4],
                                "low": [0.5, 1.5, 2.5],
                                "close": [1, 2, 4],
                                "volume": [10, 20, 30],
                            }
                        ]
                    },
                }
            ]
        }
    }
    closes, volumes = connectors.yahoo_ohlcv_rows(payload)
    assert len(closes) == 3 and len(volumes) == 3
    assert json.loads(closes[0]["value_text"])["open"] == 1

    returns = connectors.pct_change_rows(closes, name="returns")
    assert returns[0]["value"] == pytest.approx(1.0)
    drawdowns = connectors.drawdown_rows(closes)
    assert drawdowns[1]["value"] == pytest.approx(0.0)
    assert drawdowns[2]["value"] == pytest.approx(0.0)


def test_kraken_csv_is_aggregated_to_daily(tmp_path):
    csv_path = tmp_path / "BTCUSD_1h.csv"
    csv_path.write_text(
        "timestamp,open,high,low,close,vwap,volume,count\n"
        "1420070400,100,110,90,105,100,1.5,10\n"
        "1420074000,105,120,100,115,110,2.5,20\n"
        "1420156800,115,125,110,120,118,1.0,5\n",
        encoding="utf-8",
    )
    closes, volumes = connectors.kraken_daily_ohlcvt(csv_path, pair="BTCUSD")
    assert len(closes) == 2
    assert closes[0]["value"] == 115.0
    assert volumes[0]["value"] == 4.0
    assert json.loads(closes[0]["value_text"])["high"] == 120.0


def test_fred_rows_use_vintage_availability():
    observations = [
        {"date": "2015-01-01", "value": "1.5"},
        {"date": "2015-01-02", "value": "."},
    ]
    rows = connectors.fred_rows(observations, vintage_date="2015-03-01")
    assert len(rows) == 1
    assert rows[0]["available_time"] == "2015-03-01T23:59:59Z"
    assert rows[0]["available_time_method"] == "historical_vintage"


def test_binance_rows_skip_the_incomplete_current_day():
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    klines = [
        [now_ms - 2 * 86_400_000, "1", "1", "1", "100", "10", 0, "0", 5],
        [now_ms, "1", "1", "1", "999", "0.1", 0, "0", 1],
    ]
    rows = connectors.binance_rows(klines, field="close")
    assert len(rows) == 1
    assert rows[0]["value"] == 100.0


def test_binance_rows_map_close_volume_trades():
    klines = [
        [1511913600000, "100", "110", "90", "105", "12.5", 1511999999999, "1300", 42, "6", "630", "0"],
    ]
    close = connectors.binance_rows(klines, field="close")[0]
    volume = connectors.binance_rows(klines, field="volume")[0]
    trades = connectors.binance_rows(klines, field="trades")[0]
    assert close["value"] == 105.0
    assert volume["value"] == 12.5
    assert trades["value"] == 42.0
    assert close["period_start"] == "2017-11-29T00:00:00Z"


def test_fetch_binance_klines_returns_complete_fetch_result(monkeypatch):
    klines = [
        [1511913600000, "100", "110", "90", "105", "12.5", 1511999999999, "1300", 42, "6", "630", "0"],
    ]
    monkeypatch.setattr(
        connectors,
        "fetch_json",
        lambda url, **kwargs: connectors.FetchResult(url, b"", klines, "2026-11-28T00:00:00Z"),
    )
    result = connectors.fetch_binance_klines("BTCUSDT")
    assert result.url.startswith("https://api.binance.com/api/v3/klines?symbol=BTCUSDT")
    assert result.data == klines
    assert result.fetched_at_utc


def test_defillama_coin_rows_uses_usd_value():
    payload = [
        {"date": "1511913600", "totalCirculatingUSD": {"peggedUSD": 1000.0}},
        {"date": "1512000000", "totalCirculating": {"peggedUSD": 1100.0}},
    ]
    rows = connectors.defillama_coin_rows(payload)
    assert [row["value"] for row in rows] == [1000.0, 1100.0]


def test_api_key_is_redacted_from_errors():
    redacted = connectors._redact_url(
        "https://api.stlouisfed.org/fred/series?series_id=DGS10&api_key=secret123&file_type=json"
    )
    assert "secret123" not in redacted
    assert "api_key=***" in redacted


def test_stablecoin_id_prefers_exact_symbol_and_rejects_ambiguity():
    from cmci.first_batch import resolve_stablecoin_id

    assets = [
        {"id": "146", "symbol": "USDe"},
        {"id": "264", "symbol": "USDE"},
        {"id": "119", "symbol": "FDUSD"},
    ]
    assert resolve_stablecoin_id(assets, "USDe") == "146"
    assert resolve_stablecoin_id(assets, "FDUSD") == "119"
    assert resolve_stablecoin_id(assets, "USDE") == "264"
    assert resolve_stablecoin_id(assets, "DAI") is None


def test_fdusd_is_registered_with_its_own_indicator():
    from cmci.first_batch import SPEC_BY_CODE

    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()

    assert SPEC_BY_CODE["STABLECOIN_FDUSD_SUPPLY"].category == "stablecoin"
    assert registry.get_indicator("STABLECOIN_FDUSD_SUPPLY").layer == "L4"
    registry.close()


def test_tftc_per_etf_rows_keep_published_zeros_and_skip_missing_funds():
    payload = {
        "days": [
            {
                "date": "2024-01-11",
                "perEtfUsd": {"IBIT": 111700000, "GBTC": -95100000},
            },
            {
                "date": "2024-01-12",
                "perEtfUsd": {"IBIT": 0, "GBTC": -10000000},
            },
        ]
    }
    rows = connectors.tftc_per_etf_rows(payload, fund_symbol="IBIT")
    assert [row["value"] for row in rows] == [111700000, 0]
    assert rows[0]["period_start"] == "2024-01-11T00:00:00Z"
    assert rows[0]["available_time"] == "2024-01-13T23:59:59Z"

    with pytest.raises(connectors.ConnectorError):
        connectors.tftc_per_etf_rows(payload, fund_symbol="FBTC")


def test_per_etf_indicators_are_registered():
    from cmci.first_batch import ETF_FUNDS

    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()

    for symbol in ETF_FUNDS:
        indicator = registry.get_indicator(f"BTC_ETF_FLOW_{symbol}")
        assert indicator.layer == "L4"
        assert indicator.category == "etf_flow"
    registry.close()


def test_fred_matrix_keeps_only_changes():
    payload = {
        "observations": [
            {"date": "2015-01-01", "DGS10_20150130": "1.0", "DGS10_20150227": "1.0"},
            {"date": "2015-01-02", "DGS10_20150130": "1.1", "DGS10_20150227": "1.2"},
        ]
    }
    changed = connectors.fred_matrix_changed_rows(
        payload, series_id="DGS10", vintage_dates=["2015-01-30", "2015-02-27"]
    )
    assert len(changed["2015-01-30"]) == 2
    assert len(changed["2015-02-27"]) == 1
    assert changed["2015-02-27"][0]["value"] == "1.2"
    assert changed["2015-02-27"][0]["available_time"] == "2015-02-27T23:59:59Z"


def test_governance_records_are_append_only():
    registry = Registry(":memory:")
    service = FirstBatchService(registry)
    service.ensure_registered()
    governance = GovernanceService(registry)
    gov = governance.get_indicator_governance("BTC_USD_OHLCV")
    with pytest.raises(sqlite3.IntegrityError):
        registry.conn.execute(
            "UPDATE indicator_governance SET source_grade = 'C' WHERE governance_id = ?",
            (gov.governance_id,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        registry.conn.execute(
            "DELETE FROM indicator_governance WHERE governance_id = ?", (gov.governance_id,)
        )