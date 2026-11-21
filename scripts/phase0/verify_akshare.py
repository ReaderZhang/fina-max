#!/usr/bin/env python3
"""Phase 0 数据接口验证：AKShare / 新浪 / 腾讯行情。

默认访问网络（需要联网）。东方财富接口在 Phase 0 验证时触发了 IP 限流，
因此默认不请求，只有显式加 --include-eastmoney 才测试。

用法：
    python scripts/phase0/verify_akshare.py
    python scripts/phase0/verify_akshare.py --include-eastmoney --include-base-info
    python scripts/phase0/verify_akshare.py --json-out scripts/phase0/results/akshare.json

说明：
- 默认直连（去掉 http_proxy / https_proxy），因为国内数据接口通过系统代理
  容易受代理稳定性和出口 IP 影响；加 --use-proxy 可保留环境代理。
- 失败会记录原因并继续执行后续检查，不抛出异常。
- 结束码：0 表示必需检查全部通过；1 表示至少一项失败。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TZ = ZoneInfo("Asia/Shanghai")

STOCK = "sh600519"
INDICES = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
    ("sh000300", "沪深 300"),
]
SNAPSHOT_SYMBOLS = [
    "sh600519",
    "sz000001",
    "sz000858",
    "sh601318",
    "sh600036",
    "sz300750",
    "sh688981",
    "bj920000",
    "sh000001",
    "sz399006",
]
HOLIDAY_NOT_TRADING = ["2026-02-17", "2026-05-01", "2026-10-01", "2026-11-14"]
TRADING_SAMPLE = ["2026-10-08", "2026-11-16"]


def disable_proxy() -> None:
    for key in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        os.environ.pop(key, None)
    os.environ["NO_PROXY"] = "*"


def now_cn() -> datetime:
    return datetime.now(TZ)


def http_get(url: str, headers: dict[str, str], encoding: str = "gbk") -> tuple[int, str, float]:
    """直连 GET，返回 (状态码, 文本, 秒)。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers=headers)
    started = time.perf_counter()
    with opener.open(request, timeout=15) as response:
        body = response.read()
    elapsed = time.perf_counter() - started
    return response.status, body.decode(encoding, errors="replace"), elapsed


def parse_sina_line(line: str) -> dict:
    """解析 hq.sinajs.cn 返回的一行。"""
    key, _, rest = line.partition("=")
    code = key.split("hq_str_")[-1].strip()
    payload = rest.strip().strip(';').strip('"')
    parts = [part.strip() for part in payload.split(",")]
    if len(parts) < 10:
        raise ValueError(f"字段不足：{line[:80]}")

    def find(pattern: str) -> str | None:
        match = re.search(pattern, payload)
        return match.group(0) if match else None

    return {
        "code": code,
        "name": parts[0],
        "open": float(parts[1]),
        "pre_close": float(parts[2]),
        "price": float(parts[3]),
        "high": float(parts[4]),
        "low": float(parts[5]),
        "volume": float(parts[8]),
        "amount": float(parts[9]),
        "date": find(r"\d{4}-\d{2}-\d{2}"),
        "time": find(r"\d{2}:\d{2}:\d{2}"),
        "raw": payload,
    }


def parse_tencent_line(line: str) -> dict:
    """解析 qt.gtimg.cn 返回的一行。"""
    key, _, rest = line.partition("=")
    code = key.strip()
    payload = rest.strip().strip(';').strip('"')
    parts = payload.split("~")
    if len(parts) < 6:
        raise ValueError(f"字段不足：{line[:80]}")
    timestamp = re.search(r"(20\d{6}\d{6})", payload)
    return {
        "code": code,
        "name": parts[1],
        "price": float(parts[3]),
        "pre_close": float(parts[4]),
        "open": float(parts[5]),
        "timestamp": timestamp.group(1) if timestamp else None,
        "raw": payload,
    }


