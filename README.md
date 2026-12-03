# CMCI — Crypto Market Cycle Intelligence

CMCI is the main research program of this repository. It studies how global macro-financial conditions, Crypto's endogenous supply and demand, capital allocation and transmission, and observable market behaviour interact across market cycles.

Its goal is to place the reader inside an explicit, reproducible market state — which macro backdrop applies, and which crypto phase is running — and to publish only conclusions the data can support.

CMCI is a research and environment-awareness system, **not** a trading strategy. It never emits buy, sell, open, or close instructions, and no single CMCI state label may be used as the sole basis for a trading decision.

## What the system does

| Capability | Content |
|---|---|
| Two-level market stages | L1 macro regime (rates, liquidity, stress) and L2 crypto phase (Accumulation / Markup / Distribution / Markdown), computed point-in-time with no look-ahead. |
| Current-state snapshot | As-of date, interval return and max drawdown, stablecoin supply, ETF net flow, and the next halving countdown. |
| Cycle framework (R0/R1) | A written definition of a BTC major cycle, a six-phase descriptive framework, candidate historical boundaries, and candidate phase labels — clearly separated from the real-time model labels. |
| Evidence charts | Log BTC price with halving boundaries, stablecoin supply overlay, ETF flow overlay, cycle history table and graded evidence. |
| Data governance | Indicator dictionary, source registry, licence table, `available_time` replay, sealed research datasets, quality and look-ahead audits. |

Phase 1 (data foundation) delivers three tasks: the L1–L5 indicator base and governance; global-finance / Crypto relationship research; and the BTC cycle historical base table. L6 (cycle-state model), transition detection and live inference are explicitly **out of scope** in Phase 1.

## Key information channels

All external data is registered with `source_grade`, `measurement_scope`, `proxy_flag`, `license_status` and `coverage_status`. Availability is conservative and never back-filled.

| Source | Layer | Content | Coverage | Notes |
|---|---|---|---|---|
| FRED / ALFRED | L1 | 10 macro series (balance sheet, policy rate, yields, real yield, USD index, VIX, HY spread, 10Y-2Y, CPI, unemployment) | 2014-01-01 → | Historical vintages preserved; the vintage date is the availability date. |
| Binance public REST | L5 | BTCUSDT / ETHUSDT daily close, volume, trades | 2017-08-17 → | Primary market series; no API key required. |
| Yahoo Finance | L5 | BTC-USD reference series | 2014-09-17 → | Extension before 2017-08 and cross-check only, not a substitute for Binance. |
| Kraken | L5 | OHLCVT | — | Importer registered; recorded as `unavailable` (key-free full history needs a manual CSV export). Not estimated. |
| Blockchain.com Charts | L2 | Circulating supply, hash rate, difficulty, miner revenue, transaction count, unique addresses | 2015-01-01 → | No official publish time; conservative T+1 availability. |
| Coin Metrics Community API | L2 | Protocol issuance (`IssTotNtv`), block count (`BlkCnt`), fees (`FeeTotNtv`); `SplyCur` for checks | 2015-01-01 → | Issuance is block subsidy only; fees are stored separately and never added. |
| DefiLlama | L4 | Total USD-pegged stablecoin supply and USDT / USDC / DAI / USDe / FDUSD | 2017-11-29 → | History before 2020 is under-covered and withheld from stage statistics and charts. |
| TFTC (The Commoner) | L4 | US spot BTC ETF net flow, AUM, 13 per-fund flows | 2024-01-11 → | CC BY 4.0, attribution required. |

Halving dates are protocol events from the Bitcoin block schedule; the next halving (height 1,050,000) is labelled as an estimate because only the height is fixed.

## Repository layout

| Path | Role |
|---|---|
| `src/cmci/` | CMCI main line — research data infrastructure (active development) |
| `src/cyclemark/` | CycleMark BTC — existing sub-product, code and behaviour unchanged |
| `scripts/` | Operational entry points for both products |
| `web/index.html` | CMCI primary public page (site root) |
| `web/cyclemark/` | CycleMark BTC public dashboard, published as a secondary product |
| `data/` | Research database, published market context and web payload |
| `docs/` | CMCI specifications, reports and CycleMark documentation |

## Documents

