# Phase 0 技术决策记录（TECHNICAL_DECISIONS）

> 版本：Phase 0–4（2026-11-18）
> 说明：本文记录 Phase 0 已验证的事实和建议选型；标记“待确认”的条目需要用户批准后，
> 才在 Phase 1 及之后生效。本文不替代 `PRD.md`，与 PRD 冲突时以 PRD 为准并报告。

## 一、决策总览

| ID | 决策 | 状态 |
|---|---|---|
| TD-01 | 运行时使用 uv 托管的 CPython 3.12.x，不用 Anaconda base | 建议，Phase 1 执行前确认 |
| TD-02 | 锁定 akshare 1.20.42 / pandas 2.3.3 / numpy 2.2.6 | 已验证，Phase 1 写入 pyproject |
| TD-03 | 行情主源新浪，指数日线/备用源腾讯，东财仅备用 | 已验证 |
| TD-04 | 存不复权价格 + 复权因子，前复权按需生成 | 已验证 |
| TD-05 | 指数日线必须做“最后日期 = 最近交易日”校验，新浪滞后时用现货/腾讯补 | 已验证问题，Phase 2 实现 |
| TD-06 | 盘中快照用新浪批量接口，默认 60 秒一次，不用全市场快照轮询 | 已验证 |
| TD-07 | 技术指标自实现；TA-Lib 只用于测试交叉校验；不采用 pandas-ta | 建议 |
| TD-08 | DeepSeek：Flash=`deepseek-flash`，Pro=`deepseek-v4-pro`；单价写入配置 | 文档已验证，API 调用未验证 |
| TD-09 | 保底推送：macOS 通知（本机）+ Bark（跨设备，推荐）；微信推送 Phase 6 | 部分验证 |
| TD-10 | 双向对话首期用 CLI；微信双向需公网回调，不进 MVP | 结论 |
| TD-11 | 国内数据接口默认直连，不走系统代理；可配置 | 已验证 |
| TD-12 | 时间统一 Asia/Shanghai，日线时间戳用交易日 15:00；快照用源时间 | 建议 |
| TD-13 | SQLite + WAL + busy_timeout，表结构按 PRD 第四章 | Phase 1 执行 |
| TD-14 | 密钥用 `.env`（600）或 Keychain；launchd 自行加载 | Phase 1 执行 |
| TD-15 | macOS 27.0 与 PRD 的 macOS 26 不一致，需用户确认文档更新 | 待用户确认 |
| TD-16 | Node.js 存在但 MVP 不使用；不引入 Docker / Redis / PostgreSQL | 已确认 |

## 二、逐项说明

### TD-01 Python 运行时

- 现状：PATH 第一个 `python3` 是 Anaconda 3.12.7（`/opt/anaconda3`），其 numpy 1.26.4 / pandas 2.2.2
  与 pandas-ta 等库的版本要求冲突，且系统级安装不可控。
- 决策：项目使用 uv 创建的独立 venv，Python 固定 3.12.x（Phase 0 用 3.12.14 验证）。
- 理由：
  - akshare 1.20.42 要求 Python >= 3.11.5；
  - TA-Lib 0.8.3 在 3.12 / macOS arm64 有可用 wheel；
  - 3.13 虽然存在，但没有必要冒生态兼容风险。
- 待确认：是否接受 3.12 作为项目基线（而不是 3.13 / 3.11）。

### TD-02 依赖版本

Phase 0 实际验证通过的组合：

| 包 | 版本 | 用途 |
|---|---|---|
| Python | 3.12.14（uv 托管） | 运行时 |
| akshare | 1.20.42（2026-11-13 发布） | 数据接口 |
| pandas | 2.3.3 | 数据处理 |
| numpy | 2.2.6 | 数值计算 |
| TA-Lib | 0.8.3（仅开发/测试） | 指标交叉校验 |
| ruff | 0.16.6（本机已有） | 代码检查 |

说明：

- 本机 Anaconda 里已有 akshare 1.18.64，但它是旧版本；Phase 1 应安装 1.20.42 到项目 venv。
- akshare 1.20.42 会显式抛出 `Push2RateLimitError`，便于实现退避；旧版本没有这个错误类型。
- pytest / httpx / pydantic 等 Phase 1 及以后才引入，届时再锁定版本。

