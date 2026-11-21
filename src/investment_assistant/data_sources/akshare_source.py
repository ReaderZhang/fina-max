"""AKShare 数据源。

日线 / 复权因子 / 指数日线 / 交易日历使用 AKShare 的新浪接口；
最新行情使用直连新浪快照（比全市场快照轻量）。
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from investment_assistant.data_sources.base import (
    DataSourceError,
    QuoteSnapshot,
    normalize_calendar_frame,
    normalize_daily_frame,
    normalize_factor_frame,
)
from investment_assistant.data_sources.sina import SinaSnapshotSource
from investment_assistant.data_sources.tencent import FallbackSnapshotSource, TencentSnapshotSource
from investment_assistant.symbols import to_prefixed


class AkshareSource:
    """基于 AKShare 的行情数据源。"""

    name = "akshare"

    def __init__(self, snapshot_source=None) -> None:
        self._snapshot_source = snapshot_source or FallbackSnapshotSource(
            SinaSnapshotSource(), TencentSnapshotSource()
        )

    @staticmethod
    def _akshare():
        try:
            import akshare as ak
        except ImportError as exc:  # pragma: no cover - 依赖缺失时
            raise DataSourceError("未安装 akshare，请先运行 uv sync") from exc
        return ak

    def fetch_stock_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        ak = self._akshare()
        try:
            frame = ak.stock_zh_a_daily(
                symbol=to_prefixed(symbol),
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
                adjust="",
            )
        except Exception as exc:
            raise DataSourceError(f"获取个股日线失败 {symbol}：{exc}") from exc
        return normalize_daily_frame(frame)

    def fetch_adjust_factors(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        ak = self._akshare()
        try:
            frame = ak.stock_zh_a_daily(
                symbol=to_prefixed(symbol),
                start_date=start.strftime("%Y%m%d"),
                end_date=end.strftime("%Y%m%d"),
                adjust="hfq-factor",
            )
        except Exception as exc:
            raise DataSourceError(f"获取复权因子失败 {symbol}：{exc}") from exc
        return normalize_factor_frame(frame)

    def fetch_index_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame:
        ak = self._akshare()
        try:
            frame = ak.stock_zh_index_daily(symbol=to_prefixed(symbol, security_type="index"))
        except Exception as exc:
            raise DataSourceError(f"获取指数日线失败 {symbol}：{exc}") from exc
        if frame is None or frame.empty:
            raise DataSourceError(f"指数日线为空：{symbol}")
        frame = frame.copy()
        frame["date"] = pd.to_datetime(frame["date"]).dt.date
        frame = frame[(frame["date"] >= start) & (frame["date"] <= end)]
        if frame.empty:
            raise DataSourceError(f"指数日线在区间内为空：{symbol}")
        return normalize_daily_frame(frame)

    def fetch_trade_calendar(self) -> pd.DataFrame:
        ak = self._akshare()
        try:
            frame = ak.tool_trade_date_hist_sina()
        except Exception as exc:
            raise DataSourceError(f"获取交易日历失败：{exc}") from exc
        return normalize_calendar_frame(frame)

    def fetch_snapshots(self, symbols: list[str]) -> list[QuoteSnapshot]:
        return self._snapshot_source.fetch_snapshots(symbols)
