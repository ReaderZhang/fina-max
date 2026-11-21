"""股票代码规范化测试。"""

from __future__ import annotations

import pytest

from investment_assistant.symbols import (
    SymbolError,
    normalize_symbol,
    to_prefixed,
    validate_canonical,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("600519", "600519.SH"),
        ("sh600519", "600519.SH"),
        ("SH600519", "600519.SH"),
        ("600519.SH", "600519.SH"),
        ("600519.sh", "600519.SH"),
        (" 600519 ", "600519.SH"),
        ("000001", "000001.SZ"),
        ("sz000001", "000001.SZ"),
        ("002594", "002594.SZ"),
        ("300750", "300750.SZ"),
        ("688981", "688981.SH"),
        ("430047", "430047.BJ"),
        ("bj430047", "430047.BJ"),
        ("920000", "920000.BJ"),
        ("830799.BJ", "830799.BJ"),
    ],
)
def test_normalize_stock(raw: str, expected: str) -> None:
    result = normalize_symbol(raw)
    assert result.canonical == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("000001", "000001.SH"),
        ("sh000001", "000001.SH"),
        ("000300", "000300.SH"),
        ("sh000300", "000300.SH"),
        ("399001", "399001.SZ"),
        ("sz399006", "399006.SZ"),
        ("899050", "899050.BJ"),
    ],
)
def test_normalize_index(raw: str, expected: str) -> None:
    assert normalize_symbol(raw, security_type="index").canonical == expected


def test_bare_code_is_ambiguous_between_stock_and_index() -> None:
    assert normalize_symbol("000001").canonical == "000001.SZ"
    assert normalize_symbol("000001", security_type="index").canonical == "000001.SH"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "60051",
        "ABC",
        "600519.XX",
        "600519.SZ",
        "000001.SH",
        "399006",
        "900901",
    ],
)
def test_invalid_stock_input(raw: str) -> None:
    with pytest.raises(SymbolError):
        normalize_symbol(raw)


def test_unknown_security_type() -> None:
    with pytest.raises(SymbolError):
        normalize_symbol("600519", security_type="fund")  # type: ignore[arg-type]


def test_index_prefix_mismatch() -> None:
    with pytest.raises(SymbolError):
        normalize_symbol("000001.SZ", security_type="index")


def test_to_prefixed() -> None:
    assert to_prefixed("600519") == "sh600519"
    assert to_prefixed("000001") == "sz000001"
    assert to_prefixed("430047") == "bj430047"
    assert to_prefixed("000001", security_type="index") == "sh000001"


def test_validate_canonical() -> None:
    assert validate_canonical("600519.sh") == "600519.SH"
    with pytest.raises(SymbolError):
        validate_canonical("600519")


def test_symbol_is_hashable() -> None:
    first = normalize_symbol("600519")
    second = normalize_symbol("sh600519")
    assert first == second
    assert {first, second} == {first}
