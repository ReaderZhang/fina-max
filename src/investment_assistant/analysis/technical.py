"""技术指标计算。

口径（写入 DEVELOPMENT 技术决策记录）：
- MA：简单移动平均。
- MACD：EMA(12) - EMA(26) = DIF，DEA = EMA(DIF, 9)，柱 = 2 × (DIF − DEA)。
- RSI / ATR / ADX：Wilder 平滑，与通达信/同花顺 ``SMA(X, N, 1)`` 等价。
- 布林带：``STD`` 采用样本标准差（ddof=1，对应通达信 ``STD`` 而非 ``STDP``），
  最终以行情软件抽查结果为准。
- 所有指标基于前复权序列计算。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


class IndicatorError(ValueError):
    """指标计算输入不合法。"""


@dataclass(frozen=True)
class IndicatorParams:
    """指标参数；默认值与 PRD 3.3 一致。"""

    ma_periods: tuple[int, ...] = (5, 10, 20, 60, 120, 250)
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    rsi_period: int = 14
    boll_period: int = 20
    boll_std: float = 2.0
    boll_ddof: int = 1
    atr_period: int = 14
    adx_period: int = 14
    volume_window: int = 20
    version: str = "v1"

    def __post_init__(self) -> None:
        if not self.ma_periods or any(period <= 0 for period in self.ma_periods):
            raise IndicatorError("ma_periods 必须是正整数")
        numeric_fields = (
            "macd_fast",
            "macd_slow",
            "macd_signal",
            "rsi_period",
            "boll_period",
            "atr_period",
            "adx_period",
            "volume_window",
        )
        for name in numeric_fields:
            if getattr(self, name) <= 0:
                raise IndicatorError(f"{name} 必须大于 0")
        if self.macd_fast >= self.macd_slow:
            raise IndicatorError("macd_fast 必须小于 macd_slow")
        if self.boll_std <= 0:
            raise IndicatorError("boll_std 必须大于 0")


def _wilder_average(values: np.ndarray, period: int) -> np.ndarray:
    """Wilder 平滑：首值为前 period 个值的均值，之后递推。"""
    length = len(values)
    result = np.full(length, np.nan, dtype=float)
    if length < period:
        return result
    result[period - 1] = float(np.nanmean(values[:period]))
    for index in range(period, length):
        result[index] = (
            result[index - 1] * (period - 1) + float(values[index])
        ) / period
    return result


def _rsi(close: np.ndarray, period: int) -> np.ndarray:
    length = len(close)
    result = np.full(length, np.nan, dtype=float)
    if length <= period:
        return result
    delta = np.diff(close, prepend=close[0])
    gains = np.where(delta > 0, delta, 0.0)
    losses = np.where(delta < 0, -delta, 0.0)
    avg_gain = _wilder_average(gains[1:], period)
    avg_loss = _wilder_average(losses[1:], period)

    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        values = 100 - 100 / (1 + rs)
    values = np.where((avg_loss == 0) & (avg_gain > 0), 100.0, values)
    values = np.where((avg_gain == 0) & (avg_loss > 0), 0.0, values)
    values = np.where((avg_gain == 0) & (avg_loss == 0), 0.0, values)
    result[1:] = values
    return result


def _true_range(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    length = len(close)
    tr = np.empty(length, dtype=float)
    tr[0] = high[0] - low[0]
    if length > 1:
        tr[1:] = np.maximum.reduce(
            [
                high[1:] - low[1:],
                np.abs(high[1:] - close[:-1]),
                np.abs(low[1:] - close[:-1]),
            ]
        )
    return tr


def _atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int) -> np.ndarray:
    tr = _true_range(high, low, close)
    result = np.full(len(close), np.nan, dtype=float)
    result[1:] = _wilder_average(tr[1:], period)
    return result


def _adx(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int) -> np.ndarray:
    """ADX，按 Wilder 原始定义与 TA-Lib 的初始化顺序实现。"""
    length = len(close)
    result = np.full(length, np.nan, dtype=float)
    if length < 2 * period:
        return result

    tr = _true_range(high, low, close)
    plus_dm = np.zeros(length, dtype=float)
    minus_dm = np.zeros(length, dtype=float)
    for index in range(1, length):
        up_move = high[index] - high[index - 1]
        down_move = low[index - 1] - low[index]
        if up_move > down_move and up_move > 0:
            plus_dm[index] = up_move
        if down_move > up_move and down_move > 0:
            minus_dm[index] = down_move

    inv_period = 1.0 / period
    prev_plus_dm = float(np.sum(plus_dm[1:period]))
    prev_minus_dm = float(np.sum(minus_dm[1:period]))
    prev_tr = float(np.sum(tr[1:period]))

    sum_dx = 0.0
    for index in range(period, 2 * period):
        prev_plus_dm -= prev_plus_dm * inv_period
        prev_minus_dm -= prev_minus_dm * inv_period
        prev_plus_dm += float(plus_dm[index])
        prev_minus_dm += float(minus_dm[index])
        prev_tr = prev_tr - prev_tr * inv_period + float(tr[index])
        if prev_tr > 0:
            plus_di = 100.0 * prev_plus_dm / prev_tr
            minus_di = 100.0 * prev_minus_dm / prev_tr
            denominator = plus_di + minus_di
            if denominator > 0:
                sum_dx += 100.0 * abs(minus_di - plus_di) / denominator

    prev_adx = sum_dx / period
    result[2 * period - 1] = prev_adx

    for index in range(2 * period, length):
        prev_plus_dm -= prev_plus_dm * inv_period
        prev_minus_dm -= prev_minus_dm * inv_period
        prev_plus_dm += float(plus_dm[index])
        prev_minus_dm += float(minus_dm[index])
        prev_tr = prev_tr - prev_tr * inv_period + float(tr[index])
        if prev_tr > 0:
            plus_di = 100.0 * prev_plus_dm / prev_tr
            minus_di = 100.0 * prev_minus_dm / prev_tr
            denominator = plus_di + minus_di
            if denominator > 0:
                dx = 100.0 * abs(minus_di - plus_di) / denominator
                prev_adx = prev_adx - (prev_adx - dx) * inv_period
        result[index] = prev_adx
    return result


def _obv(close: np.ndarray, volume: np.ndarray) -> np.ndarray:
    result = np.zeros(len(close), dtype=float)
    if len(volume):
        result[0] = float(volume[0])
    for index in range(1, len(close)):
        if close[index] > close[index - 1]:
            result[index] = result[index - 1] + volume[index]
        elif close[index] < close[index - 1]:
            result[index] = result[index - 1] - volume[index]
        else:
            result[index] = result[index - 1]
    return result


def compute_indicators(
    frame: pd.DataFrame,
    params: IndicatorParams | None = None,
) -> pd.DataFrame:
    """计算全部指标，返回带 ``date`` 和各指标列的 DataFrame。"""
    params = params or IndicatorParams()
    required = {"date", "open", "high", "low", "close"}
    if frame is None or frame.empty:
        raise IndicatorError("没有可用于计算指标的行情")
    missing = required - set(frame.columns)
    if missing:
        raise IndicatorError(f"行情缺少字段：{sorted(missing)}")

    working = frame.copy()
    working["date"] = pd.to_datetime(working["date"]).dt.normalize()
    for column in ("open", "high", "low", "close"):
        working[column] = pd.to_numeric(working[column], errors="coerce")
    working["volume"] = (
        pd.to_numeric(working["volume"], errors="coerce").fillna(0.0)
        if "volume" in working.columns
        else 0.0
    )
    working = (
        working.dropna(subset=["close", "high", "low"])
        .sort_values("date")
        .drop_duplicates("date")
        .reset_index(drop=True)
    )
    if working.empty:
        raise IndicatorError("清洗后没有可用于计算指标的行情")

    close = working["close"].to_numpy(dtype=float)
    high = working["high"].to_numpy(dtype=float)
    low = working["low"].to_numpy(dtype=float)
    volume = working["volume"].to_numpy(dtype=float)

    result = pd.DataFrame({"date": working["date"]})
    for period in params.ma_periods:
        result[f"ma{period}"] = working["close"].rolling(period).mean()

    ema_fast = working["close"].ewm(span=params.macd_fast, adjust=False).mean()
    ema_slow = working["close"].ewm(span=params.macd_slow, adjust=False).mean()
    dif = ema_fast - ema_slow
    dea = dif.ewm(span=params.macd_signal, adjust=False).mean()
    result["macd_dif"] = dif
    result["macd_dea"] = dea
    result["macd_hist"] = 2 * (dif - dea)

    result["rsi"] = _rsi(close, params.rsi_period)

    boll_mid = working["close"].rolling(params.boll_period).mean()
    boll_std = working["close"].rolling(params.boll_period).std(ddof=params.boll_ddof)
    result["boll_mid"] = boll_mid
    result["boll_upper"] = boll_mid + params.boll_std * boll_std
    result["boll_lower"] = boll_mid - params.boll_std * boll_std

    result["atr"] = _atr(high, low, close, params.atr_period)
    result["obv"] = _obv(close, volume)
    result["adx"] = _adx(high, low, close, params.adx_period)
    return result


def rsi_last(closes, period: int = 14) -> float | None:
    """便捷函数：返回序列最后一个 RSI 值；数据不足返回 None。"""
    values = _rsi(np.asarray(closes, dtype=float), period)
    if len(values) == 0 or np.isnan(values[-1]):
        return None
    return float(values[-1])
