# CMCI 第一批真实数据接入报告 v0.1

运行日期：2026-11-28（D3 协议发行量于 2026-11-29 补齐）  
运行位置：EC2 `43.200.130.9`，仓库 `/home/ec2-user/simon/cyclemark-btc`  
数据库：`data/cmci/cmci.db`（服务器本地，迁移 v7）  
API Key：`~/.config/cmci/fred.env`（权限 600，不进入仓库）

## 1. 本轮完成情况

| 批次 | 内容 | 状态 |
|---|---|---|
| D1 | FRED/ALFRED 宏观数据（10 项） | 已接入（月度 vintage 快照） |
| D2 | BTC/ETH 日线行情 | 已接入并完成双源比较（Binance 主序列；Yahoo 延伸与交叉核对） |
| D3 | BTC 链上与供给 | 已接入（Blockchain.com 链上 + Coin Metrics 协议发行量） |
| D4 | 稳定币供应 | 已接入（DefiLlama 总供应 + USDT/USDC/DAI/USDe/FDUSD 单币；完成分链评估） |
| D5 | 美国现货 BTC ETF 资金流与 AUM | 已接入汇总与 13 只基金逐只净流入（TFTC，CC BY 4.0） |
| D6 | 数据集、回放、审计 | 已完成（`CMCI-CORE-2015` v5，已封存；全区间 147 个时点回放） |

执行命令：

```bash
python scripts/cmci_first_batch.py --batches d2b,d4b
python scripts/cmci_first_batch.py --batches d3b
python scripts/cmci_first_batch.py --batches d4b,d5
python scripts/cmci_build_core.py --new-version
python scripts/cmci_replay_range.py
python scripts/cmci_btc_cycles.py
python scripts/cmci_relationships.py
```

## 2. 实际覆盖

