# Phase 0 环境检查报告（ENVIRONMENT）

> 采集时间：2026-11-18 17:57–18:00（Asia/Shanghai）
> 采集方式：只读命令 + `scripts/phase0/verify_environment.py`
> 本阶段未修改系统电源、网络、安全设置，未向系统 Python 安装任何包。

## 一、结论摘要

| 项目 | 结果 |
|---|---|
| 机型 / 芯片 | MacBook Air（Mac15,12）/ Apple M3 / arm64 |
| 系统 | macOS 27.0（Build 26A428），Darwin 27.0.0 |
| 内存 | 24.0 GB |
| 磁盘可用 | 165.3 GiB（卷容量 460.4 GiB，已用 295.2 GiB） |
| Python | 系统 PATH 为 Anaconda 3.12.7；项目验证使用 uv 托管的 3.12.14 |
| uv | 0.12.7，可用 |
| Node.js | v22.22.3（本项目 MVP 不需要） |
| 行情接口 | 新浪 / 腾讯可用；东方财富 push2 触发 IP 限流 |
| 指标库 | TA-Lib 0.8.3 可用（仅建议做交叉校验）；pandas-ta 为 beta，不采用 |
| DeepSeek | 文档已核实；本机无 API Key，实际调用**未验证** |
| 保底推送 | macOS 通知命令成功且通知中心已登记；显示效果待目视确认 |
| 微信 | 推送有条件可行；双向对话需要公网回调，不建议放进 MVP |

## 二、硬件与操作系统

| 项目 | 值 |
|---|---|
| 机型标识 | Mac15,12 |
| 芯片 | Apple M3（arm64） |
| 内存 | 24.0 GB |
| 系统版本 | macOS 27.0（Build 26A428） |
| 内核 | Darwin 27.0.0 |
| 时区 | Asia/Shanghai（+08:00） |
| 磁盘 | 460.4 GiB 总量，165.3 GiB 可用（35.9%） |

**与 PRD 的差异（需报告，不改文档）**：`PRD.md` 头部写的是“部署设备：MacBook Air M3 / 24GB / 512GB、操作系统：macOS 26”。
实际设备为 M3 / 24GB，但系统是 **macOS 27.0**。这属于文档与现状不一致，建议用户确认后更新 PRD 描述。

## 三、开发工具与 Python 环境

| 工具 | 版本 / 路径 | 说明 |
|---|---|---|
| Python（PATH 第一个） | 3.12.7，`/opt/anaconda3/bin/python3` | Anaconda base 环境，**不建议**作为项目运行时 |
| Python（uv 托管） | 3.12.14，`~/.local/share/uv/python/...` | Phase 0 验证环境使用此版本 |
| Python（其他） | 3.13.0（`/Library/Frameworks/...`）、3.9.6（`/usr/bin/python3`） | 不使用 |
| uv | 0.12.7，`~/.local/bin/uv` | 可创建 venv、安装依赖 |
| Node.js | v22.22.3（nvm） | 存在；MVP 不需要 |
| npm | 10.9.8 | 存在；pnpm 未安装 |
| Homebrew | 6.0.17 | 存在 |
| git | 2.54.0（Apple Git-157） | 项目目录目前不是 Git 仓库 |
| ruff | 0.16.6 | 存在，可用于 Phase 1 代码检查 |
| Docker | 已安装 | 本项目不使用（PRD 明确首期不引入 Docker） |
| OpenClaw | 未安装 | 符合 PRD 要求 |
| Ollama | 未安装 | 符合 PRD 要求 |

Phase 0 的验证环境是隔离的临时 venv：

```bash
uv venv --python 3.12.14 /tmp/fina-max-phase0-venv
uv pip install --python /tmp/fina-max-phase0-venv/bin/python -r scripts/phase0/requirements.txt
```

安装的验证依赖：`akshare==1.20.42`、`pandas==2.3.3`、`numpy==2.2.6`（以及 akshare 的传递依赖）。

## 四、电源与睡眠设置（只读）

| 项目 | AC 电源 | 电池 |
|---|---|---|
| 系统睡眠 | 1 分钟 | 1 分钟 |
| 显示器睡眠 | 20 分钟 | 90 分钟 |
| 休眠模式 | 3 | 3 |
| Power Nap | 1 | 1 |
| 唤醒供网络访问（womp） | 1 | 0 |

- `SleepDisabled = 0`：系统睡眠没有被禁用。
- 采样时电池 85%，已接电源，显示“not charging”。
- 采样时睡眠被 `NeteaseMusic`、`powerd`、`sharingd` 临时阻止，但这是应用级断言，不是配置。

