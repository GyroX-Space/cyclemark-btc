# Changelog · 版本历史

Every version upgrade, fix and research milestone is recorded here. This file is the project's change history; `README.md` is the current overview. Both are updated together with each change.

Versions are research milestones, not releases with a compatibility promise, and entries do not imply predictive validity.

## Unreleased

- Standing rule: `README.md` and `CHANGELOG.md` must be updated in the same change that alters behaviour, data coverage, research conclusions or the public site.
- Pending: an independent reviewer must complete `docs/cmci-independent-audit-checklist.md`; the quarterly refresh has not been scheduled yet.
- Pending task two: a formal common-driver / capital-competition test needs traditional risk-asset data (equities, credit) beyond BTC/ETH prices.

## 0.5.1 — 2026-12-03

Daily freshness fix.

- Fixed a real defect: the daily job rebuilt `web/data/cmci.json` from the research database but never appended new observations to that database, so the public page stayed frozen at the last manual batch run (`as_of` 2026-11-28 while the cycle was already in December).
- Fixed a second defect in the same path: the Binance and Yahoo converters stored the current, still-forming UTC daily bar as if it were a completed observation. Both now skip the current day, so a partial bar can never become the published close.
- Added `scripts/cmci_daily_update.py`: incremental refresh of FRED/ALFRED, Yahoo, Binance, Coin Metrics, DefiLlama, TFTC and derived series, with Blockchain.com charts refreshed weekly. It prints the latest observation and availability date per key series and writes `data/cmci/last_update.json`.
- Wired the update into `scripts/run_daily.sh` before the payload rebuild. Daily bars keep the conservative T+1 availability rule, so the published as-of date lags real time by one day by design, not by failure.
- Telegram delivery stays weekly on Friday (UTC 00:30), confirmed by the owner on 2026-12-03. The last message was 2026-11-27 and the next is due 2026-12-04; a manual delivery test on 2026-12-03 reached all four configured chats, so the channel itself is healthy.
- Note: the six partial 2026-12-03 Binance rows written before the guard existed cannot be deleted under the append-only rule; the next run appends the completed bar for that day as a newer vintage, which supersedes the partial value in every read.

## 0.5.0 — 2026-12-02

Cycle framework and public presentation.

- Added R0 `docs/cmci-cycle-framework-r0.md`: a working definition of a BTC major cycle, three separated label systems (retrospective / point-in-time / model), a six-phase descriptive framework, label field specification and anti-circularity rules.
- Added candidate cycle boundaries and R1 phase labels, generated from data by `scripts/cmci_cycle_candidates.py` and `scripts/cmci_cycle_phases.py`:
  - C1 2015-01-14 → 2017-12-16 → 2018-12-15, -83.4%;
  - C2 2018-12-15 → 2021-11-08 → 2022-11-21, -76.6%;
  - C3 2022-11-21 → 2025-10-06 → trough unconfirmed, -53.1% as of 2026-11-28.
- Recorded threshold sensitivity: 60% creates a spurious 2014 cycle from the data start; 80% merges C2 and C3. The 70% threshold is a readability compromise, not a natural law.
- Phase labels now keep a point-in-time L2 comparison, flag phase 1–3 windows with a ≤ -40% drawdown as low confidence, and list alternative divisions.
- Site: hero now shows `Cycle phase (candidate)` plus a next-halving countdown instead of a day counter; added a six-node cycle loop with the current candidate phase highlighted; renamed "cycle history" to "halving-interval history" so halving intervals are not presented as CMCI's cycle definition; documented that L1/L2 are real-time model labels.
- Data quality: DefiLlama stablecoin history before 2020 is materially under-covered, so charts, stage votes and phase evidence start at 2020-01-01; raw observations are retained but never used for conclusions.
- Operations: full-range replay no longer writes per-point CSV snapshots by default; superseded-version and full-range snapshots are treated as prunable. Server `data/` went from ~4.6 GB of replay snapshots to 48 MB while keeping the sealed version's three core snapshots.
- Added `docs/cmci-independent-audit-checklist.md` for third-party review.

## 0.4.0 — 2026-11-29

Data completion, D2–D6 acceptance.

- D2: added a Yahoo vs Binance comparison (`scripts/cmci_compare_market.py`). BTC overlap 3,391 days, ETH 3,307 days, no missing days on either side; median same-day close difference ~0.09%, P95 ~1.2%, concentrated in 2017-12 to 2018-01. Decision: Binance primary, Yahoo extension/cross-check, Kraken recorded `unavailable`.
- D3: protocol issuance derived from Coin Metrics `IssTotNtv`; supply check 4,348 days with 0 mismatches and a 12.5 BTC maximum deviation; halving events seeded in migration v7; one 2024-04-19 day-boundary anomaly documented.
- D4: added FDUSD; fixed a real symbol-collision defect where `USDe` and `USDE` both matched and Ethena USDe was replaced by XBANKING USDE; completed a 131-chain evaluation and decided not to split the total into per-chain core indicators.
- D5: added 13 per-fund ETF net flows (7,993 rows); per-fund sum matches total net flow exactly on all 723 days with detail. Per-fund AUM, shares and volume have no free stable source and are marked `unavailable`, never apportioned.
- D6: `CMCI-CORE-2015` resealed as **v5** (partition hash `6b0f1712…fb378`); full-range replay over 148 points from 2015-01-01 to 2026-11-29; quality audit 58 checks / 0 violations; look-ahead audit 665 checks / 0 violations.

## 0.3.0 — 2026-11-29

Two-level stages and the public CMCI page.

- Added `src/cmci/stages.py`: L1 macro regime and L2 crypto phase, both computed point-in-time from `available_time`-gated observations.
- Rebuilt the public page around cycle evidence: current snapshot, BTC-overlaid stablecoin and ETF charts, cycle history and graded evidence; removed internal research steps from the site.
- English is now the default UI language for all products, with a Chinese toggle.

## 0.2.0 — 2026-11-29

First real-data batch and the data foundation.

- D1: FRED/ALFRED ingestion with historical vintages for 10 macro series.
- D2: BTC/ETH daily bars from Binance public klines, with Yahoo retained as extension.
- D3: Blockchain.com on-chain series plus Coin Metrics issuance.
- D4: DefiLlama total and single-coin stablecoin supply.
- D5: TFTC spot ETF net flow and AUM.
- Sealed `CMCI-CORE-2015` v1–v3; added the BTC halving-cycle table (`scripts/cmci_btc_cycles.py`) and L2/L4 → L5 lead-lag tests (`scripts/cmci_relationships.py`).
- Public read-only JSON export via `scripts/cmci_export_web.py`; the browser never computes research numbers.

## Earlier governance clarifications (pre-0.2.0)

- Established a raw-market-data-first governance rule for all core scores.
- Removed Alternative.me Fear & Greed from BFS calculations; retained only as optional auxiliary display context.
- Reduced prototype BFS configured-weight coverage from 60% to 40% because only price-derived cycle-position and trend dimensions were implemented.
- Clarified that third-party calculated indicators, including provider-computed valuation metrics, are not core inputs by default.
- Required explicit exceptions, versioning and validation before third-party derived indicators can affect scores.

## 0.1.0 — 2026-10-25

- Added public BTC market-data ingestion and provisional BFS research scaffolding.
- Added daily archive, historical research backfill, static dashboard, AWS runner and documentation.
- BOS and composite state remain withheld pending complete features and validation.
