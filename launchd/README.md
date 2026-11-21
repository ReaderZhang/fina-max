# launchd 任务模板

> 本机已于 2026-11-21 安装到 `~/Library/LaunchAgents/`。以下命令用于重装或其它机器。

两个任务：

| 模板 | 作用 | 调度 |
|---|---|---|
| `com.finamax.intraday.plist` | 盘中预警 | 每 60 秒；脚本自己判断交易时段 |
| `com.finamax.daily.plist` | 收盘任务（更新日线、计算指标、备份） | 周一至周五 16:30 |

**安装需要用户明确确认。** 本目录只提供模板，不会自动安装。

## 安装

```bash
cd /Users/clips/VSCodeProjects/fina-max
ROOT="$(pwd)"
PY="$ROOT/.venv/bin/python"
mkdir -p ~/Library/LaunchAgents

for name in com.finamax.intraday com.finamax.daily; do
  target="$HOME/Library/LaunchAgents/$name.plist"
  sed -e "s|__PROJECT_ROOT__|$ROOT|g" \
      -e "s|__VENV_PYTHON__|$PY|g" \
      -e "s|__HOME__|$HOME|g" \
      "launchd/$name.plist" > "$target"
  plutil -lint "$target"
  launchctl bootstrap "gui/$UID" "$target"
done
```

检查状态：

```bash
launchctl print "gui/$UID/com.finamax.intraday" | head -30
launchctl print "gui/$UID/com.finamax.daily" | head -30
tail -n 50 logs/launchd.intraday.err.log
tail -n 50 logs/launchd.daily.err.log
```

## 卸载

```bash
for name in com.finamax.intraday com.finamax.daily; do
  launchctl bootout "gui/$UID" "$HOME/Library/LaunchAgents/$name.plist" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/$name.plist"
done
```

## 注意

- `launchd` 不读取 `~/.zshrc`。程序通过 `.env` / Keychain 自行加载密钥。
- 系统睡眠时任务不会执行；唤醒后 `launchd` 只会补跑一次。预警脚本会检查行情时间，过期行情不会触发。
- 电源设置修改需要用户批准；本模板不修改 `pmset`。
- 先手动验证脚本：
  ```bash
  uv run python scripts/run_alerts.py --force
  uv run python scripts/daily_close.py --force
  ```
  注意 `run_alerts.py --force` 会真正刷新行情并推送，调试前建议先确认提醒规则和推送渠道。
- 日志位于 `logs/launchd.*.log`。
