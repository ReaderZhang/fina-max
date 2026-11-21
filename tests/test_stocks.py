"""股票 / 指数基础信息服务测试。"""

from __future__ import annotations

import pytest

from investment_assistant.data_sources.base import DataSourceError
from investment_assistant.market.stocks import (
    MAJOR_INDICES,
    StockService,
    infer_board,
    is_st_name,
)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("600519", "主板"),
        ("000001", "主板"),
        ("300750", "创业板"),
        ("301001", "创业板"),
        ("688981", "科创板"),
        ("689009", "科创板"),
        ("430047", "北交所"),
        ("920000", "北交所"),
        ("830799", "北交所"),
        ("999999", None),
    ],
)
def test_infer_board(code: str, expected: str | None) -> None:
    assert infer_board(code) == expected


def test_is_st_name() -> None:
    assert is_st_name("*ST 测试")
    assert is_st_name("ST 测试")
    assert not is_st_name("贵州茅台")


def test_ensure_stock_uses_snapshot_name(database, fake_source) -> None:
    stock = StockService(database, fake_source).ensure("600519")
    assert stock.symbol == "600519.SH"
    assert stock.name == "贵州茅台"
    assert stock.board == "主板"
    assert stock.security_type.value == "stock"
    assert stock.is_st is False


def test_ensure_index(database, fake_source) -> None:
    stock = StockService(database, fake_source).ensure("000001.SH", security_type="index")
    assert stock.symbol == "000001.SH"
    assert stock.name == "上证指数"
    assert stock.board is None
    assert stock.security_type.value == "index"


def test_ensure_major_indices(database, fake_source) -> None:
    service = StockService(database, fake_source)
    stocks = service.ensure_major_indices()
    assert len(stocks) == len(MAJOR_INDICES)
    assert {stock.symbol for stock in stocks} == set(MAJOR_INDICES)


def test_resolve_by_code_and_name(database, fake_source) -> None:
    service = StockService(database, fake_source)
    service.ensure("600519")
    service.ensure("000001.SH", security_type="index")

    assert service.resolve("600519").symbol == "600519.SH"
    assert service.resolve("贵州茅台").symbol == "600519.SH"
    assert service.resolve("000001.SH").symbol == "000001.SH"
    assert service.resolve("上证指数").symbol == "000001.SH"
    assert service.resolve("不存在") is None


def test_ensure_stock_without_source_raises(database) -> None:
    with pytest.raises(DataSourceError):
        StockService(database).ensure("000001")