**影响**：默认情况下 Mac 很快进入睡眠，`launchd` 定时任务在睡眠期间不会执行。Phase 4 需要用户批准后才能调整电源设置（或使用 `caffeinate` / 接电源 + 外接显示器）。本阶段未做任何修改。

## 五、网络与代理

| 项目 | 值 |
|---|---|
| 系统代理 | HTTP / HTTPS / SOCKS 均指向 `127.0.0.1:7897` |
| 环境变量 | `http_proxy`、`https_proxy` 已设置；`NO_PROXY` 包含 localhost / 127.0.0.1 |
| 代理例外 | `127.0.0.1`、`192.168.0.0/16`、`10.0.0.0/8`、`172.16.0.0/12`、`*.local` 等 |
| 国内行情接口 | 新浪、腾讯直连可用；通过代理也可用，但直连更稳 |
| 东方财富 | push2 接口在验证过程中触发 IP 限流（见第七节） |
| DeepSeek | `api.deepseek.com` 可达；无 Key 时返回 401 |

**结论**：程序不应假设代理一定存在，也不应强制走代理。Phase 2 的数据源层默认对国内接口直连（`NO_PROXY=*` / 不读取系统代理），并保留配置开关；DeepSeek 调用可直连，必要时再走代理。

## 六、行情数据接口验证（2026-11-18 17:58–18:03）

运行命令：

```bash
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_akshare.py \
  --json-out scripts/phase0/results/akshare.json
```

结果：**7 项必需检查全部通过**。

| 检查 | 结果 | 关键数据 |
|---|---|---|
| 个股历史日线（新浪，不复权） | 通过 | 600519，938 个交易日，2023-01-03 → 2026-11-18，0.68 s |
| 复权因子与 qfq/hfq 重建 | 通过 | 因子各 33 行（仅分红日）；重建最大误差 0.005 元 |
| 主要指数日线（新浪 + 腾讯双源） | 通过 | 4 个指数均有最新交易日数据；深证成指、创业板指的新浪日线滞后 1 日，腾讯为最新 |
| 交易日历与节假日样本 | 通过 | 8,797 个交易日，1990-12-19 → 2026-12-31 |
| 最近交易日 | 通过 | 2026-11-18 |
| 新浪最新行情（批量 10 只） | 通过 | 单次请求 0.10–0.17 s；多次采样中位数 0.10–0.13 s，最大 1.28 s（偶发） |
| 腾讯最新行情（备用源） | 通过 | 3 只，0.145 s |

### 6.1 复权因子的处理口径（已验证）

- 新浪的 `qfq-factor` / `hfq-factor` **只在分红除权日返回一行**，不是逐日序列。
- 因子必须从请求窗口**之前**的历史取，再用 `merge_asof(direction="backward")` 向后填充；
  如果只取窗口内的因子，窗口前段会全部缺失。
- 已验证：
  - 前复权：`qfq_close = raw_close / qfq_factor`，最大误差 0.005 元；
  - 后复权：`hfq_close = raw_close * hfq_factor`，最大误差 0.005 元；
  - 最新交易日的 qfq 价格等于原始价格（最新因子为 1.0）。

这解释了 PRD 的复权策略：数据库存不复权原始价格 + 复权因子，指标按需生成前复权序列，是可行的。

### 6.2 指数数据的新鲜度问题（重要发现）

2026-11-18 收盘后（17:58）：

| 指数 | 新浪日线最后日期 | 腾讯日线最后日期 | 结论 |
|---|---|---|---|
| 上证指数 | 2026-11-18 | 2026-11-18 | 两源一致 |
| 深证成指 | **2026-11-17（滞后）** | 2026-11-18 | 需用腾讯或用新浪现货补当日 |
| 创业板指 | **2026-11-17（滞后）** | 2026-11-18 | 同上 |
| 沪深 300 | 2026-11-18 | 2026-11-18 | 两源一致 |

- 腾讯指数日线虽新，但一次拉 4 个指数耗时约 37–44 s（按年份分片请求），不适合每天全量拉取。
- 建议 Phase 2 实现：新浪日线做历史，新浪指数现货补当日，收盘后用腾讯/东财做最终校验；**必须校验 `last_date == 最近交易日`**，不能默认“拉到就算完成”。
- 已写入 `TECHNICAL_DECISIONS.md` 的 TD-05。

### 6.3 单只股票最新行情与轮询

- 新浪 `hq.sinajs.cn/list=...` 支持**一次请求多只**，10 只批量返回约 0.1–0.2 s。
- 30 次、每秒 1 次的连续测试（2026-11-14）全部成功，未触发封禁。
- 建议：盘中默认 **60 秒一次**，一次请求覆盖整个自选股列表；最低不低于 30 秒；不使用全市场快照做高频轮询。
- 腾讯 `qt.gtimg.cn` 可作为备用源，延迟略高（中位数约 0.15 s）。