| 指标 | 起点 | 终点 | 观测数 | 说明 |
|---|---|---|---|---|
| FED_BALANCE_SHEET | 2014-01-01 | 2026-11-25 | 674 | 周频，143 个 vintage |
| FED_FUNDS_RATE | 2014-01-01 | 2026-11-26 | 4,713 | 日频，143 个 vintage |
| US_10Y_YIELD | 2014-01-02 | 2026-11-25 | 3,226 | 日频，143 个 vintage |
| US_10Y_REAL_YIELD | 2014-01-02 | 2026-11-25 | 3,226 | 日频，143 个 vintage |
| USD_BROAD_INDEX | 2014-01-01 | 2026-11-20 | 15,517 | 日频，94 个 vintage，修订频繁 |
| VIX | 2014-01-02 | 2026-11-26 | 3,283 | 日频，143 个 vintage |
| HY_CREDIT_SPREAD | 2023-11-28 | 2026-11-26 | 786 | 仅 37 个 vintage，ALFRED 历史受限 |
| US_YIELD_CURVE_10Y2Y | 2014-01-02 | 2026-11-27 | 3,227 | 日频，143 个 vintage |
| US_CPI | 2014-01-01 | 2026-10-01 | 755 | 月频，142 个 vintage |
| US_UNEMPLOYMENT | 2014-01-01 | 2026-10-01 | 254 | 月频，142 个 vintage |
| BTC_CIRCULATING_SUPPLY | 2015-01-01 | 2026-11-27 | 4,349 | Blockchain.com |
| BTC_ISSUANCE | 2015-01-01 | 2026-11-28 | 4,350 | 协议区块补贴（Coin Metrics） |
| BTC_BLOCK_COUNT | 2015-01-01 | 2026-11-28 | 4,350 | 出块数，用于发行量校验 |
| BTC_TX_FEES | 2015-01-01 | 2026-11-28 | 4,350 | 链上手续费，单独保存 |
| BTC_HASHRATE | 2015-01-01 | 2026-11-26 | 4,345 | Blockchain.com |
| BTC_DIFFICULTY | 2015-01-01 | 2026-11-26 | 4,345 | Blockchain.com |
| BTC_MINER_REVENUE | 2015-01-01 | 2026-11-26 | 4,348 | Blockchain.com |
| BTC_NETWORK_ACTIVITY | 2015-01-01 | 2026-11-26 | 4,345 | Blockchain.com |
| BTC_UNIQUE_ADDRESSES | 2015-01-01 | 2026-11-26 | 4,339 | 代理指标 |
| BTC_NETWORK_USAGE | 2015-01-01 | 2026-11-26 | 4,345 | L3 代理，复用链上交易数 |
| STABLECOIN_TOTAL_SUPPLY | 2017-11-29 | 2026-11-28 | 3,287 | DefiLlama，USD 计价；2020 年前历史明显低估 |
| STABLECOIN_SUPPLY_CHANGE | 2017-11-30 | 2026-11-28 | 3,286 | 由总供应差分 |
| STABLECOIN_USDT_SUPPLY | 2017-11-29 | 2026-11-28 | 3,287 | DefiLlama 单币 |
| STABLECOIN_USDC_SUPPLY | 2018-09-11 | 2026-11-28 | 3,001 | DefiLlama 单币 |
| STABLECOIN_DAI_SUPPLY | 2019-11-19 | 2026-11-28 | 2,567 | DefiLlama 单币 |
| STABLECOIN_USDE_SUPPLY | 2023-12-11 | 2026-11-29 | 1,085 | DefiLlama 单币（Ethena） |
| STABLECOIN_FDUSD_SUPPLY | 2023-05-27 | 2026-11-29 | 1,283 | DefiLlama 单币 |
| BTC_SPOT_ETF_NET_FLOW | 2024-01-11 | 2026-11-25 | 738 | TFTC |
| BTC_SPOT_ETF_AUM | 2025-05-06 | 2026-11-25 | 393 | TFTC 仅近期提供 AUM |
| BTC_ETF_FLOW_*（13 只） | 2024-01-11 | 2026-11-27 | 7,993 | TFTC 逐只净流入；DEFI 仅 16 日、MSBT 163 日 |
| BTC_USDT_CLOSE_BINANCE | 2017-08-17 | 2026-11-28 | 3,391 | Binance 日线收盘 |
| BTC_USDT_VOLUME_BINANCE | 2017-08-17 | 2026-11-28 | 3,391 | Binance 单场所成交量 |
| BTC_USDT_TRADES_BINANCE | 2017-08-17 | 2026-11-28 | 3,391 | Binance 成交笔数 |
| ETH_USDT_CLOSE_BINANCE | 2017-08-17 | 2026-11-28 | 3,391 | Binance 日线收盘 |
| ETH_USDT_VOLUME_BINANCE | 2017-08-17 | 2026-11-28 | 3,391 | Binance 单场所成交量 |
| ETH_USDT_TRADES_BINANCE | 2017-08-17 | 2026-11-28 | 3,391 | Binance 成交笔数 |
| BTC_USD_OHLCV | 2014-09-17 | 2026-11-28 | 4,456 | Yahoo，交易所参考序列 |
| BTC_VOLUME | 2014-09-17 | 2026-11-28 | 4,456 | 单一交易场所口径 |
| BTC_RETURN | 2014-09-18 | 2026-11-28 | 4,455 | 由收盘价计算 |
| BTC_REALIZED_VOL | 2014-10-17 | 2026-11-28 | 4,426 | 30 日年化实现波动 |
| BTC_DRAWDOWN | 2014-09-17 | 2026-11-28 | 4,456 | 由收盘价计算 |
| ETH_USD_OHLCV | 2017-11-09 | 2026-11-28 | 3,307 | Yahoo，未覆盖 2015–2017 |

说明：

- L5 市场观测以 Binance 公共 REST 为主：无需 API Key，BTCUSDT/ETHUSDT 自 2017-08-17 起完整覆盖，`measurement_scope` 标记为单一场内现货口径，成交量与成交笔数不代表全市场。
- Yahoo 序列保留用于 2014-09 至 2017-08 的历史延伸和交叉核对，不作为 Binance 的替代口径；Kraken 导入器保留但本轮未使用。
- 单币稳定币供应为 DefiLlama 链上口径（多链合计），是存量而非交易所流入；USDe 自 2025-05 才有可用历史，已在指标层标记 `partial_coverage`。D4b 首轮已入库，本轮重跑为幂等追加，新增 0 行。
- BTC 发行量已从“流通量日差分”升级为协议口径：Coin Metrics `IssTotNtv` 按 UTC 日汇总区块补贴，手续费由 `FeeTotNtv` 单独保存，不进入发行量；`BlkCnt`、`SplyCur` 用于交叉校验，详见 `docs/cmci-btc-issuance.md`。
- 所有历史观测都写入 `available_time`、`vintage_time`、`ingested_at`、`available_time_precision` 与 `available_time_method`。非 FRED 序列采用保守可得时间（T+1 或 T+2 日终），精度为 `date`。
- L3 的搜索热度、ETH 网络使用，以及 BTC Dominance、市场广度仍为 `unavailable`，未用不可靠数据填充。