class Checker:
    def __init__(self) -> None:
        self.results: list[dict] = []

    def run(self, name: str, fn, *, required: bool = True) -> dict:
        started = time.perf_counter()
        try:
            detail = fn()
            elapsed = time.perf_counter() - started
            result = {
                "name": name,
                "status": "pass",
                "required": required,
                "elapsed_s": round(elapsed, 3),
                "detail": detail,
            }
        except Exception as exc:
            elapsed = time.perf_counter() - started
            status = "fail"
            if "Push2RateLimitError" in type(exc).__name__ or "限流" in str(exc):
                status = "rate_limited"
            result = {
                "name": name,
                "status": status,
                "required": required,
                "elapsed_s": round(elapsed, 3),
                "error": f"{type(exc).__name__}: {exc}",
            }
        self.results.append(result)
        print(f"[{result['status']:>12}] {name} ({result['elapsed_s']}s)")
        if result["status"] != "pass":
            print(f"               {result.get('error', '')[:240]}")
        return result

    @property
    def ok(self) -> bool:
        return all(r["status"] == "pass" for r in self.results if r["required"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 0 行情数据接口验证")
    parser.add_argument("--use-proxy", action="store_true", help="保留环境中的 HTTP 代理")
    parser.add_argument("--include-eastmoney", action="store_true", help="额外测试东方财富接口")
    parser.add_argument("--include-base-info", action="store_true", help="额外测试交易所基础信息接口")
    parser.add_argument("--json-out", type=Path, default=None, help="把结果写入 JSON 文件")
    args = parser.parse_args()

    if not args.use_proxy:
        disable_proxy()
    os.environ.setdefault("TQDM_DISABLE", "1")

    import akshare as ak
    import pandas as pd

    today = now_cn().date()
    end_date = today.strftime("%Y%m%d")
    hist_start = "20230101"
    checker = Checker()
    meta: dict = {
        "checked_at": now_cn().isoformat(timespec="seconds"),
        "akshare_version": ak.__version__,
        "pandas_version": pd.__version__,
        "stock": STOCK,
        "today": today.isoformat(),
        "proxy_mode": "environment" if args.use_proxy else "direct",
    }

    # 1. 个股历史日线（不复权）
    raw_holder: dict = {}

    def check_daily():
        frame = ak.stock_zh_a_daily(symbol=STOCK, start_date=hist_start, end_date=end_date, adjust="")
        raw_holder["raw"] = frame
        required = {"date", "open", "high", "low", "close", "volume", "amount"}
        missing = required - set(frame.columns)
        if missing:
            raise AssertionError(f"缺少字段：{sorted(missing)}")
        if len(frame) < 500:
            raise AssertionError(f"交易日不足 500：{len(frame)}")
        if frame["close"].isna().any() or (frame["close"] <= 0).any():
            raise AssertionError("收盘价存在空值或非正值")
        if not frame["date"].is_monotonic_increasing:
            raise AssertionError("日期未升序")
        return {
            "rows": len(frame),
            "first_date": str(frame["date"].iloc[0])[:10],
            "last_date": str(frame["date"].iloc[-1])[:10],
            "columns": list(frame.columns),
        }

    checker.run("个股历史日线（新浪，不复权）", check_daily)

    # 2. 复权因子与复权重建
    def check_factors():
        if "raw" not in raw_holder:
            raise AssertionError("前置日线检查失败，跳过")
        qfq = ak.stock_zh_a_daily(symbol=STOCK, start_date=hist_start, end_date=end_date, adjust="qfq")
        hfq = ak.stock_zh_a_daily(symbol=STOCK, start_date=hist_start, end_date=end_date, adjust="hfq")
        qfq_factor = ak.stock_zh_a_daily(symbol=STOCK, start_date="20000101", end_date=end_date, adjust="qfq-factor")
        hfq_factor = ak.stock_zh_a_daily(symbol=STOCK, start_date="20000101", end_date=end_date, adjust="hfq-factor")

        def normalise(frame, column):
            frame = frame.copy()
            frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
            frame[column] = pd.to_numeric(frame[column])
            return frame.sort_values("date")

        raw = raw_holder["raw"].copy()
        raw["date"] = pd.to_datetime(raw["date"]).dt.normalize()
        raw = raw.sort_values("date")
        qfq = normalise(qfq, "close")
        hfq = normalise(hfq, "close")
        qfq_factor = normalise(qfq_factor, "qfq_factor")
        hfq_factor = normalise(hfq_factor, "hfq_factor")

        qfq_merged = pd.merge_asof(
            raw[["date", "close"]],
            qfq_factor[["date", "qfq_factor"]],
            on="date",
            direction="backward",
        ).merge(qfq[["date", "close"]], on="date", suffixes=("_raw", "_qfq"))
        qfq_merged["calc"] = qfq_merged["close_raw"] / qfq_merged["qfq_factor"]
        qfq_diff = float((qfq_merged["calc"] - qfq_merged["close_qfq"]).abs().max())

        hfq_merged = pd.merge_asof(
            raw[["date", "close"]],
            hfq_factor[["date", "hfq_factor"]],
            on="date",
            direction="backward",
        ).merge(hfq[["date", "close"]], on="date", suffixes=("_raw", "_hfq"))
        hfq_merged["calc"] = hfq_merged["close_raw"] * hfq_merged["hfq_factor"]
        hfq_diff = float((hfq_merged["calc"] - hfq_merged["close_hfq"]).abs().max())

        if qfq_diff > 0.05 or hfq_diff > 0.05:
            raise AssertionError(f"复权重建误差过大：qfq={qfq_diff:.4f}, hfq={hfq_diff:.4f}")
        return {
            "factor_rows_qfq": len(qfq_factor),
            "factor_rows_hfq": len(hfq_factor),
            "qfq_max_abs_diff": round(qfq_diff, 4),
            "hfq_max_abs_diff": round(hfq_diff, 4),
            "note": "复权因子按分红日稀疏返回；需从窗口之前的因子向后 ff-merge",
        }

    checker.run("复权因子与 qfq/hfq 重建", check_factors)

    # 3. 主要指数日线（新浪 + 腾讯双源，校验数据新鲜度）
    def check_indices():
        calendar = ak.tool_trade_date_hist_sina()
        candidates = sorted(
            day for day in set(calendar["trade_date"].astype(str)) if day <= today.isoformat()
        )
        latest = candidates[-1]
        details = {}
        stale = []
        for symbol, name in INDICES:
            sources = {}
            for source, fetch in (
                ("sina", ak.stock_zh_index_daily),
                ("tencent", ak.stock_zh_index_daily_tx),
            ):
                frame = fetch(symbol=symbol)
                if len(frame) < 1000:
                    raise AssertionError(f"{name}/{source} 历史不足：{len(frame)}")
                if float(frame["close"].iloc[-1]) <= 0:
                    raise AssertionError(f"{name}/{source} 最新收盘价异常")
                sources[source] = {
                    "rows": len(frame),
                    "last_date": str(frame["date"].iloc[-1])[:10],
                    "last_close": round(float(frame["close"].iloc[-1]), 3),
                }
            fresh = [src for src, item in sources.items() if item["last_date"] == latest]
            if not fresh:
                raise AssertionError(f"{name} 没有最新交易日 {latest} 的数据：{sources}")
            if len(fresh) < 2:
                stale.append(
                    {
                        "symbol": symbol,
                        "name": name,
                        "stale_sources": [src for src in sources if src not in fresh],
                    }
                )
            details[symbol] = {"name": name, **sources, "fresh_sources": fresh}
        return {
            "latest_trade_date": latest,
            "indices": details,
            "stale_sources": stale,
            "note": "新浪指数日线在收盘后可能滞后 1 个交易日；腾讯日线为最新。"
            "Phase 2 需要做新鲜度校验并用腾讯/新浪现货回退。",
        }

    checker.run("主要指数日线（新浪 + 腾讯双源）", check_indices)

    # 4. 交易日历
    def check_calendar():
        calendar = ak.tool_trade_date_hist_sina()
        dates = set(calendar["trade_date"].astype(str))
        if len(dates) < 8000:
            raise AssertionError(f"交易日历行数异常：{len(dates)}")
        if min(dates) != "1990-12-19":
            raise AssertionError(f"交易日历起始日期异常：{min(dates)}")
        bad = [day for day in HOLIDAY_NOT_TRADING if day in dates]
        if bad:
            raise AssertionError(f"休市日被判定为交易日：{bad}")
        missing = [day for day in TRADING_SAMPLE if day not in dates]
        if missing:
            raise AssertionError(f"交易日缺失：{missing}")
        return {
            "rows": len(dates),
            "first": min(dates),
            "last": max(dates),
            "holiday_samples": HOLIDAY_NOT_TRADING,
            "trading_samples": TRADING_SAMPLE,
        }

    checker.run("交易日历与节假日样本", check_calendar)

    latest_trade_date = None

    def check_latest_trade_date():
        nonlocal latest_trade_date
        calendar = ak.tool_trade_date_hist_sina()
        candidates = sorted(
            day for day in set(calendar["trade_date"].astype(str)) if day <= today.isoformat()
        )
        latest_trade_date = candidates[-1]
        return {"latest_trade_date": latest_trade_date}

    checker.run("最近交易日", check_latest_trade_date)

    # 5. 新浪单只/批量最新行情 + 延迟
    snapshot_holder: dict = {}

    def check_sina_snapshot():
        url = "https://hq.sinajs.cn/list=" + ",".join(SNAPSHOT_SYMBOLS)
        headers = {
            "Referer": "https://finance.sina.com.cn",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
        }
        status, text, elapsed = http_get(url, headers)
        lines = [line for line in text.splitlines() if line.strip()]
        if status != 200:
            raise AssertionError(f"HTTP {status}")
        if len(lines) != len(SNAPSHOT_SYMBOLS):
            raise AssertionError(f"返回条数不符：{len(lines)}")
        quotes = {}
        for line in lines:
            quote = parse_sina_line(line)
            if not quote["name"]:
                raise AssertionError(f"名称为空：{quote['code']}")
            if quote["price"] <= 0:
                raise AssertionError(f"价格非正：{quote['code']}")
            if quote["date"] is None:
                raise AssertionError(f"缺少日期：{quote['code']}")
            quotes[quote["code"]] = {k: quote[k] for k in ("name", "price", "date", "time")}
        snapshot_holder["quotes"] = quotes
        snapshot_holder["date"] = next(iter(quotes.values()))["date"]

        latencies = []
        for _ in range(5):
            _, _, cost = http_get(url, headers)
            latencies.append(cost)
            time.sleep(0.5)
        return {
            "symbols": len(quotes),
            "sample": quotes[SNAPSHOT_SYMBOLS[0]],
            "single_request_elapsed_s": round(elapsed, 3),
            "latency_median_s": round(statistics.median(latencies), 3),
            "latency_max_s": round(max(latencies), 3),
            "quote_date_ok": snapshot_holder["date"] in {latest_trade_date, today.isoformat()},
        }

    checker.run("新浪最新行情（批量 10 只）", check_sina_snapshot)

    # 6. 腾讯最新行情（备用源）
    def check_tencent_snapshot():
        url = "https://qt.gtimg.cn/q=sh600519,sz000001,sh000001"
        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
        status, text, elapsed = http_get(url, headers)
        if status != 200:
            raise AssertionError(f"HTTP {status}")
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines) != 3:
            raise AssertionError(f"返回条数不符：{len(lines)}")
        quotes = [parse_tencent_line(line) for line in lines]
        if any(not q["name"] or q["price"] <= 0 for q in quotes):
            raise AssertionError("腾讯行情字段异常")
        return {
            "symbols": len(quotes),
            "sample": {k: quotes[0][k] for k in ("code", "name", "price", "timestamp")},
            "elapsed_s": round(elapsed, 3),
        }

    checker.run("腾讯最新行情（备用源）", check_tencent_snapshot)

    # 7. 东方财富（可选，已知会限流）
    if args.include_eastmoney:
        def check_eastmoney_hist():
            frame = ak.stock_zh_a_hist(
                symbol="600519", period="daily", start_date="20260101", end_date=end_date, adjust=""
            )
            return {"rows": len(frame), "last": str(frame["日期"].iloc[-1])}

        checker.run("东方财富个股日线（可选）", check_eastmoney_hist, required=False)

        def check_eastmoney_quote():
            frame = ak.stock_bid_ask_em(symbol="600519")
            return {"rows": len(frame)}

        checker.run("东方财富单只最新行情（可选）", check_eastmoney_quote, required=False)

        def check_eastmoney_index():
            frame = ak.index_zh_a_hist(
                symbol="000001", period="daily", start_date="20260101", end_date=end_date
            )
            return {"rows": len(frame)}

        checker.run("东方财富指数日线（可选）", check_eastmoney_index, required=False)

    # 8. 交易所基础信息（可选）
    if args.include_base_info:
        base_holder: dict = {}

        def check_base_info():
            sh = ak.stock_info_sh_name_code(symbol="主板A股")
            sz = ak.stock_info_sz_name_code(symbol="A股列表")
            bj = ak.stock_info_bj_name_code()
            base_holder["counts"] = {"sh": len(sh), "sz": len(sz), "bj": len(bj)}
            if len(sh) < 1000 or len(sz) < 2000 or len(bj) < 100:
                raise AssertionError(f"基础信息数量异常：{base_holder['counts']}")
            return {
                "counts": base_holder["counts"],
                "sh_columns": list(sh.columns),
                "sz_columns": list(sz.columns),
                "bj_columns": list(bj.columns),
                "note": "上交所列表不含行业字段；深交所/北交所有行业字段",
            }

        checker.run("交易所股票基础信息（可选）", check_base_info, required=False)

    result = {
        "meta": meta,
        "checks": checker.results,
        "summary": {
            "total": len(checker.results),
            "passed": sum(1 for r in checker.results if r["status"] == "pass"),
            "failed": sum(1 for r in checker.results if r["status"] == "fail"),
            "rate_limited": sum(1 for r in checker.results if r["status"] == "rate_limited"),
            "required_all_passed": checker.ok,
        },
    }

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n结果已写入：{args.json_out}")

    print("\n汇总：", json.dumps(result["summary"], ensure_ascii=False))
    return 0 if checker.ok else 1


if __name__ == "__main__":
    sys.exit(main())
