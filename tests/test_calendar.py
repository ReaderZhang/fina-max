"""交易日历测试。"""

from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import pytest

from investment_assistant.market.calendar import TradingCalendar
from investment_assistant.timeutil import SHANGHAI


@pytest.fixture
def calendar(fixtures_dir) -> TradingCalendar:
    frame = pd.read_csv(fixtures_dir / "trade_calendar_2026.csv")
    return TradingCalendar(pd.to_datetime(frame["date"]).dt.date)


def test_trading_days(calendar: TradingCalendar) -> None:
    assert calendar.is_trading_day(date(2026, 11, 18))
    assert not calendar.is_trading_day(date(2026, 11, 14))  # 周六
    assert not calendar.is_trading_day(date(2026, 10, 1))  # 节假日


def test_latest_previous_next(calendar: TradingCalendar) -> None:
    assert calendar.latest_trading_day(date(2026, 11, 15)) == date(2026, 11, 13)
    assert calendar.latest_trading_day(date(2026, 11, 16)) == date(2026, 11, 16)
    assert calendar.previous_trading_day(date(2026, 11, 16)) == date(2026, 11, 13)
    assert calendar.next_trading_day(date(2026, 11, 13)) == date(2026, 11, 16)


def test_empty_calendar_rejected() -> None:
    with pytest.raises(ValueError):
        TradingCalendar([])


def test_trading_time(calendar: TradingCalendar) -> None:
    def at(hour: int, minute: int) -> datetime:
        return datetime(2026, 11, 18, hour, minute, tzinfo=SHANGHAI)

    assert calendar.is_trading_time(at(9, 30))
    assert calendar.is_trading_time(at(11, 30))
    assert not calendar.is_trading_time(at(12, 0))
    assert calendar.is_trading_time(at(13, 0))
    assert calendar.is_trading_time(at(15, 0))
    assert not calendar.is_trading_time(at(15, 1))
    assert not calendar.is_trading_time(datetime(2026, 11, 14, 10, 0, tzinfo=SHANGHAI))


def test_close_time(calendar: TradingCalendar) -> None:
    assert calendar.is_after_close(datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI))
    assert not calendar.is_after_close(datetime(2026, 11, 18, 14, 59, tzinfo=SHANGHAI))
    assert calendar.close_datetime(date(2026, 11, 18)).hour == 15


def test_from_source(fake_source) -> None:
    calendar = TradingCalendar.from_source(fake_source)
    assert calendar.latest_trading_day(date(2026, 11, 18)) == date(2026, 11, 18)