### D2 双源比较结论

完整报告见 `docs/cmci-market-comparison.md`，机器可读结果见 `data/cmci/market-comparison.json`。

- 重叠区间内两源均为逐日连续：BTC 2017-08-17 至 2026-11-28 共 3,391 天，ETH 2017-11-09 至 2026-11-28 共 3,307 天，双方缺失日均为 0。
- 收盘价差异很小：BTC 同日相对差异中位数 0.09%、P95 1.20%；ETH 中位数 0.09%、P95 1.18%。差异集中在 2017 年 12 月至 2018 年 1 月，最大为 BTC 2017-12-23 的 -9.52%、ETH 同日的 -10.99%，与当时交易所价差和 USDT 溢价一致。
- 错一日对照的中位数差异（BTC 1.49%、ETH 2.05%）明显大于同日差异，说明两源日界基本对齐，同日比较是正确口径。
- 口径决定：2017-08-17 起以 Binance BTCUSDT/ETHUSDT 为主序列；2014-09-17 至 2017-08-16 仅用 Yahoo BTC 延伸，并保留“不同场所/计价口径”标记。Yahoo ETH 起点为 2017-11-09，不用其他来源补 2015–2017。
- Kraken：完整历史 OHLCVT 仅能手动导出 CSV，无公开无密钥接口，本轮记录为 `unavailable`，未估算、未模拟。

### D4 稳定币历史数据质量问题

在 R1 阶段统计中发现 DefiLlama 的历史稳定币总量存在明显低估：

- 2018-06-01 总供应仅 6,018 万美元，2018-12-15 为 3.82 亿美元；同期 USDT 单币也只有 6,010 万美元和 2,510 万美元，远低于公开记录。
- 2019-12-31 USDT 回升到 31.99 亿美元，2020-06-01 为 90.87 亿美元，此后与公开记录基本一致。
- 因此 **2020-01-01 之前的总量与单币序列只保留原始观测，不用于阶段统计、资金流结论或回测特征**；阶段标签在 2020 年前不引用稳定币证据。
- 该问题来自上游历史覆盖不完整，不是本地聚合错误；不补数、不缩放、不插值。2020 年后的数据继续使用。

### D4 稳定币分链评估

DefiLlama 的 `/stablecoin/{id}` 端点提供逐链 `chainBalances`（含 `circulating` 与 `bridgedTo`）。以 USDT 为例（2026-11-28）：

- 有余额的链共 131 条，逐链 `circulating` 合计 1,736.67 亿美元，与资产层 `totalCirculating` 一致；另有 32 条链最新值为 0。
- 高度集中：Tron 约 52.5%、Ethereum 约 37.7%、BSC 约 5.3%，前两条链合计约 90.2%。
- 逐链时间序列起点不同，链集合持续变化；`bridgedTo` 与 `circulating` 不能直接相加，否则会把跨链桥接供应重复计算。

结论：本轮不把 131 条链拆成 131 个核心指标。核心数据集保留稳定币总量与单币总量；逐链拆分只在明确研究假设（如 Tron vs Ethereum 的结构差异）时按需提取，并单独处理桥接口径。该评估不产生新的估算数据。

### D5 单只 ETF 数据

来源调查报告见 `docs/cmci-etf-sources.md`。

