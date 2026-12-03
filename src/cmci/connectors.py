"""Free-source connectors for the first real-data batch (D1-D5).

Every connector returns canonical row dictionaries that the ingestion service
can store without further interpretation. Rows carry explicit availability
metadata so historical replay never uses a value before it existed.

Availability policy:
- FRED/ALFRED: end of the vintage date (date-only precision, historical vintage).
- Kraken/Yahoo daily bars: end of the following day (conservative lag).
- Blockchain.com daily charts: end of the following day (conservative lag).
- DefiLlama daily supply: end of the following day (conservative lag).
- TFTC ETF sessions: end of the second following day (conservative lag).
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

USER_AGENT = "CMCI-research/0.1 (+https://cyclemarket.predi.org)"
FRED_API = "https://api.stlouisfed.org/fred"


class ConnectorError(RuntimeError):
    """A source could not be read or returned an unusable payload."""


@dataclass(frozen=True, slots=True)
class FetchResult:
    url: str
    content: bytes
    data: Any
    fetched_at_utc: str


def fetch_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
    retries: int = 2,
) -> FetchResult:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(url, headers=request_headers)
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                raw = response.read()
            return FetchResult(url, raw, json.loads(raw.decode("utf-8")), _now_iso())
        except Exception as exc:  # noqa: BLE001 - retried then surfaced
            last_error = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise ConnectorError(f"无法获取 {_redact_url(url)}: {last_error}") from last_error


def _redact_url(url: str) -> str:
    """Never leak API keys into logs or error reports."""
    return re.sub(r"(api_key=)[^&]*", r"\1***", url)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_day(unix_seconds: int | float) -> date:
    return datetime.fromtimestamp(float(unix_seconds), tz=timezone.utc).date()


def _bounds(day: date) -> tuple[str, str]:
    return f"{day.isoformat()}T00:00:00Z", f"{day.isoformat()}T23:59:59Z"


def _day_plus(day: date, days: int) -> str:
    return f"{(day + timedelta(days=days)).isoformat()}T23:59:59Z"


def _row(
    period_start: str,
    period_end: str,
    value: Any,
    *,
    available_time: str,
    method: str = "conservative_lag",
    value_text: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "period_start": period_start,
        "period_end": period_end,
        "value": value,
        "value_text": value_text,
        "available_time": available_time,
        "available_time_precision": "date",
        "available_time_method": method,
        "vintage_time": available_time,
    }
    return row


# ---------------------------------------------------------------------- FRED
def fetch_fred_observations(
    series_id: str,
    api_key: str,
    *,
    observation_start: str = "2014-01-01",
    realtime_start: str | None = None,
    realtime_end: str | None = None,
) -> FetchResult:
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": observation_start,
    }
    if realtime_start:
        params["realtime_start"] = realtime_start
    if realtime_end:
        params["realtime_end"] = realtime_end
    return fetch_json(f"{FRED_API}/series/observations?{urllib.parse.urlencode(params)}")


def fetch_fred_vintage_dates(
    series_id: str, api_key: str, *, start: str = "2015-01-01"
) -> list[str]:
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "realtime_start": start,
        "limit": 10000,
        "sort_order": "asc",
    }
    result = fetch_json(f"{FRED_API}/series/vintagedates?{urllib.parse.urlencode(params)}")
    return list(result.data.get("vintage_dates", []))


def fetch_fred_vintage_matrix(
    series_id: str,
    api_key: str,
    vintage_dates: list[str],
    *,
    observation_start: str = "2014-01-01",
) -> FetchResult:
    """One request per series: full matrix of all selected vintages."""
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": observation_start,
        "output_type": 2,
        "vintage_dates": ",".join(vintage_dates),
    }
    return fetch_json(
        f"{FRED_API}/series/observations?{urllib.parse.urlencode(params)}", timeout=180
    )


def fred_matrix_changed_rows(
    payload: dict[str, Any], *, series_id: str, vintage_dates: list[str]
) -> dict[str, list[dict[str, Any]]]:
    """Return only new or revised observations per vintage."""
    observations = payload.get("observations")
    if not isinstance(observations, list):
        raise ConnectorError("FRED 响应缺少 observations")
    snapshots: dict[str, dict[str, str]] = {vintage: {} for vintage in vintage_dates}
    for item in observations:
        period = item.get("date")
        if period is None:
            continue
        for vintage in vintage_dates:
            column = f"{series_id}_{vintage.replace('-', '')}"
            raw = item.get(column)
            if raw in (None, "", "."):
                continue
            snapshots[vintage][period] = str(raw)

    changed: dict[str, list[dict[str, Any]]] = {}
    previous: dict[str, str] = {}
    for vintage in vintage_dates:
        snapshot = snapshots[vintage]
        rows: list[dict[str, Any]] = []
        available = f"{vintage}T23:59:59Z"
        for period in sorted(snapshot):
            value = snapshot[period]
            if previous.get(period) == value:
                continue
            day = date.fromisoformat(period)
            start, end = _bounds(day)
            rows.append(
                _row(start, end, value, available_time=available, method="historical_vintage")
            )
        previous = snapshot
        if rows:
            changed[vintage] = rows
    return changed


def fred_rows(observations: list[dict[str, Any]], *, vintage_date: str) -> list[dict[str, Any]]:
    """Rows for one vintage. The vintage date is the conservative availability date."""
    available = f"{vintage_date}T23:59:59Z"
    rows: list[dict[str, Any]] = []
    for record in observations:
        raw = record.get("value")
        if raw in (None, "", "."):
            continue
        day = date.fromisoformat(record["date"])
        start, end = _bounds(day)
        rows.append(
            _row(
                start,
                end,
                raw,
                available_time=available,
                method="historical_vintage",
            )
        )
    return rows


# -------------------------------------------------------------- Blockchain
BLOCKCHAIN_CHARTS = {
    "BTC_CIRCULATING_SUPPLY": "total-bitcoins",
    "BTC_HASHRATE": "hash-rate",
    "BTC_DIFFICULTY": "difficulty",
    "BTC_MINER_REVENUE": "miners-revenue",
    "BTC_NETWORK_ACTIVITY": "n-transactions",
    "BTC_UNIQUE_ADDRESSES": "n-unique-addresses",
}


def fetch_blockchain_chart(chart: str, *, coverage_start: str = "2015-01-01") -> FetchResult:
    params = {"format": "json", "timespan": "all", "sampled": "false"}
    # sampled=false returns the native series; most charts are already daily,
    # while total-bitcoins is per block and is collapsed to the last value/day.
    return fetch_json(
        f"https://api.blockchain.info/charts/{chart}?{urllib.parse.urlencode(params)}",
        timeout=180,
    )


def blockchain_rows(payload: dict[str, Any], *, coverage_start: str = "2015-01-01") -> list[dict[str, Any]]:
    values = payload.get("values")
    if not isinstance(values, list):
        raise ConnectorError("Blockchain.com 响应缺少 values")
    cutoff = date.fromisoformat(coverage_start)
    by_day: dict[date, float] = {}
    for point in values:
        day = _utc_day(point["x"])
        if day < cutoff:
            continue
        by_day[day] = point["y"]  # later points win; total-bitcoins is per block
    rows: list[dict[str, Any]] = []
    for day in sorted(by_day):
        start, end = _bounds(day)
        rows.append(_row(start, end, by_day[day], available_time=_day_plus(day, 1)))
    if not rows:
        raise ConnectorError("Blockchain.com 响应没有可用观测")
    return rows


# -------------------------------------------------------------- Coin Metrics
COINMETRICS_API = "https://community-api.coinmetrics.io/v4"
COINMETRICS_METRICS = {
    "BTC_ISSUANCE": "IssTotNtv",
    "BTC_BLOCK_COUNT": "BlkCnt",
    "BTC_TX_FEES": "FeeTotNtv",
}
COINMETRICS_CHECK_METRIC = "SplyCur"

BLOCKS_PER_EPOCH = 210_000
INITIAL_SUBSIDY_BTC = 50.0


def block_subsidy(block_height: int) -> float:
    """Protocol block subsidy for a height; fees are never included."""
    if block_height < 0:
        raise ValueError("block height must be non-negative")
    return INITIAL_SUBSIDY_BTC / (2 ** (block_height // BLOCKS_PER_EPOCH))


def fetch_coinmetrics_metrics(
    metrics: list[str], *, asset: str = "btc", start: str = "2015-01-01"
) -> FetchResult:
    """Fetch daily community metrics, following pagination tokens when present."""
    params = {
        "assets": asset,
        "metrics": ",".join(metrics),
        "frequency": "1d",
        "start_time": start,
        "page_size": 10000,
    }
    first_url = f"{COINMETRICS_API}/timeseries/asset-metrics?{urllib.parse.urlencode(params)}"
    url = first_url
    points: list[dict[str, Any]] = []
    while url:
        fetched = fetch_json(url, timeout=120)
        payload = fetched.data
        data = payload.get("data")
        if not isinstance(data, list):
            raise ConnectorError("Coin Metrics 响应缺少 data")
        points.extend(data)
        url = payload.get("next_page_url") if payload.get("next_page_token") else None
    if not points:
        raise ConnectorError("Coin Metrics 响应没有可用观测")
    return FetchResult(first_url, b"", points, _now_iso())


def coinmetrics_rows(points: list[dict[str, Any]], *, metric: str) -> list[dict[str, Any]]:
    """Normalized daily rows for one Coin Metrics metric, keeping provenance text."""
    rows: list[dict[str, Any]] = []
    for point in points:
        raw = point.get(metric)
        if raw in (None, ""):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ConnectorError(f"Coin Metrics {metric} 值非法: {raw!r}") from exc
        day = date.fromisoformat(str(point["time"])[:10])
        start, end = _bounds(day)
        provenance = {"asset": point.get("asset"), "metric": metric, "time": point.get("time")}
        rows.append(
            _row(
                start,
                end,
                value,
                available_time=_day_plus(day, 1),
                value_text=json.dumps(provenance),
            )
        )
    if not rows:
        raise ConnectorError(f"Coin Metrics 响应没有 {metric}")
    return rows


def issuance_verification(
    points: list[dict[str, Any]],
    *,
    halvings: list[tuple[date, float, float]],
    tolerance: float = 1e-6,
    supply_tolerance_btc: float = 15.0,
) -> dict[str, Any]:
    """Cross-check daily issuance against block counts and the halving schedule.

    ``halvings`` holds ``(event_date_utc, subsidy_before, subsidy_after)`` rows.
    On a halving day daily aggregates cannot pin the exact split, so the check
    only requires issuance to fall between the before/after subsidy bounds.
    Supply changes are compared with issuance day over day as an independent
    check that fees are excluded.
    """
    ordered = sorted(halvings)
    halving_days = {day: (before, after) for day, before, after in ordered}

    def subsidy_on(day: date) -> float:
        subsidy = INITIAL_SUBSIDY_BTC
        for event_day, _before, after in ordered:
            if day < event_day:
                break
            subsidy = after
        return subsidy

    points_by_day: dict[date, dict[str, Any]] = {}
    for point in points:
        try:
            day = date.fromisoformat(str(point["time"])[:10])
        except (KeyError, ValueError) as exc:
            raise ConnectorError(f"Coin Metrics 时间非法: {point!r}") from exc
        points_by_day[day] = point

    mismatches: list[dict[str, Any]] = []
    halving_checks: list[dict[str, Any]] = []
    checked = 0
    for day in sorted(points_by_day):
        point = points_by_day[day]
        blocks_raw = point.get("BlkCnt")
        issuance_raw = point.get("IssTotNtv")
        if blocks_raw in (None, "") or issuance_raw in (None, ""):
            continue
        checked += 1
        blocks = float(blocks_raw)
        issuance = float(issuance_raw)
        if day in halving_days:
            before, after = halving_days[day]
            low, high = blocks * after, blocks * before
            ok = low - tolerance <= issuance <= high + tolerance
            halving_checks.append(
                {
                    "date": day.isoformat(),
                    "blocks": blocks,
                    "issuance_btc": issuance,
                    "expected_range_btc": [low, high],
                    "ok": ok,
                }
            )
        else:
            expected = blocks * subsidy_on(day)
            ok = abs(expected - issuance) <= max(tolerance, expected * 1e-9)
        if not ok:
            mismatches.append(
                {
                    "date": day.isoformat(),
                    "blocks": blocks,
                    "issuance_btc": issuance,
                }
            )

    supply_days = 0
    supply_mismatches: list[dict[str, Any]] = []
    supply_max_deviation = 0.0
    supply_max_deviation_date: str | None = None
    previous_day: date | None = None
    previous_supply: float | None = None
    for day in sorted(points_by_day):
        raw = points_by_day[day].get(COINMETRICS_CHECK_METRIC)
        if raw in (None, ""):
            continue
        supply = float(raw)
        if (
            previous_day is not None
            and previous_supply is not None
            and (day - previous_day).days == 1
        ):
            issuance_raw = points_by_day[day].get("IssTotNtv")
            if issuance_raw not in (None, ""):
                supply_days += 1
                delta = supply - previous_supply
                issuance = float(issuance_raw)
                deviation = abs(delta - issuance)
                if deviation > supply_max_deviation:
                    supply_max_deviation = deviation
                    supply_max_deviation_date = day.isoformat()
                # A fees leak would be much larger; the observed residual is
                # block-boundary and supply-rounding noise (order of 1-15 BTC).
                if deviation > supply_tolerance_btc:
                    supply_mismatches.append(
                        {
                            "date": day.isoformat(),
                            "supply_delta_btc": delta,
                            "issuance_btc": issuance,
                        }
                    )
        previous_day, previous_supply = day, supply

    return {
        "days_checked": checked,
        "issuance_mismatches": len(mismatches),
        "issuance_mismatch_examples": mismatches[:10],
        "halving_days_checked": halving_checks,
        "supply_days_checked": supply_days,
        "supply_mismatches": len(supply_mismatches),
        "supply_mismatch_examples": supply_mismatches[:10],
        "supply_max_deviation_btc": supply_max_deviation,
        "supply_max_deviation_date": supply_max_deviation_date,
    }


# ------------------------------------------------------------------- Binance
BINANCE_API = "https://api.binance.com/api/v3"


def fetch_binance_klines(symbol: str, *, interval: str = "1d") -> FetchResult:
    """Paginate Binance public klines; no API key is required."""
    rows: list[list[Any]] = []
    start = 0
    for _ in range(50):
        url = (
            f"{BINANCE_API}/klines?symbol={symbol}&interval={interval}"
            f"&startTime={start}&limit=1000"
        )
        fetched = fetch_json(url, timeout=60)
        payload = fetched.data
        if not isinstance(payload, list):
            raise ConnectorError("Binance klines 响应格式异常")
        if not payload:
            break
        rows.extend(payload)
        if len(payload) < 1000:
            break
        start = int(payload[-1][0]) + 1
        time.sleep(0.3)
    if not rows:
        raise ConnectorError(f"Binance {symbol} 没有可用的日线数据")
    return FetchResult(
        url=f"{BINANCE_API}/klines?symbol={symbol}&interval={interval}",
        content=b"",
        data=rows,
        fetched_at_utc=_now_iso(),
    )


def binance_rows(klines: list[list[Any]], *, field: str) -> list[dict[str, Any]]:
    """Convert Binance klines to normalized rows for close, volume or trades."""
    index = {"close": 4, "volume": 5, "trades": 8}[field]
    rows: list[dict[str, Any]] = []
    today = datetime.now(timezone.utc).date()
    for item in klines:
        open_time = int(item[0])
        day = datetime.fromtimestamp(open_time / 1000, tz=timezone.utc).date()
        if day >= today:
            # The current UTC day is still forming; never store a partial bar as
            # a completed daily observation.
            continue
        start, end = _bounds(day)
        rows.append(
            _row(
                start,
                end,
                float(item[index]),
                available_time=_day_plus(day, 1),
            )
        )
    return rows


def fetch_defillama_coin_history(coin_id: str) -> FetchResult:
    return fetch_json(
        f"https://stablecoins.llama.fi/stablecoincharts/all?stablecoin={coin_id}",
        timeout=120,
    )


def fetch_defillama_stablecoin_list() -> FetchResult:
    return fetch_json(
        "https://stablecoins.llama.fi/stablecoins?includePrices=true", timeout=120
    )


def defillama_coin_rows(payload: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for point in payload:
        circulating = point.get("totalCirculatingUSD") or {}
        value = circulating.get("peggedUSD")
        if value is None:
            circulating = point.get("totalCirculating") or {}
            value = circulating.get("peggedUSD")
        if value is None or float(value) <= 0:
            continue
        day = _utc_day(point["date"])
        start, end = _bounds(day)
        rows.append(_row(start, end, float(value), available_time=_day_plus(day, 1)))
    if not rows:
        raise ConnectorError("DefiLlama 逐币种响应没有供应数据")
    return rows


# --------------------------------------------------------------- DefiLlama
def fetch_defillama_stablecoins() -> FetchResult:
    return fetch_json("https://stablecoins.llama.fi/stablecoincharts/all", timeout=120)


def defillama_total_rows(payload: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for point in payload:
        circulating = point.get("totalCirculatingUSD") or {}
        total = sum(float(value) for value in circulating.values() if value)
        if total <= 0:
            continue
        day = _utc_day(point["date"])
        start, end = _bounds(day)
        rows.append(_row(start, end, total, available_time=_day_plus(day, 1)))
    if not rows:
        raise ConnectorError("DefiLlama 响应没有稳定币供应数据")
    return rows


# ------------------------------------------------------------------- TFTC
def fetch_tftc_flows() -> FetchResult:
    return fetch_json("https://www.tftc.io/bitcoin-etf-flows/data.json", timeout=90)


def tftc_rows(payload: dict[str, Any], *, field: str) -> list[dict[str, Any]]:
    days = payload.get("days")
    if not isinstance(days, list):
        raise ConnectorError("TFTC 响应缺少 days")
    rows: list[dict[str, Any]] = []
    for item in days:
        raw = item.get(field)
        if raw is None:
            continue
        try:
            day = date.fromisoformat(item["date"])
        except (KeyError, ValueError) as exc:
            raise ConnectorError(f"TFTC 日期非法: {item!r}") from exc
        start, end = _bounds(day)
        rows.append(_row(start, end, raw, available_time=_day_plus(day, 2)))
    if not rows:
        raise ConnectorError(f"TFTC 响应没有 {field}")
    return rows


def tftc_per_etf_rows(
    payload: dict[str, Any], *, fund_symbol: str
) -> list[dict[str, Any]]:
    """Per-fund daily net flow. Published zeros are kept as zeros, not gaps."""
    days = payload.get("days")
    if not isinstance(days, list):
        raise ConnectorError("TFTC 响应缺少 days")
    rows: list[dict[str, Any]] = []
    for item in days:
        per_etf = item.get("perEtfUsd")
        if not isinstance(per_etf, dict) or fund_symbol not in per_etf:
            continue
        raw = per_etf.get(fund_symbol)
        if raw is None:
            continue
        try:
            day = date.fromisoformat(item["date"])
        except (KeyError, ValueError) as exc:
            raise ConnectorError(f"TFTC 日期非法: {item!r}") from exc
        start, end = _bounds(day)
        rows.append(_row(start, end, raw, available_time=_day_plus(day, 2)))
    if not rows:
        raise ConnectorError(f"TFTC 响应没有 {fund_symbol} 的单只 ETF 数据")
    return rows


# ----------------------------------------------------------------- Yahoo
YAHOO_SYMBOLS = {"BTC_USD_OHLCV": "BTC-USD", "ETH_USD_OHLCV": "ETH-USD"}


def fetch_yahoo_daily(symbol: str, *, start: str = "2014-01-01") -> FetchResult:
    period1 = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
    period2 = int(datetime.now(timezone.utc).timestamp())
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        f"?period1={period1}&period2={period2}&interval=1d&events=div%2Csplits"
    )
    return fetch_json(url, timeout=90)


def yahoo_ohlcv_rows(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (close rows with OHLC text, volume rows)."""
    results = (payload.get("chart") or {}).get("result") or []
    if not results:
        raise ConnectorError("Yahoo 响应缺少 chart.result")
    result = results[0]
    timestamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    close_rows: list[dict[str, Any]] = []
    volume_rows: list[dict[str, Any]] = []
    today = datetime.now(timezone.utc).date()
    for index, stamp in enumerate(timestamps):
        close = closes[index] if index < len(closes) else None
        if close is None:
            continue
        day = _utc_day(stamp)
        if day >= today:
            # Yahoo also returns the in-progress session; exclude it.
            continue
        start, end = _bounds(day)
        available = _day_plus(day, 1)
        ohlc = {
            "open": opens[index] if index < len(opens) else None,
            "high": highs[index] if index < len(highs) else None,
            "low": lows[index] if index < len(lows) else None,
            "close": close,
            "volume": volumes[index] if index < len(volumes) else None,
            "source": "yahoo_chart",
        }
        close_rows.append(
            _row(start, end, close, available_time=available, value_text=json.dumps(ohlc))
        )
        volume = volumes[index] if index < len(volumes) else None
        if volume is not None:
            volume_rows.append(_row(start, end, volume, available_time=available))
    if not close_rows:
        raise ConnectorError("Yahoo 响应没有可用收盘价")
    return close_rows, volume_rows


