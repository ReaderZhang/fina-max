"""股票 / 指数基础信息。"""

from __future__ import annotations

from investment_assistant.data_sources.base import DataSourceError, MarketDataSource
from investment_assistant.models import Exchange, ListStatus, SecurityType, Stock
from investment_assistant.storage.database import Database
from investment_assistant.symbols import SymbolError, normalize_symbol

MAJOR_INDICES: dict[str, str] = {
    "000001.SH": "上证指数",
    "399001.SZ": "深证成指",
    "399006.SZ": "创业板指",
    "000300.SH": "沪深 300",
}


def infer_board(code: str, security_type: str = "stock") -> str | None:
    """按代码前缀推断板块；指数返回 None。"""
    if security_type == "index":
        return None
    if code[:3] in ("300", "301"):
        return "创业板"
    if code[:3] in ("688", "689"):
        return "科创板"
    if code.startswith(("430", "920")) or code[:2] in ("83", "87", "88"):
        return "北交所"
    if code[:3] in ("600", "601", "603", "605", "000", "001", "002", "003"):
        return "主板"
    return None


def is_st_name(name: str) -> bool:
    """名称里包含 ST / *ST 视为风险警示股票。"""
    return "ST" in name.upper()


class StockService:
    """确保股票 / 指数基础信息存在。"""

    def __init__(self, database: Database, source: MarketDataSource | None = None) -> None:
        self.database = database
        self.source = source

    def ensure(
        self,
        symbol: str,
        security_type: str = "stock",
        name: str | None = None,
    ) -> Stock:
        if security_type not in ("stock", "index"):
            raise ValueError(f"未知证券类型：{security_type}")
        normalized = normalize_symbol(symbol, security_type=security_type)
        existing = self.database.get_stock(normalized.canonical)
        if existing is not None:
            return existing

        if name is None:
            if security_type == "index":
                name = MAJOR_INDICES.get(normalized.canonical, normalized.canonical)
            else:
                if self.source is None:
                    raise DataSourceError(f"缺少数据源，无法获取 {normalized.canonical} 的名称")
                snapshots = self.source.fetch_snapshots([normalized.canonical])
                name = snapshots[0].name

        stock = Stock(
            symbol=normalized.canonical,
            name=name,
            exchange=Exchange(normalized.exchange),
            security_type=SecurityType(security_type),
            board=infer_board(normalized.code, security_type),
            is_st=is_st_name(name),
            list_status=ListStatus.LISTED,
        )
        return self.database.upsert_stock(stock)

    def ensure_major_indices(self) -> list[Stock]:
        return [
            self.ensure(symbol, security_type="index", name=name)
            for symbol, name in MAJOR_INDICES.items()
        ]

    def resolve(self, query: str) -> Stock | None:
        """按代码或名称解析已入库的股票 / 指数。"""
        for security_type in ("stock", "index"):
            try:
                symbol = normalize_symbol(query, security_type=security_type).canonical
            except SymbolError:
                continue
            stock = self.database.get_stock(symbol)
            if stock is not None:
                return stock
        return self.database.get_stock_by_name(query.strip())