- 采用 TFTC 公开 JSON（CC BY 4.0）：总净流入、总 AUM、逐只净流入。总净流入与总 AUM 覆盖 2024-01-11 至 2026-11-27，共 739 个交易日。
- 已入库 13 只基金的逐只净流入，共 7,993 条；其中 10 只覆盖 723 日，BTC Mini 自 2024-07-31，MSBT 自 2026-04-08，DEFI 仅 16 日。
- 723 个有逐只明细的交易日中，逐只净流入之和与总净流入差异为 0（阈值 $1）。
- 逐只 AUM、份额与成交量在免费公开来源中不可得，标记为 `unavailable`；没有按总 AUM 比例分摊，也没有补零。来源发布的零值按零值保存，来源未列出的日期保持缺失。

## 3. 治理与授权登记

已登记 9 个数据源及其授权条款：

| 数据源 | 内部研究 | 商业使用 | 再发布 | 署名 | 本轮用途 |
|---|---|---|---|---|---|
| FRED/ALFRED | 允许 | 不允许 | 不允许 | 需要 | L1 宏观 |
| Blockchain.com | 允许 | 不允许 | 不允许 | 需要 | L2 链上 |
| DefiLlama | 允许 | 不允许 | 不允许 | 需要 | L4 稳定币 |
| TFTC | 允许 | 允许（CC BY 4.0） | 允许 | 需要 | L4 ETF |
| Yahoo Finance | 允许 | 不允许 | 不允许 | 需要 | L5 历史延伸 |
| Binance | 允许 | 不允许 | 不允许 | 需要 | L5 主行情 |
| Coin Metrics | 允许 | 不允许 | 不允许 | 需要 | L2 协议发行量、出块数、手续费 |
| Kraken | 允许 | 不允许 | 不允许 | 需要 | 已登记，本轮未使用 |
| CMCI Derived | 允许 | 不允许 | 不允许 | 不需要 | 派生序列 |

指标层记录 `source_grade`、`measurement_scope`、`proxy_flag`、`license_status`、`coverage_status`；治理表与授权表均为 append-only。

## 4. D6 数据集与审计

- 数据集：`CMCI-CORE-2015`，版本 v5，状态 `sealed`
- 分区：
  - `training`：2015-01-01 – 2019-09-30
  - `identification`：2020-01-01 – 2022-09-30
  - `validation`：2023-01-01 – 2026-11-28
  - 相邻分区隔离期 90 天
- 分区哈希：`6b0f1712…fb378`
- 重点回放：2018-06-01（23,393 行）、2021-06-01（55,222 行）、2024-06-01（90,066 行），均按 `available_time` 还原
- 全区间回放：2015-01-01 至 2026-11-29，148 个时点（月末 + 关键窗口），行数 0–129,428；2015-01-01 当日尚无满足可得时间的观测，2015-01-31 起有数据。最后一个时点体现 T+1 可得性，数据集成员边界仍为 2026-11-28。
- 全区间回放默认只保留 `replay_jobs`、结果哈希与汇总 JSON，不落逐时点 CSV 快照；需要人工检查时显式加 `--keep-snapshots`。已生成的 `full-range*` 快照属于可复现的批量审计产物，可安全清理；审计只核对哈希与行数，不因这些快照被删除而告警。
- 被取代版本（`superseded`）的 replay CSV 快照可清理，保留哈希与行数即可；当前 `sealed` 版本的 3 个核心回放快照保留。
- 质量审计：58 项检查、0 违规（112 条警告来自缺失发布时间与超期旧版本，属预期）
- 前视审计：665 项检查、0 违规（551 条警告为历史 `superseded` 版本回放哈希漂移，不涉及活跃版本）

注：v1 未包含 L1，v2 为 Yahoo 行情版本，v3 为 D2–D5 首批完整版本，v4 加入 D3 协议发行量，均已标记为 `superseded`；v5 加入 FDUSD、修正 Ethena USDe 来源、加入 13 只 ETF 逐只净流入，为当前有效版本。

关键窗口抽查（按 `available_time` 还原）：

| 时点 | 行数 | 尚无数据的成员 |
|---|---|---|
| 2015-01-31 | 500 | 55 |
| 2015-12-31 | 6,172 | 53 |
| 2017-12-31 | 19,470 | 44 |
| 2018-12-31 | 29,050 | 43 |
| 2020-03-12 | 41,538 | 30 |
| 2021-12-31 | 61,787 | 30 |
| 2022-12-31 | 71,973 | 30 |
| 2023-12-31 | 83,774 | 15 |
| 2024-01-11 | 84,095 | 15 |
| 2024-04-21 | 88,269 | 4 |
| 2026-11-28 | 129,392 | 0 |
| 2026-11-29 | 129,428 | 0 |

