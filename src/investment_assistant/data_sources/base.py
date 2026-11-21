"""数据源抽象与标准化。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol

import pandas as pd

DAILY_COLUMNS = ("date", "open", "high", "low", "close", "volume", "amount", "turnover_rate")
FACTOR_COLUMNS = ("trade_date", "factor")


class DataSourceError(RuntimeError):
    """数据源不可用或返回了无法使用的数据。"""


@dataclass(frozen=True)
class QuoteSnapshot:
    """单只股票 / 指数的最新行情快照。"""

    symbol: str
    name: str
    price: float
    pre_close: float
    open: float
    high: float
    low: float
    volume: float
    amount: float
    quote_date: date
    quote_time: str
    source: str


def normalize_daily_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """清洗日线：统一列名、数值类型、排序和去重。

    ``turnover_rate`` 统一为百分比；数据源若返回小数（如 0.0033）会乘以 100。
    """
    if frame is None or frame.empty:
        raise DataSourceError("日线数据为空")
    required = {"date", "open", "high", "low", "close"}
    missing = required - set(frame.columns)
    if missing:
        raise DataSourceError(f"日线缺少字段：{sorted(missing)}")

    def numeric(name: str) -> pd.Series:
        if name in frame.columns:
            return pd.to_numeric(frame[name], errors="coerce")
        return pd.Series([None] * len(frame), index=frame.index, dtype="float64")

    out = pd.DataFrame(
        {
            "date": pd.to_datetime(frame["date"], errors="coerce").dt.date,
            "open": pd.to_numeric(frame["open"], errors="coerce"),
            "high": pd.to_numeric(frame["high"], errors="coerce"),
            "low": pd.to_numeric(frame["low"], errors="coerce"),
            "close": pd.to_numeric(frame["close"], errors="coerce"),
            "volume": numeric("volume"),
            "amount": numeric("amount"),
        }
    )
    if "turnover" in frame.columns:
        out["turnover_rate"] = pd.to_numeric(frame["turnover"], errors="coerce") * 100
    elif "turnover_rate" in frame.columns:
        out["turnover_rate"] = pd.to_numeric(frame["turnover_rate"], errors="coerce")
    else:
        out["turnover_rate"] = None

    out = out.dropna(subset=["date", "open", "high", "low", "close"])
    out = out[
        (out["close"] > 0)
        & (out["high"] >= out["low"])
        & (out["volume"].fillna(0) >= 0)
        & (out["amount"].fillna(0) >= 0)
    ]
    out = out.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
    if out.empty:
        raise DataSourceError("清洗后没有有效日线数据")
    return out[list(DAILY_COLUMNS)]


def normalize_factor_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """清洗复权因子（后复权因子，按分红日稀疏返回）。"""
    if frame is None or frame.empty:
        raise DataSourceError("复权因子数据为空")
    factor_column = "hfq_factor" if "hfq_factor" in frame.columns else "factor"
    if factor_column not in frame.columns:
        raise DataSourceError("复权因子缺少 factor 字段")

    out = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(frame["date"], errors="coerce").dt.date,
            "factor": pd.to_numeric(frame[factor_column], errors="coerce"),
        }
    )
    out = out.dropna(subset=["trade_date", "factor"])
    out = out[out["factor"] > 0]
    out = out.drop_duplicates(subset=["trade_date"]).sort_values("trade_date")
    out = out.reset_index(drop=True)
    if out.empty:
        raise DataSourceError("清洗后没有有效复权因子")
    return out[list(FACTOR_COLUMNS)]


def normalize_calendar_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """清洗交易日历。"""
    if frame is None or frame.empty:
        raise DataSourceError("交易日历为空")
    column = "date" if "date" in frame.columns else "trade_date"
    if column not in frame.columns:
        raise DataSourceError("交易日历缺少日期字段")
    dates = pd.to_datetime(frame[column], errors="coerce").dt.date.dropna().drop_duplicates()
    if dates.empty:
        raise DataSourceError("交易日历没有有效日期")
    return pd.DataFrame({"date": sorted(dates)})


class MarketDataSource(Protocol):
    """行情数据源协议。"""

    name: str

    def fetch_stock_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame: ...

    def fetch_adjust_factors(self, symbol: str, start: date, end: date) -> pd.DataFrame: ...

    def fetch_index_daily(self, symbol: str, start: date, end: date) -> pd.DataFrame: ...

    def fetch_trade_calendar(self) -> pd.DataFrame: ...

    def fetch_snapshots(self, symbols: list[str]) -> list[QuoteSnapshot]: ...
