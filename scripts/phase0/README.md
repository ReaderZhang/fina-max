# Phase 0 验证脚本

这些脚本只用于 **Phase 0 环境检查与技术验证**，不是业务代码。
它们默认访问网络；`verify_environment.py` 不访问网络。

## 1. 准备验证环境（隔离，不改系统 Python）

```bash
cd /Users/clips/VSCodeProjects/fina-max

uv venv --python 3.12.14 /tmp/fina-max-phase0-venv
uv pip install --python /tmp/fina-max-phase0-venv/bin/python -r scripts/phase0/requirements.txt
```

说明：

- 使用 uv 托管的 CPython 3.12.14，避免依赖 Anaconda base 环境。
- 这个 venv 放在 `/tmp`，重启后可以删除；正式项目环境在 Phase 1 创建。
- `TA-Lib` 是可选的交叉校验工具，Phase 0 的验证不依赖它。

## 2. 运行环境快照（只读，不联网）

```bash
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_environment.py
```

要完整 JSON：

```bash
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_environment.py --json
```

## 3. 运行行情数据接口验证（联网）

```bash
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_akshare.py \
  --json-out scripts/phase0/results/akshare.json
```

说明：

- 默认 **直连**（脚本会清掉 `http_proxy` / `https_proxy`）。本机开着系统代理，
  国内接口直连更稳定；需要走代理时加 `--use-proxy`。
- 默认 **不请求东方财富** 接口。Phase 0 验证时东方财富 push2 触发了 IP 限流，
  反复请求会延长限流时间。需要复现时加 `--include-eastmoney`。
- 加 `--include-base-info` 会额外拉取上交所 / 深交所 / 北交所股票列表。

## 4. 验证 DeepSeek API（需要 Key，联网）

```bash
export DEEPSEEK_API_KEY=sk-你的key
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_deepseek.py
```

或者放在项目根目录 `.env`：

```bash
# .env（权限 600，不要提交 Git）
DEEPSEEK_API_KEY=sk-你的key

chmod 600 .env
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_deepseek.py --env-file .env
```

没有 Key 时脚本以退出码 `2` 结束，并明确输出 `SKIP`，不会伪造成功。

## 5. 验证保底推送（本机通知）

```bash
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_push.py \
  --json-out scripts/phase0/results/push.json
```

脚本会：

1. 用 `osascript` 发送两次通知（普通环境 + 模拟 launchd 的 `env -i` 环境）；
2. 只读查询通知中心数据库，确认系统登记了包含本次 token 的通知；
3. 只读检查是否处于专注模式（专注模式会让横幅静默）。

可选渠道（有凭据才测试，没有就跳过）：

```bash
BARK_KEY=你的bark key \
PUSHPLUS_TOKEN=你的pushplus token \
WECOM_WEBHOOK_URL='https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...' \
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_push.py
```

注意：`WECOM_WEBHOOK_URL` 是企业微信群机器人，只能推送到企业微信群，
**不等于个人微信**；个人微信推送结论见 `WECHAT_FEASIBILITY.md`。

## 6. 结果文件

脚本加 `--json-out` 时会把结果写到 `scripts/phase0/results/`。
该目录是验证产物，不是业务数据。

## 退出码

| 脚本 | 0 | 1 | 2 |
|---|---|---|---|
| verify_environment.py | 成功 | - | - |
| verify_akshare.py | 必需检查全部通过 | 至少一项必需检查失败 | - |
| verify_deepseek.py | API 调用成功 | 调用失败 | 未提供 Key |
| verify_push.py | 至少一个渠道有投递记录 | 没有渠道确认 | - |

## 已知环境限制

- 本机系统代理为 `127.0.0.1:7897`；国内行情接口通过代理也能用，但直连更稳。
- 东方财富 push2 接口在本机 IP 上曾触发限流（官方提示 5–40 分钟恢复）。
- macOS 专注模式开启时，通知会静默，命令成功不等于肉眼可见。
