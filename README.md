# 个人 AI 投资助理（fina-max）

A 股个人投资研究助理。当前完成 **Phase 1–4（数据端）**，等待统一验收。

> 大模型（Phase 5）和微信（Phase 6）暂缓；Phase 0 环境/选型记录见
> `ENVIRONMENT.md`、`TECHNICAL_DECISIONS.md`、`WECHAT_FEASIBILITY.md`。
> 使用手册：`USAGE.md`；验收指南：`ACCEPTANCE.md`。
> 需求与规则：`PRD.md`、`DEVELOPMENT.md`、`PROMPTS.md`。

## 当前能力

- 行情采集：个股日线（不复权）、复权因子、主要指数日线、盘中快照。
- 行情查询：最新行情、历史行情、主要指数。
- 技术分析：MA / MACD / RSI / 布林带 / ATR / OBV / ADX，结构化 `derived` 结果。
- 自选股：增删查、批量更新。
- 预警：价格、涨跌幅、均线穿越、成交量异常、RSI 阈值；穿越/条件触发、冷却、触发记录。
- 推送：macOS 系统通知；可选 Bark（iPhone）。
- 定时任务：盘中预警、收盘更新 + 指标 + 备份；launchd 模板。
- 存储：SQLite（WAL + busy_timeout），在线备份与保留策略。

## 快速开始

```bash
cd /Users/clips/VSCodeProjects/fina-max

# 1. 安装（Python 3.12.14，uv 托管）
uv sync --extra dev

# 2. 初始化数据库
uv run python scripts/init_db.py

# 3. 导入自选股 / 提醒（仅首次；之后以数据库为准）
uv run python scripts/import_config.py

# 4. 更新自选股与主要指数行情
uv run investment-assistant update

# 5. 查询 / 分析
uv run investment-assistant query 600519
uv run investment-assistant analyze 600519
uv run investment-assistant watchlist list
uv run investment-assistant alerts list
```

## 常用命令

```text
investment-assistant update [symbols...] [--days 500] [--no-indices]
investment-assistant query <代码或名称> [--json]
investment-assistant history <代码或名称> [--days 30] [--json]
investment-assistant analyze <代码或名称> [--json]
investment-assistant indicators <代码或名称>
investment-assistant indices

investment-assistant watchlist add <代码> [--note 说明]
investment-assistant watchlist remove <代码>
investment-assistant watchlist list

investment-assistant alerts add <代码> <规则类型> [参数...]
investment-assistant alerts list [--symbol 代码]
investment-assistant alerts enable|disable|delete <id>
investment-assistant alerts events [--limit 20]

investment-assistant notify-test [--title ...] [--message ...] [--sound Glass]
```

规则类型：

| 类型 | 触发方式 | 参数 |
|---|---|---|
| `price_above` / `price_below` | 穿越 | `--price` |
| `pct_up` / `pct_down` | 条件（受冷却限制） | `--percent` |
| `cross_above_ma` / `cross_below_ma` | 穿越 | `--period`（默认 20） |
| `volume_spike` | 条件（受冷却限制） | `--multiplier`、`--window` |
| `rsi_above` / `rsi_below` | 穿越 | `--threshold` |

示例：

```bash
uv run investment-assistant alerts add 600519 price_above --price 1500 --cooldown 60
uv run investment-assistant alerts add 600519 cross_below_ma --period 20
```

## 数据与计算口径

- 数据源：新浪（个股日线 / 复权因子 / 指数日线 / 快照），AKShare 作为接口层；
  东方财富仅备用（曾触发 IP 限流）。
- 个股/指数日线时间戳：交易日 15:00（`Asia/Shanghai`）。
- 去重：`(symbol, timestamp, frequency)` 唯一，重复采集更新。
- 复权：数据库存不复权和后复权因子；分析时按需生成前复权序列
  （`qfq = raw × factor_t / factor_latest`）。
- 指数新鲜度：日线最后日期若早于最近交易日，用当天快照补一根日线；
  数据源失败时保留已有日线并记录警告。
- 指标：按需计算，不落库（避免除权后全量重算和历史指标失真）。
- MACD：`DIF = EMA12 - EMA26`，`DEA = EMA(DIF, 9)`，柱 = `2 × (DIF − DEA)`；
  EMA 采用通达信式递归（以首个值为种子）。
- 布林带：`STD` 采用样本标准差（`ddof=1`，对应通达信 `STD`）。
- 与 TA-Lib 交叉校验：MA / RSI / ATR / ADX / OBV 逐值一致；
  MACD 和布林带因口径差异不直接用 TA-Lib 对照，已记录。

## 预警与推送

