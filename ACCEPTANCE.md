# Phase 1–4 数据端验收指南

> 验收日期建议：2026-11-18
> 使用手册：`USAGE.md`
> 范围：Phase 1 项目骨架与存储、Phase 2 行情、Phase 3 指标、Phase 4 自选股/预警/推送。
> Phase 5 AI、Phase 6 微信暂缓；Phase 7/8 未开始。

## 0. 一键检查

```bash
cd /Users/clips/VSCodeProjects/fina-max
uv sync --extra dev
uv run pytest -q
uv run ruff check .
```

预期：

```text
188 passed
All checks passed!
```

## 1. Phase 1：项目与存储

```bash
uv run python scripts/init_db.py
```

预期（关键字段）：

```json
{
  "journal_mode": "wal",
  "busy_timeout_ms": 5000,
  "tables": [
    "adjust_factors", "alert_events", "alert_rules", "api_usage",
    "market_quotes", "news", "research_reports", "stocks",
    "technical_indicators", "watchlists"
  ]
}
```

额外检查：

```bash
# 密钥在 env -i（不加载 shell 配置）下也能读取
tmpdir=$(mktemp -d)
printf 'DEMO_KEY=env-i-ok\n' > "$tmpdir/.env"
chmod 600 "$tmpdir/.env"
env -i HOME="$HOME" PATH="/usr/bin:/bin:/usr/sbin:/sbin" PYTHONPATH=src \
  "$(pwd)/.venv/bin/python" -c \
  "from investment_assistant.config import SecretStore; print(SecretStore('$tmpdir/.env').get('DEMO_KEY'))"
rm -rf "$tmpdir"
# 预期输出 env-i-ok
```

检查清单：

- [x] 虚拟环境可创建，依赖可安装（uv + Python 3.12.14）。
- [x] SQLite 初始化成功，WAL + busy_timeout=5000。
- [x] 可写入/读取测试数据，唯一键去重（pytest 覆盖）。
- [x] 日志按日期轮转（pytest 覆盖，日志在 `logs/`）。
- [x] 代码中无硬编码 API Key（pytest 扫描源码）。
- [x] `env -i` 可读取 `.env` 密钥。
- [x] 代码规范化覆盖 `600519` / `sh600519` / `600519.SH` / `430047.BJ` 等。

## 2. Phase 2：行情与主要指数

```bash
# 更新自选股 + 主要指数（联网）
uv run investment-assistant update

# 查询
uv run investment-assistant query 600519
uv run investment-assistant query 上证指数
uv run investment-assistant history 600519 --days 5
```

预期：能看到股票/指数名称、行情时间、收盘价、涨跌幅、成交量/额、来源、采集时间、是否收盘数据。
执行 `update` 后重复执行一次，`market_quotes` 行数不应重复增长（唯一键更新）。

检查清单：

- [x] 能获取个股日线与复权因子（600519：约 665 个交易日 + 33 个因子）。
- [x] 能获取主要指数行情（上证/深成/创业板/沪深 300）。
- [x] 交易日历判断正确（节假日/周末样本测试）。
- [x] 数据写入 SQLite，重复采集不重复插入。
- [x] 能查询历史行情。
- [x] 异常数据识别与清洗（pytest 覆盖）。
- [x] 行情时间、来源、是否收盘数据完整。
- [x] 离线 fixture 测试通过。

## 3. Phase 3：技术指标与个股分析

```bash
uv run investment-assistant analyze 600519
uv run investment-assistant indicators 600519
```

预期输出包含：行情时间、指标计算时间、趋势、均线、MACD、RSI、成交量、波动率、
支撑/压力（含依据）、风险、数据来源。

检查清单：

- [x] MA / MACD / RSI / 布林带 / ATR / OBV / ADX 可独立计算。
- [x] 与 TA-Lib 对两只真实样本逐值校验：MA / RSI / ATR / ADX / OBV（容差 1e-8）。
- [x] MACD 柱 = 2 × (DIF − DEA)，EMA 采用通达信式递归（首值种子）。
- [x] 布林带采用样本标准差（ddof=1，对应通达信 STD）。
- [x] 历史不足时返回空值/数据不足，不伪造指标。
- [x] 输出包含行情时间和指标计算时间。
- [x] 可通过命令查询（`analyze` / `indicators`）。
- [ ] **待用户抽查**：用你自己的行情软件对照 MACD / 布林带数值（口径已记录）。
- [x] pytest 通过。

说明：TA-Lib 的 BBANDS 用总体标准差，和本项目的样本标准差口径不同，因此布林带
没有直接用 TA-Lib 对照；MACD 的 EMA 种子口径也与 TA-Lib 不同。两者都已用公式测试，
但“行情软件数值抽查”需要你完成。

