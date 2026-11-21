"""由不复权价格和复权因子生成前复权序列。"""

from __future__ import annotations

import pandas as pd

from investment_assistant.data_sources.base import DataSourceError


def _to_naive_date(series) -> pd.Series:
    """统一为 tz-naive 的日期，便于 merge_asof 与 date 因子对齐。"""
    values = pd.to_datetime(series)
    if isinstance(values.dtype, pd.DatetimeTZDtype):
        values = values.dt.tz_convert("Asia/Shanghai").dt.tz_localize(None)
    return values.dt.normalize()


def build_qfq_frame(raw: pd.DataFrame, factors: pd.DataFrame) -> pd.DataFrame:
    """生成前复权 OHLC 序列。

    数据库存后复权因子（分红日稀疏返回）。前复权价格：
    ``qfq_close = raw_close * factor_t / factor_latest``。

    因子必须覆盖行情窗口之前的历史；缺失前段因子时用最早的因子补齐。
    """
    required = {"date", "open", "high", "low", "close"}
    if raw is None or raw.empty:
        raise DataSourceError("行情为空，无法生成前复权序列")
    missing = required - set(raw.columns)
    if missing:
        raise DataSourceError(f"行情缺少字段：{sorted(missing)}")
    if factors is None or factors.empty:
        raise DataSourceError("缺少复权因子，无法生成前复权序列")

    frame = raw.copy()
    frame["date"] = _to_naive_date(frame["date"])

    factor_frame = factors.copy()
    if "trade_date" in factor_frame.columns:
        factor_frame = factor_frame.rename(columns={"trade_date": "date"})
    elif "date" not in factor_frame.columns and "hfq_factor" in factor_frame.columns:
        raise DataSourceError("复权因子缺少 trade_date")
    if "factor" not in factor_frame.columns:
        if "hfq_factor" not in factor_frame.columns:
            raise DataSourceError("复权因子缺少 factor")
        factor_frame = factor_frame.rename(columns={"hfq_factor": "factor"})
    factor_frame["date"] = _to_naive_date(factor_frame["date"])
    factor_frame["factor"] = pd.to_numeric(factor_frame["factor"], errors="coerce")
    factor_frame = factor_frame.dropna(subset=["date", "factor"]).sort_values("date")
    if factor_frame.empty:
        raise DataSourceError("复权因子全部无效")

    merged = pd.merge_asof(
        frame.sort_values("date"),
        factor_frame[["date", "factor"]],
        on="date",
        direction="backward",
    )
    if merged["factor"].isna().any():
        merged["factor"] = merged["factor"].fillna(factor_frame["factor"].iloc[0])

    latest_factor = float(merged["factor"].iloc[-1])
    if latest_factor <= 0:
        raise DataSourceError("最新复权因子无效")
    merged["adjustment_factor"] = merged["factor"] / latest_factor

    for column in ("open", "high", "low", "close"):
        merged[column] = pd.to_numeric(merged[column], errors="coerce") * merged[
            "adjustment_factor"
        ]

    keep = ["date", "open", "high", "low", "close", "adjustment_factor"]
    for optional in ("volume", "amount", "turnover_rate"):
        if optional in merged.columns:
            keep.append(optional)
    return merged[keep].reset_index(drop=True)