### TD-03 行情数据源主备

| 用途 | 主源 | 备用 / 校验 | 说明 |
|---|---|---|---|
| 个股历史日线（不复权） | 新浪 `stock_zh_a_daily` | 腾讯 `stock_zh_a_hist_tx` | 新浪返回 938 行（2023-01 起） |
| 复权因子 | 新浪 `qfq-factor` / `hfq-factor` | 无 | 只在分红日返回，需向前填充 |
| 主要指数日线 | 新浪（历史）+ 现货补当日 | 腾讯 `stock_zh_index_daily_tx` | 新浪对深市指数可能滞后 1 日 |
| 最新行情（单只/批量） | 新浪 `hq.sinajs.cn` | 腾讯 `qt.gtimg.cn` | 0.1–0.2 秒，支持批量 |
| 交易日历 | 新浪 `tool_trade_date_hist_sina` | 无 | 8,797 行，含未来日期 |
| 股票基础信息 | 交易所官方列表 | 东财（备用） | 上交所列表无行业字段 |
| 东方财富接口 | **不作为主源** | 低频备用 | 本机 IP 曾触发 push2 限流 |

东方财富的问题不是“永远不可用”，而是“短时间内请求过多会被临时限流，恢复时间 5–40 分钟以上”。
因此 Phase 2 的采集器必须：失败重试 + 指数退避 + 单源失败不影响其它源 + 记录 `source`。

### TD-04 复权口径

- 数据库存：不复权 OHLCV + 复权因子（`adjust_factors`）。
- 前复权按需生成：
  - 新浪 `qfq-factor` 序列满足 `qfq_close = raw_close / qfq_factor`；
  - 或者用 hfq 因子：`qfq_close = raw_close * hfq_factor_t / hfq_factor_latest`。
- 关键实现细节：因子稀疏，必须用 `merge_asof(direction="backward")` 从窗口之前的因子向后填充；
  只取窗口内的因子会导致窗口前段缺失。
- 已验证误差：0.005 元（来自价格两位小数舍入），满足 Phase 3 指标计算需要。

### TD-05 指数日线新鲜度

- 事实：2026-11-18 收盘后，新浪 `stock_zh_index_daily` 对深证成指、创业板指仍返回 11-17 的数据；
  上证指数、沪深 300 为 11-18。腾讯日线四个指数都是 11-18。
- 决策：
  1. 每日收盘任务用新浪日线写历史；
  2. 用新浪指数现货（`stock_zh_index_spot_sina`）补齐当日；
  3. 用腾讯日线（或东财，低频）做最终校验；
  4. 任何源写入前校验 `last_date == 最近交易日`，不满足则标记 `is_final=false` 并告警，不静默接受旧数据。
- 不采用“每天全量拉腾讯日线”的原因：4 个指数约 37–44 秒（按年份分片），成本明显高于新浪。

### TD-06 盘中快照与轮询频率

- 接口：`https://hq.sinajs.cn/list=sh600519,sz000001,...`，一次可请求整个自选股列表。
- 实测：10 只批量单次约 0.17 秒；5 次采样中位数 0.108 秒；30 次、每秒 1 次连续请求无失败。
- 建议默认 **60 秒一次**（符合 PRD“不低于 1 分钟”），配置允许 30–300 秒；
  单个进程同一时间只发一个快照请求；失败按 2/4/8 分钟退避。
- 不使用 `stock_zh_a_spot` / `stock_zh_a_spot_em` 全市场快照做盘中轮询（一次 5,000+ 行，易被限流）。
- 备用源：腾讯 `qt.gtimg.cn`，字段更少但够用。

### TD-07 指标库选型

- **自实现**：MA / MACD / RSI / 布林带 / ATR / OBV / ADX 由项目代码计算，便于控制口径和测试。
- **TA-Lib 0.8.3**：只在开发/测试环境用于交叉校验（Phase 3），不进入运行时依赖。
- **pandas-ta 0.4.71b0**：不采用。理由是 beta、要求 pandas >= 2.3.2、版本和 API 稳定性不足；
  PRD 也要求“pandas-ta 的维护和兼容性需 Phase 0 核实后才可采用”。
- 指标口径（MACD 柱 = 2 × (DIF − DEA)、Wilder 平滑等）沿用 PRD 3.3，Phase 3 再用行情软件样本确认布林带标准差口径。