## 4. Phase 4：自选股 / 预警 / 推送 / 定时任务

```bash
# 自选股与提醒
uv run investment-assistant watchlist list
uv run investment-assistant alerts list

# 手动创建一条提醒（不会立刻推送）
uv run investment-assistant alerts add 600519 price_above --price 1500 --cooldown 60

# 盘中脚本：非交易时段应直接退出（当前晚间运行会看到 skipped）
uv run python scripts/run_alerts.py

# 收盘任务（--force 可在非交易日调试；会真实更新行情并备份）
uv run python scripts/daily_close.py --force

# 手动备份
uv run python scripts/backup_db.py
ls -lt data/backups | head
```

检查清单：

- [x] 自选股可增删查。
- [x] 提醒规则可创建、修改（启停）、删除。
- [x] 9 种规则每种都有测试。
- [x] 穿越规则只在状态变化时触发（测试）。
- [x] 冷却机制，避免重复刷屏（测试）。
- [x] 规则和 `last_state` 持久化在 SQLite（重启可恢复，测试）。
- [x] 行情过期不触发（测试）。
- [x] 非交易时段脚本直接退出（实测：晚间运行输出 `skipped: 非交易时段`）。
- [x] 推送失败记录为 `failed`，可重试（测试）。
- [x] 数据库在线备份与恢复（测试）。
- [x] launchd 已安装并加载；`intraday` RunAtLoad 实测非交易时段退出，`daily` kickstart 实测非交易日跳过。
- [x] macOS 通知已发送并登记到通知中心；横幅是否可见取决于脚本编辑器通知权限/专注模式，需你目视确认。
- [ ] **待用户确认**：睡眠唤醒后的补跑行为（代码有行情过期保护，但没有做真实睡眠测试）。

### 推送渠道自测

```bash
# 发送一条 macOS 测试通知
uv run investment-assistant notify-test --sound Glass

# 发送并检查通知中心记录 / 专注模式
uv run python scripts/test_notification.py --sound Glass
```

如果命令成功但看不到横幅：

1. 系统设置 → 通知 → **脚本编辑器（Script Editor）** → 允许通知；
2. 关闭专注模式，或在专注模式里允许脚本编辑器；
3. 再运行一次 `notify-test`。

`presented=0` 常见于专注模式静默；诊断脚本会打印 `focus_assertions`。

Bark（可选）：

```bash
# 1) .env 中设置 BARK_KEY=...
# 2) config/settings.yaml: messaging.channels: [macos, bark]
uv run python - <<'PY'
from investment_assistant.config import load_environment, load_settings
from investment_assistant.messaging.notifier import build_notifier
load_environment()
print(build_notifier(load_settings()).send("投资助理验收", "Bark 测试"))
PY
```

### launchd（已安装）

已于 2026-11-21 安装到 `~/Library/LaunchAgents/` 并加载。重装/卸载命令见 `launchd/README.md`。
手动验证：

```bash
uv run python scripts/run_alerts.py --force
uv run python scripts/daily_close.py --force
```

## 5. 未完成 / 暂缓

- Phase 5 AI：未实现；DeepSeek 实际 API 调用仍未验证（本机无 Key）。
- Phase 6 微信：未实现；推送/双向结论见 `WECHAT_FEASIBILITY.md`。
- Phase 7/8：未开始。
- 东方财富接口未纳入主源（曾限流）。
- 上交所行业字段缺失（`industry` 可能为空）。
- 腾讯快照已作为新浪失败时的回退；腾讯指数日线未接入自动回退。
- 没有数据库迁移框架。
- 已初始化 Git（main 分支，首次提交 `0685bbd`）。
- 电源睡眠设置未修改（修改需用户批准）。

## 6. 建议验收顺序

1. 跑第 0 节：pytest 188 项 + ruff。
2. 跑第 1 节：数据库 init、env -i 密钥。
3. 跑第 2 节：update + query + history。
4. 跑第 3 节：analyze + indicators；用行情软件抽查 MACD/布林带。
5. 跑第 4 节：watchlist/alerts、run_alerts 非交易退出、backup、daily_close --force。
6. 确认 launchd 已安装并观察日志；不需要时按 `launchd/README.md` 卸载。
7. 如果都通过，回复验收结论。

## 7. 验收回复格式

因为 Phase 1–4 是按你的要求批量完成的，可以用：

```text
Phase 1–4 数据端验收通过；Phase 5 暂缓
```

如果只想先验收其中某个阶段，也可以分别回复，例如：

```text
Phase 2 验收通过，进入 Phase 3
```

在收到明确验收结论前，我不会开始 Phase 5；launchd 已安装，可随时卸载。
