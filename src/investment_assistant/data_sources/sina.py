"""新浪最新行情快照（直连，不经过系统代理）。"""

from __future__ import annotations

import re
from datetime import date

import httpx

from investment_assistant.data_sources.base import DataSourceError, QuoteSnapshot
from investment_assistant.symbols import validate_canonical

SINA_QUOTE_URL = "https://hq.sinajs.cn/list={codes}"
SINA_HEADERS = {
    "Referer": "https://finance.sina.com.cn",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
}
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME_RE = re.compile(r"\d{2}:\d{2}:\d{2}")


def to_sina_code(symbol: str) -> str:
    """``600519.SH`` -> ``sh600519``。"""
    canonical = validate_canonical(symbol)
    code, exchange = canonical.split(".")
    return f"{exchange.lower()}{code}"


def parse_sina_snapshot(line: str, symbol: str | None = None) -> QuoteSnapshot:
    """解析 ``var hq_str_sh600519="..."`` 一行。"""
    if "=" not in line:
        raise DataSourceError(f"新浪行情格式错误：{line[:80]}")
    key, _, rest = line.partition("=")
    provider_code = key.split("hq_str_")[-1].strip()
    if not provider_code:
        raise DataSourceError(f"无法识别新浪代码：{line[:80]}")

    payload = rest.strip().rstrip(";").strip('"')
    parts = [part.strip() for part in payload.split(",")]
    if len(parts) < 10:
        raise DataSourceError(f"新浪行情字段不足：{line[:80]}")

    canonical = symbol or f"{provider_code[2:]}.{provider_code[:2].upper()}"
    canonical = validate_canonical(canonical)

    def parse_float(value: str) -> float:
        try:
            return float(value)
        except ValueError as exc:
            raise DataSourceError(f"新浪行情数值异常：{value!r}") from exc

    name = parts[0]
    price = parse_float(parts[3])
    if not name or price <= 0:
        raise DataSourceError(f"新浪行情无效：{name!r} price={price}")

    date_match = _DATE_RE.search(payload)
    time_match = _TIME_RE.search(payload)
    if date_match is None or time_match is None:
        raise DataSourceError(f"新浪行情缺少时间：{line[:80]}")

    return QuoteSnapshot(
        symbol=canonical,
        name=name,
        price=price,
        pre_close=parse_float(parts[2]),
        open=parse_float(parts[1]),
        high=parse_float(parts[4]),
        low=parse_float(parts[5]),
        volume=parse_float(parts[8]),
        amount=parse_float(parts[9]),
        quote_date=date.fromisoformat(date_match.group(0)),
        quote_time=time_match.group(0),
        source="sina:hq",
    )


class SinaSnapshotSource:
    """批量获取新浪最新行情。"""

    name = "sina:hq"

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    def fetch_snapshots(self, symbols: list[str]) -> list[QuoteSnapshot]:
        if not symbols:
            return []
        code_map = {to_sina_code(symbol): validate_canonical(symbol) for symbol in symbols}
        url = SINA_QUOTE_URL.format(codes=",".join(code_map))
        try:
            with httpx.Client(trust_env=False, timeout=self.timeout) as client:
                response = client.get(url, headers=SINA_HEADERS)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise DataSourceError(f"新浪行情请求失败：{exc}") from exc

        text = response.content.decode("gbk", errors="replace")
        snapshots: list[QuoteSnapshot] = []
        for line in text.splitlines():
            if not line.strip():
                continue
            provider_code = line.partition("=")[0].split("hq_str_")[-1].strip()
            canonical = code_map.get(provider_code)
            if canonical is None:
                continue
            snapshots.append(parse_sina_snapshot(line, symbol=canonical))

        if len(snapshots) != len(symbols):
            missing = set(symbols) - {item.symbol for item in snapshots}
            raise DataSourceError(f"新浪行情返回不完整，缺少：{sorted(missing)}")
        return snapshots