### TD-08 DeepSeek 接入

- 模型 ID：
  - Flash：`deepseek-flash`（DeepSeek-V4.1-Flash-1017）；
  - Pro：`deepseek-v4-pro`（DeepSeek-V4-Pro-0813）。
- 价格以人民币 / 百万 tokens 写入配置（见 `ENVIRONMENT.md` 第八节），并保留 `effective_date` 和来源 URL。
- 高峰/空闲时段会影响价格，预算统计按调用时刻判断时段；中国法定节假日需要单独维护，或保守按高峰估算。
- 思考模式默认开启；Phase 5 的意图识别、摘要类任务应显式关闭思考模式以控制输出 token（需按官方文档参数实现）。
- Function Calling 与 JSON 输出均支持，满足 PRD 的“规则优先 + 模型意图识别”方案。
- **未验证**：实际 API 调用（缺 Key）；Phase 5 开始前必须补验。

### TD-09 保底推送

- macOS 通知：命令执行成功，通知中心有记录；但在专注模式下 `presented=0`，可见性未确认；仅本机可见。
- Bark：免费、HTTP API、APNs、可自建服务端、无需公网/白名单；需要 iPhone 和用户提供 key。
  推荐作为跨设备保底渠道（Phase 4 由用户决定是否启用）。
- 企业微信 / PushPlus / 服务号：属于微信推送，见 `WECHAT_FEASIBILITY.md`，Phase 6 独立验收。
- 结论：Phase 4 先实现 `Notifier` 抽象 + macOS 渠道；Bark 作为可选渠道，不阻塞 MVP。

### TD-10 双向对话

- 首期：CLI Adapter（始终保留）。
- 微信双向：需要公网可达的回调地址；企业微信自建应用只接收“发给应用的消息”，
  微信公众号测试号可做 PoC 但仅用于测试；本地 Mac 需要隧道 / VPS。
- 结论：微信双向不进入 MVP；Phase 6 若用户需要，再单独做可行性和安全评估。

### TD-11 代理策略

- 事实：系统代理 `127.0.0.1:7897`；新浪通过代理也可用，直连也正常；DeepSeek 直连可达。
- 决策：数据源层默认直连（不读取系统代理），配置中保留 `use_proxy` 开关；
  避免代理故障、出口 IP 变化、DNS 污染等问题影响行情采集。
- 实现方式（Phase 2）：requests 使用独立 Session 并设置 `trust_env=False`，
  或显式 `proxies={}`；不要依赖进程级环境变量。

### TD-12 时间口径

- 统一 `Asia/Shanghai`。
- 日线时间戳：交易日 **15:00:00+08:00**（收盘）；盘中未收盘的当日 K 线标记 `is_final=false`。
- 快照：使用数据源自带日期/时间（新浪返回 `date`、`time` 字段），不要用采集时间冒充行情时间。
- 数据库存 ISO 8601 带偏移的字符串；采集时间单独存 `collected_at`。
- 数据新鲜度判断：快照时间与最近交易日的收盘时间比较；过期数据不触发预警（Phase 4）。

### TD-13 数据库

- SQLite，WAL，`busy_timeout`，短事务；表结构按 `PRD.md` 第四章。
- 唯一键：`market_quotes(symbol, timestamp, frequency)`、`adjust_factors(symbol, trade_date)` 等。
- 指标是否落库由 Phase 3 决定；Phase 0 不预设。

### TD-14 密钥与安全

- Key 只从 `.env`（权限 600）或 macOS Keychain 读取；不写进代码、不提交 Git。
- launchd 不读取 shell 配置，程序必须自己加载密钥。
- Phase 1 先做 `.env` 加载；Keychain 作为可选后端。
- 本机当前没有 DeepSeek Key，`.env` 不存在。

### TD-15 系统环境

- 实际 macOS 27.0，PRD 写 macOS 26：需要用户确认是否更新 PRD 描述。
- 电源设置：`SleepDisabled=0`，AC/电池睡眠 1 分钟；launchd 任务在睡眠时不会执行。
  修改电源设置属于改变系统环境，必须用户批准，Phase 0 未修改。
- Docker 已安装但本项目不使用；OpenClaw / Ollama 未安装，符合 PRD。

