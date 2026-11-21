"""股票代码规范化。

内部统一格式：``6 位代码.交易所``，例如 ``600519.SH``、``000001.SZ``、``430047.BJ``。
用户输入 ``600519``、``sh600519``、``600519.SH`` 等格式时自动转换。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

SecurityType = Literal["stock", "index"]

EXCHANGES = ("SH", "SZ", "BJ")

_CANONICAL_RE = re.compile(r"^(?P<code>\d{6})\.(?P<exchange>SH|SZ|BJ)$")
_SUFFIX_RE = re.compile(r"^(?P<code>\d{6})[.\-\s]?(?P<exchange>SH|SZ|BJ)$")
_PREFIX_RE = re.compile(r"^(?P<exchange>SH|SZ|BJ)[.\-\s]?(?P<code>\d{6})$")
_BARE_RE = re.compile(r"^(?P<code>\d{6})$")

_SH_PREFIXES = ("600", "601", "603", "605", "688", "689")
_SZ_PREFIXES = ("000", "001", "002", "003", "300", "301")


class SymbolError(ValueError):
    """股票代码无法识别或不属于指定交易所。"""


@dataclass(frozen=True)
class Symbol:
    """规范化后的股票代码。"""

    code: str
    exchange: str

    @property
    def canonical(self) -> str:
        return f"{self.code}.{self.exchange}"

    def __str__(self) -> str:
        return self.canonical


def _infer_stock_exchange(code: str) -> str | None:
    if code[:3] in _SH_PREFIXES:
        return "SH"
    if code[:3] in _SZ_PREFIXES:
        return "SZ"
    if code.startswith("430") or code.startswith("920"):
        return "BJ"
    if code[:2] in ("83", "87", "88"):
        return "BJ"
    return None


def _infer_index_exchange(code: str) -> str | None:
    if code.startswith(("000", "930")):
        return "SH"
    if code.startswith(("399", "395")):
        return "SZ"
    if code.startswith("899"):
        return "BJ"
    return None


def _infer_exchange(code: str, security_type: SecurityType) -> str | None:
    if security_type == "index":
        return _infer_index_exchange(code)
    return _infer_stock_exchange(code)


def normalize_symbol(raw: str, security_type: SecurityType = "stock") -> Symbol:
    """把用户输入转换为规范格式。

    Args:
        raw: 用户输入，例如 ``600519``、``sh600519``、``600519.SH``。
        security_type: ``stock`` 或 ``index``；默认股票。

    Raises:
        SymbolError: 输入为空、格式错误、无法推断交易所，或代码与交易所不匹配。
    """
    if security_type not in ("stock", "index"):
        raise SymbolError(f"未知的证券类型：{security_type!r}")
    if not isinstance(raw, str):
        raise SymbolError("股票代码必须是字符串")

    text = raw.strip().upper()
    if not text:
        raise SymbolError("股票代码不能为空")

    match = _SUFFIX_RE.fullmatch(text) or _PREFIX_RE.fullmatch(text)
    if match:
        code = match.group("code")
        exchange = match.group("exchange")
    else:
        bare = _BARE_RE.fullmatch(text)
        if not bare:
            raise SymbolError(f"无法识别的股票代码：{raw!r}")
        code = bare.group("code")
        inferred = _infer_exchange(code, security_type)
        if inferred is None:
            raise SymbolError(
                f"无法从代码 {code} 推断交易所，请使用 600519.SH 或 sh600519 格式"
            )
        exchange = inferred

    expected = _infer_exchange(code, security_type)
    if expected is None:
        raise SymbolError(f"代码 {code} 不属于{security_type}规则")
    if expected != exchange:
        raise SymbolError(f"代码 {code} 与交易所 {exchange} 不匹配（应为 {expected}）")

    return Symbol(code=code, exchange=exchange)


def to_prefixed(symbol: str, security_type: SecurityType = "stock") -> str:
    """转换为数据源常见的前缀格式，例如 ``sh600519``。"""
    normalized = normalize_symbol(symbol, security_type=security_type)
    return f"{normalized.exchange.lower()}{normalized.code}"


def validate_canonical(value: str) -> str:
    """校验 ``600519.SH`` 形式的代码；不合法时抛 ``SymbolError``。"""
    match = _CANONICAL_RE.fullmatch(value.strip().upper())
    if not match:
        raise SymbolError(f"不是规范的股票代码：{value!r}")
    return f"{match.group('code')}.{match.group('exchange')}"
