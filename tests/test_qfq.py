"""前复权序列测试。"""

from __future__ import annotations

import pandas as pd
import pytest

from investment_assistant.analysis.qfq import build_qfq_frame
from investment_assistant.data_sources.base import DataSourceError


def test_build_qfq_uses_factor_ratio() -> None:
    raw = pd.DataFrame(
        {
            "date": ["2026-01-01", "2026-01-02", "2026-01-03"],
            "open": [100.0, 110.0, 120.0],
            "high": [101.0, 111.0, 121.0],
            "low": [99.0, 109.0, 119.0],
            "close": [100.0, 110.0, 120.0],
            "volume": [1000, 2000, 3000],
            "amount": [100000, 220000, 360000],
        }
    )
    factors = pd.DataFrame(
        {
            "trade_date": ["2025-12-31", "2026-01-02"],
            "factor": [2.0, 2.2],
        }
    )
    result = build_qfq_frame(raw, factors)
    # 2026-01-01 使用 2.0 因子，最新因子 2.2 -> 100 * 2.0/2.2
    assert result["close"].iloc[0] == pytest.approx(100 * 2.0 / 2.2)
    assert result["close"].iloc[1] == pytest.approx(110.0)
    assert result["close"].iloc[2] == pytest.approx(120.0)
    assert result["open"].iloc[0] == pytest.approx(100 * 2.0 / 2.2)
    assert result["adjustment_factor"].iloc[0] == pytest.approx(2.0 / 2.2)


def test_build_qfq_requires_factors() -> None:
    raw = pd.DataFrame(
        {
            "date": ["2026-01-01"],
            "open": [1.0],
            "high": [1.0],
            "low": [1.0],
            "close": [1.0],
        }
    )
    with pytest.raises(DataSourceError):
        build_qfq_frame(raw, pd.DataFrame())


def test_build_qfq_requires_ohlc() -> None:
    raw = pd.DataFrame({"date": ["2026-01-01"], "close": [1.0]})
    factors = pd.DataFrame({"trade_date": ["2025-12-31"], "factor": [1.0]})
    with pytest.raises(DataSourceError):
        build_qfq_frame(raw, factors)


def test_build_qfq_with_real_fixture(fixtures_dir) -> None:
    raw = pd.read_csv(fixtures_dir / "real_daily_600519.csv")
    factors = pd.read_csv(fixtures_dir / "hfq_factors_600519.csv")
    result = build_qfq_frame(raw, factors)
    assert len(result) == len(raw)
    assert result["adjustment_factor"].iloc[-1] == pytest.approx(1.0)
    assert result["close"].iloc[-1] == pytest.approx(raw["close"].iloc[-1])
