"""把指标转换为 PROMPTS.md 3.1 要求的 ``derived`` 结构化结果。

所有字段都由 Python 计算；缺失数据返回 None 或 "unknown"，不伪造。
"""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import numpy as np
import pandas as pd

from investment_assistant.analysis.technical import IndicatorParams


def _round(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(number) or np.isinf(number):
        return None
    return round(number, digits)


def _ma_alignment(last: pd.Series, params: IndicatorParams) -> str:
    values: list[tuple[str, float]] = []
    for period in params.ma_periods:
        value = last.get(f"ma{period}")
        if value is not None and not pd.isna(value):
            values.append((f"MA{period}", float(value)))
    if len(values) < 2:
        return "数据不足"
    names = [name for name, _ in values]
    numbers = [value for _, value in values]
    if all(a < b for a, b in pairwise(numbers)):
        return " < ".join(names)
    if all(a > b for a, b in pairwise(numbers)):
        return " > ".join(names)
    return "均线交织"


def _macd_cross(indicators: pd.DataFrame) -> dict[str, Any]:
    dif = indicators["macd_dif"].to_numpy(dtype=float)
    dea = indicators["macd_dea"].to_numpy(dtype=float)
    difference = dif - dea
    for index in range(len(difference) - 1, 0, -1):
        current = difference[index]
        previous = difference[index - 1]
        if np.isnan(current) or np.isnan(previous) or current == 0 or previous == 0:
            continue
        if np.sign(current) != np.sign(previous):
            return {
                "type": "golden_cross" if current > 0 else "death_cross",
                "days_ago": len(difference) - 1 - index,
            }
    return {"type": None, "days_ago": None}


def _boll_position(close: float, last: pd.Series) -> str:
    upper = last.get("boll_upper")
    mid = last.get("boll_mid")
    lower = last.get("boll_lower")
    if any(value is None or pd.isna(value) for value in (upper, mid, lower)):
        return "unknown"
    if close > float(upper):
        return "above_upper"
    if close > float(mid):
        return "between_mid_upper"
    if close > float(lower):
        return "between_mid_lower"
    return "below_lower"


def _levels(
    frame: pd.DataFrame, last: pd.Series, params: IndicatorParams
) -> tuple[list[dict], list[dict]]:
    close = float(frame["close"].iloc[-1])
    candidates: list[tuple[str, float]] = []
    for period in (20, 60, 250):
        value = last.get(f"ma{period}")
        if value is not None and not pd.isna(value):
            candidates.append((f"MA{period}", float(value)))
    for key, label in (("boll_upper", "布林上轨"), ("boll_lower", "布林下轨")):
        value = last.get(key)
        if value is not None and not pd.isna(value):
            candidates.append((label, float(value)))
    for window, suffix in ((20, "20日"), (250, "250日")):
        if len(frame) >= window:
            candidates.append((f"{suffix}最低价", float(frame["low"].tail(window).min())))
            candidates.append((f"{suffix}最高价", float(frame["high"].tail(window).max())))

    supports: list[dict] = []
    resistances: list[dict] = []
    seen_support: set[float] = set()
    seen_resistance: set[float] = set()
    for basis, price in candidates:
        rounded = round(price, 2)
        if rounded < close and rounded not in seen_support:
            seen_support.add(rounded)
            supports.append({"price": rounded, "basis": basis})
        elif rounded > close and rounded not in seen_resistance:
            seen_resistance.add(rounded)
            resistances.append({"price": rounded, "basis": basis})
    supports.sort(key=lambda item: item["price"], reverse=True)
    resistances.sort(key=lambda item: item["price"])
    return supports[:3], resistances[:3]


def build_derived(
    frame: pd.DataFrame,
    indicators: pd.DataFrame,
    params: IndicatorParams | None = None,
) -> dict[str, Any]:
    """生成 ``derived`` 字典。"""
    params = params or IndicatorParams()
    if frame.empty or indicators.empty:
        raise ValueError("没有可用于生成 derived 的数据")
    if len(frame) != len(indicators):
        raise ValueError("行情与指标长度不一致")

    last = indicators.iloc[-1]
    close = float(frame["close"].iloc[-1])

    price_vs_ma: dict[str, float | None] = {}
    for period in (20, 60, 250):
        value = last.get(f"ma{period}")
        price_vs_ma[f"ma{period}_pct"] = (
            None if value is None or pd.isna(value) else _round((close / float(value) - 1) * 100)
        )

    returns: dict[str, float | None] = {}
    closes = frame["close"].astype(float)
    for window in (5, 20, 60, 250):
        returns[f"{window}d"] = (
            _round((close / float(closes.iloc[-window - 1]) - 1) * 100)
            if len(closes) > window
            else None
        )

    high_low: dict[str, float | None] = {}
    for window in (20, 250):
        if len(frame) >= window:
            high_low[f"high_{window}d"] = _round(frame["high"].tail(window).max())
            high_low[f"low_{window}d"] = _round(frame["low"].tail(window).min())
        else:
            high_low[f"high_{window}d"] = None
            high_low[f"low_{window}d"] = None

    volume_ratio = None
    if "volume" in frame.columns and len(frame) >= params.volume_window:
        average = float(frame["volume"].tail(params.volume_window).mean())
        if average > 0:
            volume_ratio = _round(float(frame["volume"].iloc[-1]) / average)

    obv_trend = "unknown"
    if len(indicators) > params.volume_window:
        current_obv = float(indicators["obv"].iloc[-1])
        previous_obv = float(indicators["obv"].iloc[-params.volume_window - 1])
        if current_obv > previous_obv:
            obv_trend = "up"
        elif current_obv < previous_obv:
            obv_trend = "down"
        else:
            obv_trend = "flat"

    rsi_value = last.get("rsi")
    if rsi_value is None or pd.isna(rsi_value):
        rsi_zone = "unknown"
    elif float(rsi_value) >= 70:
        rsi_zone = "overbought"
    elif float(rsi_value) <= 30:
        rsi_zone = "oversold"
    else:
        rsi_zone = "neutral"

    adx_value = last.get("adx")
    if adx_value is None or pd.isna(adx_value):
        adx_strength = "unknown"
    elif float(adx_value) >= 25:
        adx_strength = "strong_trend"
    elif float(adx_value) >= 20:
        adx_strength = "developing_trend"
    else:
        adx_strength = "weak_trend"

    supports, resistances = _levels(frame, last, params)
    atr_value = last.get("atr")

    return {
        "ma_alignment": _ma_alignment(last, params),
        "price_vs_ma": price_vs_ma,
        "macd_cross": _macd_cross(indicators),
        "rsi_zone": rsi_zone,
        "boll_position": _boll_position(close, last),
        "atr_pct": _round(float(atr_value) / close * 100)
        if atr_value is not None and not pd.isna(atr_value)
        else None,
        "volume_ratio_20d": volume_ratio,
        "obv_trend_20d": obv_trend,
        "adx_strength": adx_strength,
        "returns": returns,
        "high_low": high_low,
        "support_levels": supports,
        "resistance_levels": resistances,
    }
