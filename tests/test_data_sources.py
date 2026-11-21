"""数据源解析与清洗测试（离线 fixture）。"""

from __future__ import annotations

import pandas as pd
import pytest

from investment_assistant.data_sources.base import (
    DataSourceError,
    normalize_calendar_frame,
    normalize_daily_frame,
    normalize_factor_frame,
)
from investment_assistant.data_sources.sina import parse_sina_snapshot, to_sina_code


def test_parse_sina_snapshot(fixtures_dir) -> None:
    line = (fixtures_dir / "sina_hq_600519.txt").read_text(encoding="utf-8")
    snapshot = parse_sina_snapshot(line, symbol="600519.SH")
    assert snapshot.symbol == "600519.SH"
    assert snapshot.name == "贵州茅台"
    assert snapshot.price == pytest.approx(1442.66)
    assert snapshot.pre_close == pytest.approx(1410.27)
    assert snapshot.quote_date.isoformat() == "2026-11-18"
    assert snapshot.quote_time == "15:34:59"
    assert snapshot.source == "sina:hq"


def test_parse_sina_snapshot_infers_symbol(fixtures_dir) -> None:
    line = (fixtures_dir / "sina_hq_600519.txt").read_text(encoding="utf-8")
    snapshot = parse_sina_snapshot(line)
    assert snapshot.symbol == "600519.SH"


def test_parse_sina_snapshot_bad_line() -> None:
    with pytest.raises(DataSourceError):
        parse_sina_snapshot('var hq_str_sh600519="贵州茅台,1,2";')


def test_to_sina_code() -> None:
    assert to_sina_code("600519.SH") == "sh600519"
    assert to_sina_code("000001.SZ") == "sz000001"
    assert to_sina_code("430047.BJ") == "bj430047"


def test_normalize_daily_frame(fixtures_dir) -> None:
    frame = pd.read_csv(fixtures_dir / "stock_daily_600519.csv")
    normalized = normalize_daily_frame(frame)
    assert len(normalized) == 5
    assert list(normalized["date"].astype(str)) == sorted(normalized["date"].astype(str))
    assert normalized["turnover_rate"].iloc[0] == pytest.approx(0.3188)
    assert normalized["close"].iloc[-1] == pytest.approx(1442.66)


def test_normalize_daily_frame_drops_invalid_rows() -> None:
    frame = pd.DataFrame(
        {
            "date": ["2026-11-17", "2026-11-18", "2026-11-18"],
            "open": [1, -1, 2],
            "high": [2, 1, 3],
            "low": [0, 0, 1],
            "close": [1, -1, 2],
            "volume": [10, 10, 10],
            "amount": [100, 100, 100],
        }
    )
    normalized = normalize_daily_frame(frame)
    assert len(normalized) == 2
    assert [day.isoformat() for day in normalized["date"]] == ["2026-11-17", "2026-11-18"]
    assert (normalized["close"] > 0).all()


def test_normalize_daily_frame_empty() -> None:
    with pytest.raises(DataSourceError):
        normalize_daily_frame(pd.DataFrame())


def test_normalize_factor_frame(fixtures_dir) -> None:
    frame = pd.read_csv(fixtures_dir / "hfq_factors_600519.csv")
    normalized = normalize_factor_frame(frame)
    assert len(normalized) == 5
    assert normalized["factor"].iloc[-1] == pytest.approx(8.882513)
    assert normalized["trade_date"].is_monotonic_increasing


def test_normalize_calendar_frame(fixtures_dir) -> None:
    frame = pd.read_csv(fixtures_dir / "trade_calendar_2026.csv")
    normalized = normalize_calendar_frame(frame)
    assert len(normalized) == 8
    assert normalized["date"].iloc[0].isoformat() == "2026-10-08"


def test_normalize_factor_frame_missing_column() -> None:
    with pytest.raises(DataSourceError):
        normalize_factor_frame(pd.DataFrame({"date": ["2026-11-18"], "x": [1]}))


def test_parse_tencent_snapshot(fixtures_dir) -> None:
    from investment_assistant.data_sources.tencent import parse_tencent_snapshot

    line = (fixtures_dir / "tencent_hq_600519.txt").read_text(encoding="utf-8")
    snapshot = parse_tencent_snapshot(line, symbol="600519.SH")
    assert snapshot.symbol == "600519.SH"
    assert snapshot.name == "贵州茅台"
    assert snapshot.price == pytest.approx(1435.26)
    assert snapshot.high == pytest.approx(1437.69)
    assert snapshot.low == pytest.approx(1394.0)
    assert snapshot.volume == pytest.approx(4_178_000)
    assert snapshot.amount == pytest.approx(5_954_830_000)
    assert snapshot.quote_date.isoformat() == "2026-11-13"
    assert snapshot.quote_time == "16:14:55"
    assert snapshot.source == "tencent:hq"


def test_fallback_snapshot_source() -> None:
    from investment_assistant.data_sources.base import DataSourceError
    from investment_assistant.data_sources.tencent import FallbackSnapshotSource

    class Failing:
        name = "failing"

        def fetch_snapshots(self, symbols):
            raise DataSourceError("primary down")

    class Working:
        name = "working"

        def fetch_snapshots(self, symbols):
            return ["fallback-result"]

    fallback = FallbackSnapshotSource(Failing(), Working())
    assert fallback.fetch_snapshots(["600519.SH"]) == ["fallback-result"]

    with pytest.raises(DataSourceError):
        FallbackSnapshotSource(Failing(), Failing()).fetch_snapshots(["600519.SH"])