### 6.4 东方财富接口

- 2026-11-14 验证时，`push2his.eastmoney.com` / `push2.eastmoney.com` 返回空响应，AKShare 1.20.42 抛出
  `Push2RateLimitError`，官方提示为“当前 IP 被临时限流，首次约 5 分钟恢复，反复触发可能需要 40 分钟以上”。
- 触发原因：短时间内多次请求了东财日线、指数、单只快照接口。
- 本报告不再重试东财，避免延长限流；Phase 2 不把东财作为主数据源，只作为备用，并加限流退避。
- 已知影响：`stock_bid_ask_em`、`stock_zh_a_hist`、`index_zh_a_hist` 在本机当前不可用（临时）。

### 6.5 基础信息接口（2026-11-14 验证）

| 接口 | 行数 | 说明 |
|---|---|---|
| 上交所主板 A 股列表 | 1,700 | 有代码 / 简称 / 全称 / 上市日期，**无行业字段** |
| 深交所 A 股列表 | 2,905 | 有板块、代码、简称、上市日期、总股本、流通股本、所属行业 |
| 北交所列表 | 355 | 有行业、地区、报告日期 |
| 全部 A 股代码名称 | 5,579 | 代码 + 名称 |

- 股票名称、代码、板块可以由交易所官方列表获得，不依赖东财。
- 上交所行业字段缺失，是 Phase 2 的一个待补项（可用巨潮 / 申万 / 东财行业接口，需另行验证）。
- 接口调用较慢（全量代码名称约 17 s），应在 Phase 2 做缓存 / 增量更新。

## 七、指标库验证

| 库 | 版本 / 状态 | 验证结果 | 结论 |
|---|---|---|---|
| pandas-ta | 0.4.71b0（2025-09-14 发布，beta） | 在 Python 3.12.14 + pandas 2.3.3 + numpy 2.2.6 下可导入，RSI / MACD 可计算 | **不采用**：beta、要求 pandas >= 2.3.2、版本迭代不稳定 |
| TA-Lib | 0.8.3（2026-10-28 发布） | macOS arm64 wheel 安装成功，RSI 计算通过 | 仅作为 Phase 3 的**测试交叉校验**，不作为运行时依赖 |
| Anaconda 自带环境 | numpy 1.26.4 / pandas 2.2.2 | 与 pandas-ta 要求的 pandas >= 2.3.2 冲突 | 进一步说明必须使用项目 venv |

PRD 的选型是“自实现为主，用 TA-Lib 或行情软件数值交叉校验”，本阶段验证支持这个路线。
Phase 3 需要自行实现 MA / MACD / RSI / 布林带 / ATR / OBV / ADX，并用 TA-Lib + 行情软件样本对照。

## 八、DeepSeek 核实结果

来源（2026-11-14 抓取）：

- 模型与价格：<https://api-docs.deepseek.com/zh-cn/quick_start/pricing>
- 限速与并发：<https://api-docs.deepseek.com/zh-cn/quick_start/rate_limit>

### 8.1 模型

| 项目 | Flash | Pro |
|---|---|---|
| 官方模型 ID | `deepseek-flash` | `deepseek-v4-pro` |
| 模型版本 | DeepSeek-V4.1-Flash-1017 | DeepSeek-V4-Pro-0813 |
| 上下文 | 1M | 1M |
| 最大输出 | 384K | 384K |
| 思考模式 | 支持，默认开启 | 支持，默认开启 |
| JSON 输出 | 支持 | 支持 |
| Function Calling / Tool Calls | 支持 | 支持 |
| 并发限制 | 2,500 | 500 |

注意：`deepseek-v4-flash` 等旧名称仍可调用，但对应模型已下线，会自动转到 V4.1 Flash 并按 Flash 计费。

### 8.2 价格（人民币 / 百万 tokens）

| 时段 | Flash 缓存命中 | Flash 缓存未命中 | Flash 输出 | Pro 缓存命中 | Pro 缓存未命中 | Pro 输出 |
|---|---:|---:|---:|---:|---:|---:|
| 空闲时段 | 0.02 元 | 1 元 | 4 元 | 0.15 元 | 4.5 元 | 13.5 元 |
| 高峰时段 | 0.04 元 | 2 元 | 8 元 | 0.30 元 | 9 元 | 27 元 |

- 高峰时段：北京时间周一至周五 09:00–12:00、14:00–18:00，**不含中国法定节假日**；
  其余时间（含周末、节假日）为空闲时段，价格为高峰的一半。
- 官方英文页同时给出美元价格（Flash 缓存命中 0.003/0.006 美元、未命中 0.15/0.3 美元、输出 0.6/1.2 美元；
  Pro 对应 0.022/0.044、0.66/1.32、1.98/3.96 美元）。