- [CMCI project charter v0.1](docs/cmci-project-charter-v0.1.md) — positioning, L1–L6 architecture, L5 partition rules, anti-circularity rules, Phase 1 acceptance.
- [CMCI-DATA-01 requirements v0.1](docs/cmci-data-01-requirements.md) — research data infrastructure requirements (P0).
- [CMCI technical design v0.1](docs/cmci-technical-design-v0.1.md) — storage, time governance, versioning, replay, audit design.
- [First real-data batch report](docs/cmci-first-batch-report.md) — coverage, licences, limitations and audit results.
- [Cycle framework R0](docs/cmci-cycle-framework-r0.md) — cycle definition, three label systems, six-phase framework.
- [Candidate cycle boundaries v0.1](docs/cmci-btc-cycle-boundaries-v0.1.md) — candidate boundaries, threshold sensitivity, alternatives.
- [Candidate cycle phases v0.1](docs/cmci-btc-cycle-phases-v0.1.md) — R1 phase labels with point-in-time L2 comparison.
- [Market stages v0.1](docs/cmci-market-stages-v0.1.md) — the two-level real-time stage model.
- [Independent audit checklist](docs/cmci-independent-audit-checklist.md) — reviewer steps for dataset and labels.
- [CycleMark BTC sub-product brief](docs/cyclemark-product.md).

## Research database

`CMCI-CORE-2015` is sealed on the EC2 research host with L1–L5 members, training / identification / validation partitions and a 90-day embargo. Current version is **v5** (FDUSD added, Ethena USDe source corrected, 13 per-fund ETF flows added); v1–v4 are `superseded`.

```bash
python scripts/cmci_first_batch.py --batches d2b,d4b
python scripts/cmci_daily_update.py          # incremental daily refresh used by cron
python scripts/cmci_build_core.py --new-version
python scripts/cmci_cycle_candidates.py     # R0 candidate cycle boundaries
python scripts/cmci_cycle_phases.py         # R1 candidate phase labels
```

- Market comparison (Yahoo vs Binance): `docs/cmci-market-comparison.md`, via `python scripts/cmci_compare_market.py`.
- BTC issuance verification: `docs/cmci-btc-issuance.md`.
- Full-range replay (2015 → now) keeps hashes and row counts; per-point CSV snapshots are opt-in with `--keep-snapshots` to limit disk use.

## Public site

`cyclemarket.predi.org` publishes a two-product layout from a single deployment:

| Path | Product |
|---|---|
| `/` | **CMCI** — primary product: two-level market stages, cycle-phase candidate, halving countdown, cycle loop, BTC-overlaid stablecoin and ETF charts, cycle history and graded evidence. |
| `/cyclemark/` | **CycleMark BTC · BFS** — secondary product: the existing daily BTC cycle dashboard. |

The CMCI page reads `data/cmci.json`, which `scripts/cmci_export_web.py` rebuilds from the research database on the server; the browser only renders it and never computes research numbers. `scripts/run_daily.sh` refreshes the CycleMark signals, incrementally appends new CMCI observations (`scripts/cmci_daily_update.py`), rebuilds the payload and publishes it. Because daily bars are only treated as available at the end of the following day, the published as-of date normally lags real time by one day. A Telegram summary goes out weekly on Friday (UTC 00:30, Beijing 08:30) to the chats configured in the host-only env file. The product UI defaults to English with a Chinese toggle.

## Development

Python 3.11 or later is required.

    python -m pip install -e ".[dev]"
    pytest
    python scripts/cmci_bootstrap.py

`scripts/cmci_bootstrap.py` creates the local CMCI database at `data/cmci/cmci.db` and registers a representative L1–L5 dictionary. Historical replay:

    python scripts/cmci_replay.py --dataset <dataset_code> --as-of 2024-03-10

Only observations whose `available_time` was known at the as-of instant are returned; each replay writes a hashed `replay_jobs` record.

Quality and look-ahead audits:

    python scripts/cmci_audit.py --type quality
    python scripts/cmci_audit.py --type lookahead --sample 500 --seed 7

CycleMark BTC continues to run unchanged: `python scripts/backfill_history.py`, `python scripts/run_daily.py`.

## Governance principles

1. No look-ahead: a historical decision may only use data whose `available_time` was already known at that time.
2. Append-only history: raw data is never overwritten in place; corrections are new versions.
3. Purpose isolation: L5 `training` / `identification` / `validation` partitions are registered up front and cannot be reused silently.
4. L6 never feeds back into L1–L4 driver identification.
5. Missing data is never silently filled, forward-filled or treated as zero.
6. Retrospective cycle labels are historical grouping variables only; they are never model inputs and never used to prove causation in the same window.
7. Every published state must be reproducible from versioned inputs and code.
8. Never commit credentials or redistribute data in violation of provider terms.

## Disclaimer

CMCI and CycleMark are educational and research projects, not investment advice, a recommendation to buy or sell, or a promise of future performance. Bitcoin is volatile and may result in substantial or total loss.

## License

Licensed under the MIT License. See [LICENSE](LICENSE).
