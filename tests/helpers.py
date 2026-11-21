"""测试用的假数据源。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from investment_assistant.data_sources.base import DataSourceError, QuoteSnapshot
from investment_assistant.data_sources.sina import parse_sina_snapshot


class FakeSource:
    """从 fixtures 读取数据，不访问网络。"""

    name = "fake"

    def __init__(
        self,
        *,
        daily: pd.DataFrame,
        factors: pd.DataFrame,
        index_daily: pd.DataFrame,
        calendar: pd.DataFrame,
        snapshots: dict[str, QuoteSnapshot],
    ) -> None:
        self.daily = daily
        self.factors = factors
        self.index_daily = index_daily
        self.calendar = calendar
        self.snapshots = snapshots

    @classmethod
    def from_fixtures(cls, fixtures_dir: Path) -> FakeSource:
        daily = pd.read_csv(fixtures_dir / "stock_daily_600519.csv")
        factors = pd.read_csv(fixtures_dir / "hfq_factors_600519.csv")
        index_daily = pd.read_csv(fixtures_dir / "index_daily_000001.csv")
        calendar = pd.read_csv(fixtures_dir / "trade_calendar_2026.csv")
        sina_line = (fixtures_dir / "sina_hq_600519.txt").read_text(encoding="utf-8")
        stock_snapshot = parse_sina_snapshot(sina_line, symbol="600519.SH")
        index_snapshot = QuoteSnapshot(
            symbol="000001.SH",
            name="上证指数",
            price=3590.0,
            pre_close=3584.58,
            open=3585.0,
            high=3600.0,
            low=3580.0,
            volume=430_000_000,
            amount=600_000_000_000,
            quote_date=date(2026, 11, 18),
            quote_time="15:00:00",
            source="sina:hq",
        )
        return cls(
            daily=daily,
            factors=factors,
            index_daily=index_daily,
            calendar=calendar,
            snapshots={
                "600519.SH": stock_snapshot,
                "000001.SH": index_snapshot,
            },
        )

    def fetch_stock_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        return self.daily.copy()

    def fetch_adjust_factors(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        return self.factors.copy()

    def fetch_index_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        return self.index_daily.copy()

    def fetch_trade_calendar(self) -> pd.DataFrame:
        return self.calendar.copy()

    def fetch_snapshots(self, symbols: list[str]) -> list[QuoteSnapshot]:
        missing = [symbol for symbol in symbols if symbol not in self.snapshots]
        if missing:
            raise DataSourceError(f"没有快照：{missing}")
        return [self.snapshots[symbol] for symbol in symbols]