- 以空闲时段 Flash 输出 ¥4/百万 tokens 估算，PRD 的 Flash 月预算 ¥40 约对应 1,000 万输出 tokens（不含输入）。

### 8.3 调用验证

- 2026-11-14：用无效 Key 请求 `POST https://api.deepseek.com/chat/completions`，返回 **HTTP 401**，
  错误类型 `authentication_error`，说明网络可达、接口正常。
- 2026-11-18：本机环境变量、`.env`、Keychain 中均无 DeepSeek Key，
  `scripts/phase0/verify_deepseek.py` 以退出码 2 明确返回 `SKIP`。
- **结论：DeepSeek API 的实际成功调用尚未验证**，原因是没有 API Key。这是 Phase 0 唯一未闭环的验证项之一。

补做方法：

```bash
export DEEPSEEK_API_KEY=sk-...
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_deepseek.py
```

## 九、保底推送渠道验证

运行命令：

```bash
/tmp/fina-max-phase0-venv/bin/python scripts/phase0/verify_push.py \
  --json-out scripts/phase0/results/push.json
```

结果：

| 项目 | 结果 |
|---|---|
| `osascript` 普通环境发送通知 | 成功，退出码 0 |
| `env -i` 模拟 launchd 环境发送通知 | 成功，退出码 0 |
| 通知中心数据库登记 | 成功，找到包含本次 token 的记录（最新一次 rec_id 13409） |
| 通知显示（presented） | 记录为 `presented=0`，且检测到专注模式断言，**未目视确认** |
| Bark | 未测试，未设置 `BARK_KEY` |
| PushPlus | 未测试，未设置 `PUSHPLUS_TOKEN` |
| 企业微信群机器人 | 未测试，未设置 `WECOM_WEBHOOK_URL` |

- 当前系统存在专注模式断言（`com.apple.donotdisturb.mode.default`，schedule 类型），
  专注模式会让通知静默；因此“命令成功 + 通知中心登记”可以证明通道通，但不能证明肉眼可见。
- 这不是一个可靠的跨设备保底渠道：它只在本机可见，且受专注模式、通知权限、锁屏影响。
- 建议 Phase 4 采用 **macOS 通知（本机）+ Bark（iPhone，免费，HTTP API，无需公网和白名单）**；
  Bark 需要用户安装 App 并提供 key，属于用户操作，Phase 0 不安装。
- 微信推送的可行性单独见 `WECHAT_FEASIBILITY.md`。

## 十、微信可行性（摘要）

| 需求 | 结论 |
|---|---|
| 个人微信推送 | 可行，但有条件：企业微信自建应用 + 微信插件 + 企业可信 IP；或第三方 PushPlus（需实名，200 次/日）；或认证服务号 |
| 个人微信双向对话 | 需要公网回调，本地 Mac 要隧道 / VPS；企业微信自建应用回调只接收“发给应用的消息”，微信插件回复是否回调未确认；不建议作为 MVP |
| 首期建议 | CLI 双向为主；保底用 macOS 通知 / Bark；微信留到 Phase 6 独立验收 |

详见 `WECHAT_FEASIBILITY.md`。

## 十一、已知限制与未验证项

1. **DeepSeek 实际调用未验证**：没有 API Key；只验证了 401 鉴权错误和官方文档。
2. **东方财富接口被临时限流**：2026-11-14 触发，未继续重试；Phase 2 不作为主源。
3. **指数日线新鲜度不齐**：新浪对深证成指 / 创业板指滞后 1 日；Phase 2 必须校验并回退。
4. **上交所行业字段缺失**：基础信息接口不提供行业，Phase 2 需补数据源。
5. **macOS 通知显示未确认**：专注模式开启，`presented=0`；需用户关闭专注模式后目视确认，或改用 Bark。
6. **macOS 版本与 PRD 不一致**：实际 27.0，PRD 写 26；建议用户确认后更新 PRD。
7. **Node.js 存在但不需要**：MVP 不依赖 Node；微信方案也不采用需要 Node 的非官方机器人框架。
8. **项目还不是 Git 仓库**：Phase 1 创建项目骨架时再初始化。
9. **没有做全市场高频采集验证**：Phase 0 只验证单只 / 小批量，符合 PRD“初期先使用少量测试股票”的要求。

## 十二、本阶段未做的事

- 未安装 OpenClaw、Ollama、Redis、PostgreSQL。
- 未修改系统电源、睡眠、网络代理、安全设置。
- 未安装任何软件到系统 Python / Anaconda；只在 `/tmp` 创建了临时 venv。
- 未创建业务模块、数据库、launchd 任务。
- 未接入券商，未产生任何交易能力。
