# 使用手册（Phase 1–4 数据端）

当前没有 GUI、没有 AI 对话、没有微信/QQ。使用方式：

```text
终端命令（手动查询/分析/管理）
      +
launchd（盘中每 60 秒检查提醒、工作日 16:30 收盘任务）
      +
macOS 系统通知（默认推送渠道）
```

## 0. 打开终端

```bash
cd /Users/clips/VSCodeProjects/fina-max
```

如果换了新机器或删了 `.venv`：

```bash
uv sync --extra dev
uv run python scripts/init_db.py
```

## 1. 每天怎么用

### 收盘后：更新数据

```bash
uv run investment-assistant update
```

- 更新自选股 + 主要指数日线；
- 自动处理复权因子、去重、当日快照补丁。
- 非交易日也可以跑，会取最近一个交易日。

### 查看行情

```bash
uv run investment-assistant query 600519
uv run investment-assistant query 上证指数
uv run investment-assistant history 600519 --days 10
```

### 技术分析

```bash
uv run investment-assistant analyze 600519
uv run investment-assistant analyze 000001
```

输出包含：行情时间、指标计算时间、趋势、均线、MACD、RSI、成交量、波动率、
支撑/压力（含依据）、风险、数据来源。

只想要指标数值：

```bash
uv run investment-assistant indicators 600519
```

### 查看自选股

```bash
uv run investment-assistant watchlist list
```

### 查看已触发的提醒

```bash
uv run investment-assistant alerts events
uv run investment-assistant alerts events --limit 50
```

## 2. 自选股管理

```bash
# 添加（代码会自动规范化，600519 -> 600519.SH）
uv run investment-assistant watchlist add 600519 --note "白酒"

# 添加后拉一次行情
uv run investment-assistant update 600519

# 删除
uv run investment-assistant watchlist remove 600519

# 查看
uv run investment-assistant watchlist list
```

说明：`config/watchlist.yaml` 只在第一次导入时使用；之后以数据库为准。

## 3. 提醒规则

### 创建

```bash
# 价格高于 1500 时提醒（穿越触发）
uv run investment-assistant alerts add 600519 price_above --price 1500 --cooldown 60

# 价格低于 1400 时提醒
uv run investment-assistant alerts add 600519 price_below --price 1400

# 涨幅达到 3% 时提醒（条件触发，受冷却限制）
uv run investment-assistant alerts add 600519 pct_up --percent 3 --cooldown 60

# 跌破 MA20 时提醒
uv run investment-assistant alerts add 600519 cross_below_ma --period 20

# 成交量达到 20 日均量的 2 倍（盘中按已交易时长折算）
uv run investment-assistant alerts add 600519 volume_spike --multiplier 2 --window 20

# RSI 高于 70 / 低于 30
uv run investment-assistant alerts add 600519 rsi_above --threshold 70
uv run investment-assistant alerts add 600519 rsi_below --threshold 30
```

### 管理

```bash
uv run investment-assistant alerts list
uv run investment-assistant alerts list --symbol 600519
uv run investment-assistant alerts disable 1
uv run investment-assistant alerts enable 1
uv run investment-assistant alerts delete 1
```

### 触发逻辑

- **穿越触发**（price_above/below、MA、RSI）：从“不满足”变“满足”时触发一次；
  第一次观察只记录状态，不触发。
- **条件触发**（pct_up/down、volume_spike）：满足即触发，受 `--cooldown` 限制。
- 行情时间超过 `alerts.stale_quote_minutes`（默认 10 分钟）不触发。
- 非交易时段不执行盘中判断。

## 4. 通知（macOS）

默认渠道就是 macOS 通知。测试：

```bash
uv run investment-assistant notify-test --sound Glass
uv run python scripts/test_notification.py --sound Glass
```

如果命令成功但看不到横幅：

1. 系统设置 → 通知 → **脚本编辑器（Script Editor）** → 允许通知，样式选“横幅”或“提醒”；
2. 关闭专注模式，或在专注模式里允许“脚本编辑器”；
3. 再运行 `notify-test`。

诊断脚本会读取通知中心记录并打印专注模式断言。`presented=0` 常见于专注模式静默。

## 5. 自动任务（launchd）

已经安装并加载，不需要手动启动。检查：

```bash
launchctl list | grep finamax
```

| 任务 | 时间 | 作用 |
|---|---|---|
| `com.finamax.intraday` | 每 60 秒 | 刷新自选股快照、判断提醒、推送 |
| `com.finamax.daily` | 工作日 16:30 | 更新日线、计算指标、备份数据库 |

日志：

```bash
tail -f logs/launchd.intraday.out.log
tail -f logs/launchd.daily.out.log
```

手动触发一次：

```bash
launchctl kickstart -k "gui/$UID/com.finamax.intraday"
launchctl kickstart -k "gui/$UID/com.finamax.daily"
```

停止 / 重新加载：

```bash
# 停止
for name in com.finamax.intraday com.finamax.daily; do
  launchctl bootout "gui/$UID" "$HOME/Library/LaunchAgents/$name.plist" 2>/dev/null || true
done

# 重新加载
for name in com.finamax.intraday com.finamax.daily; do
  launchctl bootstrap "gui/$UID" "$HOME/Library/LaunchAgents/$name.plist"
done
```

注意：Mac 睡眠/合盖时 launchd 不执行；唤醒后只补跑一次，代码会用行情过期保护避免误报。

## 6. 手动跑一次任务

```bash
# 盘中检查（非交易时段直接退出）
uv run python scripts/run_alerts.py

# 收盘任务（非交易日跳过；--force 可调试）
uv run python scripts/daily_close.py

# 备份
uv run python scripts/backup_db.py
```

## 7. 数据与备份

```text
数据库：data/investment_assistant.db
备份：  data/backups/
日志：  logs/
配置：  config/settings.yaml
```

- 数据库开启 WAL，`busy_timeout=5000`。
- 备份使用 SQLite 在线备份 API，默认保留 7 份。
- `data/`、`logs/`、`.env` 不提交 Git。

## 8. 常见问题

**查询说没有行情？**

```bash
uv run investment-assistant update 600519
```

**分析说缺少复权因子？**

先更新行情；复权因子随日线一起拉取。

**提醒没有触发？**

- 行情是否过期（默认 10 分钟）？
- 是否在交易时段？
- 穿越规则第一次只记录状态，不触发。
- 是否在冷却期？
- 看 `alerts events` 和 `logs/launchd.intraday.out.log`。

**通知看不到？**

按第 4 节开启脚本编辑器通知并关闭专注模式。

**想改配置？**

编辑 `config/settings.yaml`，然后重启 launchd 任务。

## 9. 当前限制

- 没有 AI 分析（Phase 5 未开始，需要 DeepSeek Key）。
- 没有微信/QQ 推送（Phase 6 未开始；QQ 邮箱是后续建议）。
- 没有 GUI。
- 指标按需计算，不落库。
- MACD/布林带口径已记录，但未用真实行情软件数值抽查。
- 东方财富不是主源；腾讯快照是新浪失败时的回退。
