"""交易日历与交易时段。"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from datetime import date, datetime, time

from investment_assistant.data_sources.base import MarketDataSource, normalize_calendar_frame
from investment_assistant.timeutil import SHANGHAI, ensure_shanghai, now

MORNING_START = time(9, 30)
MORNING_END = time(11, 30)
AFTERNOON_START = time(13, 0)
AFTERNOON_END = time(15, 0)
CLOSE_TIME = time(15, 0)


class TradingCalendar:
    """基于交易日列表的日历；不访问网络。"""

    def __init__(self, dates: Iterable[date]) -> None:
        self._dates = sorted(set(dates))
        if not self._dates:
            raise ValueError("交易日历不能为空")

    @classmethod
    def from_source(cls, source: MarketDataSource) -> TradingCalendar:
        frame = source.fetch_trade_calendar()
        normalized = normalize_calendar_frame(frame)
        return cls(normalized["date"].tolist())

    @property
    def dates(self) -> list[date]:
        return list(self._dates)

    def is_trading_day(self, day: date) -> bool:
        index = bisect_left(self._dates, day)
        return index < len(self._dates) and self._dates[index] == day

    def latest_trading_day(self, day: date | None = None) -> date:
        target = day or now().date()
        index = bisect_right(self._dates, target) - 1
        if index < 0:
            raise ValueError(f"交易日历中没有不晚于 {target} 的交易日")
        return self._dates[index]

    def previous_trading_day(self, day: date) -> date:
        index = bisect_left(self._dates, day) - 1
        if index < 0:
            raise ValueError(f"交易日历中没有早于 {day} 的交易日")
        return self._dates[index]

    def next_trading_day(self, day: date) -> date:
        index = bisect_right(self._dates, day)
        if index >= len(self._dates):
            raise ValueError(f"交易日历中没有晚于 {day} 的交易日")
        return self._dates[index]

    def is_trading_time(self, moment: datetime) -> bool:
        local = ensure_shanghai(moment)
        if not self.is_trading_day(local.date()):
            return False
        current = local.time()
        return (MORNING_START <= current <= MORNING_END) or (
            AFTERNOON_START <= current <= AFTERNOON_END
        )

    def is_after_close(self, moment: datetime) -> bool:
        local = ensure_shanghai(moment)
        return self.is_trading_day(local.date()) and local.time() >= CLOSE_TIME

    def close_datetime(self, day: date) -> datetime:
        return datetime.combine(day, CLOSE_TIME, tzinfo=SHANGHAI)
