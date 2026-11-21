"""derived 结构化结果测试。"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from investment_assistant.analysis.derived import build_derived
from investment_assistant.analysis.technical import compute_indicators


def trend_frame(rows: int = 300) -> pd.DataFrame:
    close = np.linspace(100.0, 200.0, rows)
    return pd.DataFrame(
        {
            "date": pd.date_range("2025-01-01", periods=rows, freq="D"),
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": np.full(rows, 1000.0),
        }
    )


def test_derived_has_all_prompt_fields() -> None:
    frame = trend_frame()
    indicators = compute_indicators(frame)
    derived = build_derived(frame, indicators)

    expected_keys = {
        "ma_alignment",
        "price_vs_ma",
        "macd_cross",
        "rsi_zone",
        "boll_position",
        "atr_pct",
        "volume_ratio_20d",
        "obv_trend_20d",
        "adx_strength",
        "returns",
        "high_low",
        "support_levels",
        "resistance_levels",
    }
    assert set(derived) == expected_keys
    assert derived["ma_alignment"].startswith("MA5 > MA10 > MA20 > MA60")
    assert derived["returns"]["5d"] is not None
    assert derived["returns"]["250d"] is not None  # 300 根 > 251 根
    assert derived["high_low"]["high_250d"] is not None
    assert derived["atr_pct"] is not None and derived["atr_pct"] > 0
    assert derived["obv_trend_20d"] == "up"
    assert derived["adx_strength"] == "strong_trend"
    assert derived["support_levels"]
    assert derived["resistance_levels"]
    for level in derived["support_levels"] + derived["resistance_levels"]:
        assert set(level) == {"price", "basis"}
        assert level["price"] > 0
        assert level["basis"]


def test_derived_with_insufficient_history_does_not_fake_values() -> None:
    frame = trend_frame(rows=60)
    indicators = compute_indicators(frame)
    derived = build_derived(frame, indicators)
    assert derived["price_vs_ma"]["ma250_pct"] is None
    assert derived["high_low"]["high_250d"] is None
    assert derived["returns"]["60d"] is None  # 需要 61 根
    assert derived["returns"]["250d"] is None


def test_derived_length_mismatch() -> None:
    frame = trend_frame(60)
    indicators = compute_indicators(frame)
    with pytest.raises(ValueError):
        build_derived(frame, indicators.tail(10))


def test_flat_rsi_zone() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.date_range("2025-01-01", periods=60, freq="D"),
            "open": np.full(60, 10.0),
            "high": np.full(60, 10.0),
            "low": np.full(60, 10.0),
            "close": np.full(60, 10.0),
            "volume": np.full(60, 1000.0),
        }
    )
    derived = build_derived(frame, compute_indicators(frame))
    assert derived["rsi_zone"] == "oversold"
    assert derived["boll_position"] in {"below_lower", "between_mid_lower"}