- 盘中 MA：用前 N−1 个交易日收盘价 + 当前最新价计算。
- 盘中成交量：`20 日均量 × 已交易时长占比` 折算，避免开盘误报。
- 穿越规则只在状态变化时触发；条件规则受冷却时间限制。
- 行情过期（默认 10 分钟）不触发；非交易时段不执行盘中判断。
- 触发记录写入 `alert_events`，推送失败记录为 `failed`，可重试。

推送渠道：

- macOS 通知：默认启用，仅本机可见。
  ```bash
  uv run investment-assistant notify-test --sound Glass
  uv run python scripts/test_notification.py --sound Glass
  ```
  如果命令成功但看不到横幅：
  1. 系统设置 → 通知 → **脚本编辑器（Script Editor）** → 允许通知，样式选“横幅”或“提醒”；
  2. 关闭专注模式，或在专注模式里允许“脚本编辑器”；
  3. 再运行一次 `notify-test`。
  诊断脚本会读取通知中心记录并检查专注模式；`presented=0` 常见于专注模式静默。
- Bark：在 `.env` / 环境变量中设置 `BARK_KEY`，并把
  `config/settings.yaml` 的 `messaging.channels` 设为 `[macos, bark]`。
- 微信推送属于 Phase 6，见 `WECHAT_FEASIBILITY.md`。

## 定时任务

```bash
# 手动验证
uv run python scripts/run_alerts.py          # 非交易时段会直接退出
uv run python scripts/daily_close.py         # 非交易日跳过更新
uv run python scripts/backup_db.py
```

launchd 模板在 `launchd/`，安装/卸载说明见 `launchd/README.md`。
**重新安装需要用户明确确认**；当前已安装。

- `com.finamax.intraday`：每 60 秒运行，脚本自己判断交易时段。
- `com.finamax.daily`：周一至周五 16:30，更新日线、计算指标、备份。

## 配置

`config/settings.yaml`：

| 段 | 关键项 |
|---|---|
| `app` | 名称、时区（`Asia/Shanghai`） |
| `database` | 数据库路径、schema、WAL `busy_timeout`、备份目录/保留数 |
| `logging` | 日志目录、级别、保留天数 |
| `indicators` | MA 周期、MACD/RSI/BOLL/ATR/ADX 参数、参数版本 |
| `alerts` | 行情过期分钟数、盘中检查间隔 |
| `messaging` | 启用渠道、Bark key 的环境变量名 |

环境变量覆盖：`IA_DB_PATH`、`IA_LOG_DIR`、`IA_LOG_LEVEL`。

密钥优先级：环境变量 → `.env`（建议 600 权限） → macOS Keychain。
launchd 不读取 shell 配置，程序自行加载。

## 目录结构

```text
fina-max/
├── pyproject.toml / uv.lock / .python-version
├── README.md
├── config/
│   ├── settings.yaml
│   ├── watchlist.yaml        # 仅首次导入
│   └── alert_rules.yaml      # 仅首次导入
├── database/schema.sql
├── launchd/                  # plist 模板 + 安装说明
├── data/                     # 数据库与备份（不提交）
├── logs/                     # 日志（不提交）
├── scripts/
│   ├── init_db.py
│   ├── import_config.py
│   ├── update_market_data.py
│   ├── calculate_indicators.py
│   ├── run_alerts.py
│   ├── daily_close.py
│   ├── backup_db.py
│   └── phase0/               # Phase 0 验证脚本
├── src/investment_assistant/
│   ├── config.py / logging_setup.py / models.py / timeutil.py / main.py
│   ├── data_sources/         # base / akshare_source / sina
│   ├── market/               # calendar / stocks / quotes / retry / symbols
│   ├── analysis/             # qfq / technical / derived / service
│   ├── alerts/               # rules / engine
│   ├── messaging/            # base / macos / bark / notifier
│   └── storage/              # database / backup
└── tests/                    # 188 项离线测试 + fixtures
```

## 测试

```bash
uv run pytest        # 默认排除 network 标记测试
uv run ruff check .
```

测试使用离线 fixture，不访问网络；真实行情更新需要手动运行 `update`。

## 已知限制

- 大模型分析（Phase 5）和微信（Phase 6）未实现，按计划暂缓。
- 东方财富 push2 曾触发 IP 限流，未作为主数据源。
- 新浪深证成指 / 创业板指日线收盘后可能滞后 1 日；已用快照补当日。
- 上交所列表没有行业字段，`industry` 可能为空。
- MACD / 布林带没有真实行情软件数值抽查；口径已记录，建议验收时用行情软件抽查。
- macOS 通知在专注模式下可能静默；Bark 需要用户安装 App 和 key。
- launchd 模板未安装；安装需要用户确认。
- 数据库没有迁移框架；结构变更需补迁移方案。
- 已初始化 Git（main 分支），首次提交 `0685bbd`；`data/`、`logs/` 不入库。