“尚无数据的成员”主要是尚未开始的历史序列（如 2024 年才出现的 ETF、2023 年才有历史的 FDUSD），不是缺失或回填错误。

## 5. 已知限制

1. FRED 宏观 vintage 采用月末快照（每指标约 142–143 个版本），月内发布的数据可能最多延迟约 30 天才被记为可得；精度为日期级。
2. HY_CREDIT_SPREAD 的 ALFRED 历史版本仅从 2023-11 起可得，已按实际覆盖标记为 `partial_coverage`，不能用于 2015–2023 的历史检验。
3. USD_BROAD_INDEX 修订频繁，15,517 条观测中包含多版本，使用时必须按 `available_time` 取当时版本。
4. Binance 的 BTCUSDT/ETHUSDT 均从 2017-08-17 开始；2015–2017-08 的 L5 仍依赖 Yahoo 延伸序列，不能用 Binance 回填不存在的历史。
5. ETF AUM 从 2025-05 才有完整数据；ETF 净流入从 2024-01-11 开始，属于结构性新变量，不能向前补零。
6. Blockchain.com 图表没有官方发布时间，采用保守 T+1 可得时间，精度为日期级。
7. 稳定币供应是存量，变化不等同于交易所资金流入；单币供应为多链合计，无法拆分到具体链或地址。
8. USDe 的 DefiLlama 历史自 2023-12-11 起（Ethena USDe，id 146）。此前按大写符号匹配曾误取 XBANKING USDE，现已修正；FDUSD 自 2023-05-27 起，二者均为单币口径。
9. L3 注意力、ETH 使用、Dominance、市场广度尚未接入，不阻塞首批核心数据集。
10. BTC 发行量为日频协议聚合，未保存逐区块原始记录；2024-04-19 存在 2 个区块的日界差异，已在 `docs/cmci-btc-issuance.md` 记录。Coin Metrics 社区数据仅限内部研究，不可再发布。
11. 单只 ETF 只有净流入，逐只 AUM、份额与成交量不可得；DEFI 仅 16 个交易日、MSBT 163 个交易日，不能独立分析。
12. 稳定币与 ETF 的最新观测可到 2026-11-29，但核心数据集时间边界固定为 2026-11-28，边界外数据不进入数据集。
13. DefiLlama 稳定币总量与单币历史在 2020-01-01 前存在明显低估，仅保留原始观测，不用于阶段统计、资金流结论或回测特征。

## 6. 稳定币数据源评估（The Block / DefiLlama）

- **DefiLlama（采用，但 2020 年前历史不可用）**：`stablecoins.llama.fi` 公共 API 可直接返回总供应与单币历史，无需 Key，字段稳定，已用于 D4。其 2020 年前历史存在明显低估，只保留原始观测，不用于阶段统计或资金流结论。官网 `defillama.com/stablecoins` 的页面与 CSV 下载受 Cloudflare 保护（直接请求返回 403），但 CSV 内容可由 API 结果本地生成，不影响入库。
- **The Block（不采用）**：`theblock.co/data/stablecoins` 页面可访问（HTTP 200），但数据以脚本内嵌图表形式提供，没有稳定的 CSV/JSON 下载端点，且抓取与再发布条款不明确。作为人工核对来源保留，不进入自动管道。
- 结论：正式管道以 DefiLlama API 为准；若后续需要 The Block 的图表口径，仅做人工抽样比对。

## 7. 下一步

1. 在 v5 上完成“共同驱动 / 资本竞争”的正式检验；需要补充股票等传统风险资产数据，不能仅凭价格相关性推断资金迁移。
2. 补齐 L4 的稳定币链上流向与交易所净流入，替代存量与价格代理。
3. 将 L3 注意力与市场广度纳入后续批次。
4. 安排独立人员复核（D6 的独立审计项尚未完成，目前为自动审计）。