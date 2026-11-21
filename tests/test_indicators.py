"""技术指标测试。

- MA / RSI / ATR / ADX / OBV 与 TA-Lib 对两只真实股票样本逐值对照。
- MACD 采用通达信式 EMA（以首个值为种子），因此不直接与 TA-Lib 对照；
  用显式递归实现做公式校验，误差范围 1e-9。
- 布林带采用样本标准差（ddof=1，对应通达信 STD）；用 pandas 公式校验。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from investment_assistant.analysis.technical import (
    IndicatorError,
    IndicatorParams,
    compute_indicators,
)

TOLERANCE = 1e-8


def load_real(fixtures_dir, code: str) -> pd.DataFrame:
    frame = pd.read_csv(fixtures_dir / f"real_daily_{code}.csv")
    frame["date"] = pd.to_datetime(frame["date"]).dt.normalize()
    return frame


@pytest.mark.parametrize("code", ["600519", "000001"])
def test_cross_check_with_talib(fixtures_dir, code: str) -> None:
    talib = pytest.importorskip("talib")
    frame = load_real(fixtures_dir, code)
    indicators = compute_indicators(frame)
    close = frame["close"].to_numpy(dtype=float)
    high = frame["high"].to_numpy(dtype=float)
    low = frame["low"].to_numpy(dtype=float)
    volume = frame["volume"].to_numpy(dtype=float)

    np.testing.assert_allclose(
        indicators["ma5"].to_numpy(), talib.SMA(close, 5), equal_nan=True, atol=TOLERANCE
    )
    np.testing.assert_allclose(
        indicators["ma20"].to_numpy(), talib.SMA(close, 20), equal_nan=True, atol=TOLERANCE
    )
    np.testing.assert_allclose(
        indicators["rsi"].to_numpy(), talib.RSI(close, 14), equal_nan=True, atol=TOLERANCE
    )
    np.testing.assert_allclose(
        indicators["atr"].to_numpy(),
        talib.ATR(high, low, close, 14),
        equal_nan=True,
        atol=TOLERANCE,
    )
    np.testing.assert_allclose(
        indicators["adx"].to_numpy(),
        talib.ADX(high, low, close, 14),
        equal_nan=True,
        atol=TOLERANCE,
    )
    np.testing.assert_allclose(
        indicators["obv"].to_numpy(),
        talib.OBV(close, volume),
        equal_nan=True,
        atol=1e-6,
    )


@pytest.mark.parametrize("code", ["600519", "000001"])
def test_macd_formula(fixtures_dir, code: str) -> None:
    frame = load_real(fixtures_dir, code)
    indicators = compute_indicators(frame)
    close = frame["close"].to_numpy(dtype=float)

    def ema(values: np.ndarray, period: int) -> np.ndarray:
        alpha = 2.0 / (period + 1.0)
        result = np.empty(len(values), dtype=float)
        result[0] = values[0]
        for index in range(1, len(values)):
            result[index] = alpha * values[index] + (1 - alpha) * result[index - 1]
        return result

    dif = ema(close, 12) - ema(close, 26)
    dea = ema(dif, 9)
    np.testing.assert_allclose(indicators["macd_dif"].to_numpy(), dif, atol=1e-9)
    np.testing.assert_allclose(indicators["macd_dea"].to_numpy(), dea, atol=1e-9)
    np.testing.assert_allclose(
        indicators["macd_hist"].to_numpy(), 2 * (dif - dea), atol=1e-9
    )


def test_macd_hist_is_double_difference() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=60, freq="D"),
            "open": np.linspace(10, 20, 60),
            "high": np.linspace(11, 21, 60),
            "low": np.linspace(9, 19, 60),
            "close": np.linspace(10, 20, 60),
            "volume": np.full(60, 1000.0),
        }
    )
    indicators = compute_indicators(frame)
    np.testing.assert_allclose(
        indicators["macd_hist"].to_numpy(),
        2
        * (
            indicators["macd_dif"].to_numpy()
            - indicators["macd_dea"].to_numpy()
        ),
    )


def test_bollinger_uses_sample_std() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=40, freq="D"),
            "open": np.arange(40, dtype=float) + 10,
            "high": np.arange(40, dtype=float) + 11,
            "low": np.arange(40, dtype=float) + 9,
            "close": np.arange(40, dtype=float) + 10,
            "volume": np.full(40, 1000.0),
        }
    )
    indicators = compute_indicators(frame)
    expected_mid = frame["close"].rolling(20).mean()
    expected_std = frame["close"].rolling(20).std(ddof=1)
    np.testing.assert_allclose(indicators["boll_mid"], expected_mid, equal_nan=True)
    np.testing.assert_allclose(
        indicators["boll_upper"], expected_mid + 2 * expected_std, equal_nan=True
    )
    np.testing.assert_allclose(
        indicators["boll_lower"], expected_mid - 2 * expected_std, equal_nan=True
    )


def test_warmup_is_nan() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=5, freq="D"),
            "open": [1, 2, 3, 4, 5],
            "high": [2, 3, 4, 5, 6],
            "low": [0, 1, 2, 3, 4],
            "close": [1, 2, 3, 4, 5],
            "volume": [10, 10, 10, 10, 10],
        }
    )
    indicators = compute_indicators(frame)
    assert indicators["ma250"].isna().all()
    assert indicators["rsi"].isna().all()
    assert indicators["atr"].isna().all()
    assert indicators["adx"].isna().all()


def test_invalid_input() -> None:
    with pytest.raises(IndicatorError):
        compute_indicators(pd.DataFrame())
    with pytest.raises(IndicatorError):
        compute_indicators(pd.DataFrame({"date": ["2026-01-01"], "close": [1.0]}))


def test_params_validation() -> None:
    with pytest.raises(IndicatorError):
        IndicatorParams(ma_periods=(0, 5))
    with pytest.raises(IndicatorError):
        IndicatorParams(macd_fast=26, macd_slow=12)
    with pytest.raises(IndicatorError):
        IndicatorParams(boll_std=0)