### TD-16 技术栈边界

- 不引入 Node.js、Docker、Redis、PostgreSQL、消息队列、多 Agent 框架。
- 微信接入不使用非官方协议、客户端注入、itchat/wechaty 等方案（封号风险，PRD 明确限制）。

## 三、需要用户确认/决定的事项

| # | 事项 | 建议 |
|---|---|---|
| 1 | DeepSeek API Key | 提供 Key（`.env` 或 Keychain）后补跑 `verify_deepseek.py`；否则 Phase 5 前必须补验 |
| 2 | 保底推送渠道 | macOS 通知（本机）+ Bark（iPhone，需安装 App）；是否接受 Bark？ |
| 3 | 微信是否为 MVP 必须 | 不是；建议 Phase 6 独立验收，先确认推送方案和企业微信/第三方服务的前提 |
| 4 | Python 基线 | 3.12.x |
| 5 | 盘中轮询频率 | 默认 60 秒，可配置 30–300 秒 |
| 6 | 代理策略 | 国内接口默认直连 |
| 7 | macOS 版本描述 | 确认更新 PRD 的 “macOS 26” 为 27.0（需用户批准修改 PRD） |
| 8 | 上交所行业数据源 | Phase 2 再选（巨潮 / 申万 / 东财备用），先不阻塞 |
| 9 | 指数日线补齐方式 | 新浪历史 + 现货补当日 + 腾讯校验；Phase 2 详细方案再确认 |

## 四、与 PRD 的偏差 / 风险

1. **没有修改 PRD**：macOS 版本差异、DeepSeek 价格和“项目状态”描述只在本报告记录，等用户决定。
2. **东方财富限流**：不影响 MVP，但需要把“多源 + 退避 + 新鲜度校验”写进 Phase 2 设计。
3. **DeepSeek 未实测**：价格和模型 ID 来自官方文档；实际调用前不能声称“API 已调通”。
4. **微信推送有条件**：企业微信方案需要可信 IP（固定公网出口）和用户配置；第三方服务有额度和隐私限制。
5. **macOS 通知可见性**：专注模式会静默；不能把“命令成功”当成“用户一定看到”。

## 五、Phase 1–4 实现决策（2026-11-18）

- 代码结构：`data_sources/`（AKShare + 新浪快照）、`market/`（日历、股票、行情、重试）、
  `analysis/`（qfq、指标、derived、服务）、`alerts/`（规则、引擎）、`messaging/`（macOS/Bark）、
  `storage/`（SQLite、备份）、`main.py`（CLI）。
- 数据源：AKShare 1.20.42 固定版本（1.20.45+ 改名了 `tool_trade_date_hist_sina` 等接口，不能直接升级）。
- 行情：个股日线 665 行（约 2.7 年）、复权因子 33 行；指数 486 行 + 当日快照补丁。
- 快照：直连 `hq.sinajs.cn`，不读取系统代理；盘中任务默认 60 秒一次。
- 指标：按需计算，不落库；参数版本 `v1`。
- MACD：EMA 采用通达信式递归（首值种子）；柱 = 2 × (DIF − DEA)。
- 布林带：样本标准差 `ddof=1`（通达信 `STD`），不是 TA-Lib 的总体标准差。
- 校验：MA/RSI/ATR/ADX/OBV 与 TA-Lib 对 600519、000001 真实样本逐值一致；
  MACD/布林带因口径不同，仅做公式校验并记录，不做 TA-Lib 直接对照。
- 预警：9 种规则；穿越规则持久化 `last_state`；条件规则冷却；触发写 `alert_events`。
- 盘中：MA = 前 N−1 日收盘 + 当前价；成交量 = 20 日均量 × 已交易时长/240。
- 过期保护：默认 10 分钟；非交易时段脚本直接退出；过期行情不触发。
- 推送：macOS 通知默认；Bark 需 `BARK_KEY`；组合渠道失败回退；失败事件可重试。
- 备份：SQLite 在线备份 API，默认保留 7 份。
- 定时：launchd 模板（盘中 60 秒 / 收盘工作日 16:30），未自动安装。

## 六、版本记录

| 日期 | 变更 |
|---|---|
| 2026-11-18 | Phase 0 初稿：环境、数据源、复权、指标、DeepSeek、推送、微信结论 |