# ----------------------------------------------------------------- Kraken
def kraken_daily_ohlcvt(
    path: str | Path, *, pair: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse a Kraken OHLCVT CSV export into daily close and volume rows.

    Kraken exports one row per interval; this aggregates to UTC days using the
    first open, highest high, lowest low, last close and summed volume.
    """
    text = Path(path).read_text(encoding="utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    buckets: dict[date, dict[str, Any]] = {}
    for raw in reader:
        if not raw or not raw[0].strip():
            continue
        try:
            stamp = int(float(raw[0]))
            if stamp > 10_000_000_000:  # milliseconds or microseconds
                stamp = stamp // 1000
                if stamp > 10_000_000_000:
                    stamp //= 1000
            open_, high, low, close = (float(raw[i]) for i in range(1, 5))
            volume = float(raw[6])
            trades = int(float(raw[7])) if len(raw) > 7 else 0
        except (ValueError, IndexError):
            continue  # header or malformed row
        day = _utc_day(stamp)
        bucket = buckets.get(day)
        if bucket is None:
            buckets[day] = {
                "open": open_, "high": high, "low": low, "close": close,
                "volume": volume, "trades": trades,
            }
        else:
            bucket["high"] = max(bucket["high"], high)
            bucket["low"] = min(bucket["low"], low)
            bucket["close"] = close
            bucket["volume"] += volume
            bucket["trades"] += trades

    close_rows: list[dict[str, Any]] = []
    volume_rows: list[dict[str, Any]] = []
    for day in sorted(buckets):
        bucket = buckets[day]
        start, end = _bounds(day)
        available = _day_plus(day, 1)
        payload = {"pair": pair, "interval": "daily", **bucket, "source": "kraken_ohlcvt"}
        close_rows.append(
            _row(start, end, bucket["close"], available_time=available,
                 value_text=json.dumps(payload))
        )
        volume_rows.append(_row(start, end, bucket["volume"], available_time=available))
    if not close_rows:
        raise ConnectorError(f"Kraken 文件没有可用数据: {path}")
    return close_rows, volume_rows


# ------------------------------------------------------------- derived rows
def pct_change_rows(rows: list[dict[str, Any]], *, name: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    previous: float | None = None
    for row in rows:
        value = float(row["value"])
        if previous not in (None, 0):
            out.append(
                _row(
                    row["period_start"], row["period_end"], value / previous - 1.0,
                    available_time=row["available_time"],
                    method=row.get("available_time_method", "conservative_lag"),
                )
            )
        previous = value
    if not out:
        raise ConnectorError(f"{name} 无法计算变化率")
    return out


def diff_rows(rows: list[dict[str, Any]], *, name: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    previous: float | None = None
    for row in rows:
        value = float(row["value"])
        if previous is not None:
            out.append(
                _row(
                    row["period_start"], row["period_end"], value - previous,
                    available_time=row["available_time"],
                    method=row.get("available_time_method", "conservative_lag"),
                )
            )
        previous = value
    if not out:
        raise ConnectorError(f"{name} 无法计算差分")
    return out


def drawdown_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    peak: float | None = None
    for row in rows:
        value = float(row["value"])
        peak = value if peak is None else max(peak, value)
        out.append(
            _row(
                row["period_start"], row["period_end"], value / peak - 1.0,
                available_time=row["available_time"],
                method=row.get("available_time_method", "conservative_lag"),
            )
        )
    return out


def realized_vol_rows(rows: list[dict[str, Any]], *, window: int = 30) -> list[dict[str, Any]]:
    closes = [float(row["value"]) for row in rows]
    returns = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    out: list[dict[str, Any]] = []
    for index in range(window, len(returns) + 1):
        sample = returns[index - window:index]
        mean = sum(sample) / window
        variance = sum((value - mean) ** 2 for value in sample) / (window - 1)
        source_row = rows[index]
        out.append(
            _row(
                source_row["period_start"], source_row["period_end"], math.sqrt(variance) * math.sqrt(365),
                available_time=source_row["available_time"],
                method=source_row.get("available_time_method", "conservative_lag"),
            )
        )
    if not out:
        raise ConnectorError("行情长度不足以计算 30 日实现波动率")
    return out


def fetch_with_retry(
    fetch: Callable[[], FetchResult], *, attempts: int = 3, pause: float = 3.0
) -> FetchResult:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return fetch()
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt < attempts - 1:
                time.sleep(pause * (attempt + 1))
    raise ConnectorError(str(last))