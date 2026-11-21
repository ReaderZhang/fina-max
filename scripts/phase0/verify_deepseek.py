#!/usr/bin/env python3
"""Phase 0 DeepSeek API 连通性验证。

优先级：命令行参数 --api-key > 环境变量 DEEPSEEK_API_KEY > 项目根目录 .env。
没有 API Key 时以退出码 2 结束，不会伪造成功结果。

用法：
    export DEEPSEEK_API_KEY=sk-...
    python scripts/phase0/verify_deepseek.py

    # 或者把 Key 写进 .env（Phase 1 会正式处理密钥加载，这里只做最小读取）
    python scripts/phase0/verify_deepseek.py --env-file .env

注意：
- 默认直连 api.deepseek.com；加 --use-proxy 使用环境代理。
- 本脚本只做一次极小的 chat 调用，费用可忽略（max_tokens=32）。
- 模型与价格来自官方文档 2026-11 核实：
  https://api-docs.deepseek.com/zh-cn/quick_start/pricing
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TZ = ZoneInfo("Asia/Shanghai")
API_BASE = "https://api.deepseek.com"
MODEL = "deepseek-flash"

# 人民币 / 百万 tokens，2026-11-14 官方文档核实。
# 高峰：北京时间周一至周五 09:00-12:00、14:00-18:00（中国法定节假日除外）。
PRICES_CNY_PER_MILLION = {
    "deepseek-flash": {
        "cache_hit": {"peak": 0.04, "off_peak": 0.02},
        "cache_miss": {"peak": 2.0, "off_peak": 1.0},
        "output": {"peak": 8.0, "off_peak": 4.0},
    },
    "deepseek-v4-pro": {
        "cache_hit": {"peak": 0.30, "off_peak": 0.15},
        "cache_miss": {"peak": 9.0, "off_peak": 4.5},
        "output": {"peak": 27.0, "off_peak": 13.5},
    },
}


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def is_peak_now(now: datetime) -> bool:
    if now.weekday() >= 5:
        return False
    minutes = now.hour * 60 + now.minute
    return (9 * 60 <= minutes < 12 * 60) or (14 * 60 <= minutes < 18 * 60)


def estimate_cost(model: str, usage: dict, peak: bool) -> float:
    prices = PRICES_CNY_PER_MILLION[model]
    hit = usage.get("prompt_cache_hit_tokens") or 0
    miss = usage.get("prompt_cache_miss_tokens")
    if miss is None:
        miss = max((usage.get("prompt_tokens") or 0) - hit, 0)
    output = usage.get("completion_tokens") or 0
    period = "peak" if peak else "off_peak"
    return (
        hit / 1_000_000 * prices["cache_hit"][period]
        + miss / 1_000_000 * prices["cache_miss"][period]
        + output / 1_000_000 * prices["output"][period]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 0 DeepSeek API 验证")
    parser.add_argument("--api-key", default=None, help="显式传入 API Key（不推荐，优先用环境变量）")
    parser.add_argument("--env-file", type=Path, default=PROJECT_ROOT / ".env")
    parser.add_argument("--use-proxy", action="store_true")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args()

    if not args.use_proxy:
        for key in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            os.environ.pop(key, None)
        os.environ["NO_PROXY"] = "*"

    env_values = load_env_file(args.env_file)
    api_key = (
        args.api_key
        or os.environ.get("DEEPSEEK_API_KEY")
        or env_values.get("DEEPSEEK_API_KEY")
        or ""
    ).strip()

    if not api_key:
        print("SKIP：未找到 DEEPSEEK_API_KEY（环境变量和 .env 都没有）。")
        print("      设置方法见 scripts/phase0/README.md；本项在 Phase 0 记录为“未验证”。")
        return 2

    now = datetime.now(TZ)
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "你是连通性测试，只回复 OK。"},
            {"role": "user", "content": "ping"},
        ],
        "max_tokens": 32,
        "temperature": 0,
        "stream": False,
    }
    request = urllib.request.Request(
        f"{API_BASE}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            status = response.status
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read()
    except Exception as exc:
        print(f"FAIL：请求异常 {type(exc).__name__}: {exc}")
        return 1

    elapsed = time.perf_counter() - started
    body_text = raw.decode("utf-8", errors="replace")
    print(f"HTTP {status}，耗时 {elapsed:.2f}s")
    print(f"时间：{now.isoformat(timespec='seconds')}")
    print(f"时段：{'高峰' if is_peak_now(now) else '空闲'}")

    if status != 200:
        print("响应：", body_text[:800])
        return 1

    try:
        body = json.loads(body_text)
    except json.JSONDecodeError:
        print("FAIL：响应不是 JSON")
        print(body_text[:800])
        return 1

    usage = body.get("usage") or {}
    message = (body.get("choices") or [{}])[0].get("message") or {}
    content = message.get("content")
    cost = estimate_cost(MODEL, usage, is_peak_now(now))

    print("模型：", body.get("model"))
    print("usage：", json.dumps(usage, ensure_ascii=False))
    print("content：", (content or "").strip()[:200] or "（空）")
    print(f"预估费用：¥{cost:.6f}")
    print("OK：DeepSeek API 调用成功。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
