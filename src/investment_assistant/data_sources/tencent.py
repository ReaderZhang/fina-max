"""腾讯最新行情快照（备用源，直连）。"""

from __future__ import annotations

from datetime import datetime

import httpx

from investment_assistant.data_sources.base import DataSourceError, QuoteSnapshot
from investment_assistant.symbols import validate_canonical

TENCENT_QUOTE_URL = "https://qt.gtimg.cn/q={codes}"
TENCENT_HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}


def to_tencent_code(symbol: str) -> str:
    canonical = validate_canonical(symbol)
    code, exchange = canonical.split(".")
    return f"{exchange.lower()}{code}"


def parse_tencent_snapshot(line: str, symbol: str | None = None) -> QuoteSnapshot:
    """解析 ``v_sh600519="..."`` 一行。"""
    if "=" not in line:
        raise DataSourceError(f"腾讯行情格式错误：{line[:80]}")
    key, _, rest = line.partition("=")
    provider_code = key.strip().lstrip("v_")
    if not provider_code:
        raise DataSourceError(f"无法识别腾讯代码：{line[:80]}")
    payload = rest.strip().rstrip(";").strip('"')
    parts = payload.split("~")
    if len(parts) < 38:
        raise DataSourceError(f"腾讯行情字段不足：{line[:80]}")

    canonical = symbol or f"{provider_code[2:]}.{provider_code[:2].upper()}"
    canonical = validate_canonical(canonical)

    def parse_float(value: str) -> float:
        try:
            return float(value)
        except ValueError as exc:
            raise DataSourceError(f"腾讯行情数值异常：{value!r}") from exc

    name = parts[1]
    price = parse_float(parts[3])
    if not name or price <= 0:
        raise DataSourceError(f"腾讯行情无效：{name!r} price={price}")

    timestamp = parts[30]
    if not timestamp or len(timestamp) != 14:
        raise DataSourceError(f"腾讯行情缺少时间：{line[:80]}")
    quote_dt = datetime.strptime(timestamp, "%Y%m%d%H%M%S")

    return QuoteSnapshot(
        symbol=canonical,
        name=name,
        price=price,
        pre_close=parse_float(parts[4]),
        open=parse_float(parts[5]),
        high=parse_float(parts[33]),
        low=parse_float(parts[34]),
        # 腾讯成交量单位为手，成交额为万元
        volume=parse_float(parts[6]) * 100,
        amount=parse_float(parts[37]) * 10000,
        quote_date=quote_dt.date(),
        quote_time=quote_dt.strftime("%H:%M:%S"),
        source="tencent:hq",
    )


class TencentSnapshotSource:
    name = "tencent:hq"

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    def fetch_snapshots(self, symbols: list[str]) -> list[QuoteSnapshot]:
        if not symbols:
            return []
        code_map = {
            to_tencent_code(symbol): validate_canonical(symbol) for symbol in symbols
        }
        url = TENCENT_QUOTE_URL.format(codes=",".join(code_map))
        try:
            with httpx.Client(trust_env=False, timeout=self.timeout) as client:
                response = client.get(url, headers=TENCENT_HEADERS)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise DataSourceError(f"腾讯行情请求失败：{exc}") from exc

        text = response.content.decode("gbk", errors="replace")
        snapshots: list[QuoteSnapshot] = []
        for line in text.splitlines():
            if not line.strip():
                continue
            provider_code = line.partition("=")[0].strip().lstrip("v_")
            canonical = code_map.get(provider_code)
            if canonical is None:
                continue
            snapshots.append(parse_tencent_snapshot(line, symbol=canonical))

        if len(snapshots) != len(symbols):
            missing = set(symbols) - {item.symbol for item in snapshots}
            raise DataSourceError(f"腾讯行情返回不完整，缺少：{sorted(missing)}")
        return snapshots


class FallbackSnapshotSource:
    """先尝试主源，失败后切备用源。"""

    name = "fallback:hq"

    def __init__(self, primary, fallback) -> None:
        self.primary = primary
        self.fallback = fallback

    def fetch_snapshots(self, symbols: list[str]) -> list[QuoteSnapshot]:
        try:
            return self.primary.fetch_snapshots(symbols)
        except Exception as exc:
            try:
                return self.fallback.fetch_snapshots(symbols)
            except Exception as fallback_exc:
                raise DataSourceError(
                    f"主源和备用源都失败：{type(exc).__name__}: {exc}；"
                    f"{type(fallback_exc).__name__}: {fallback_exc}"
                ) from fallback_exc
