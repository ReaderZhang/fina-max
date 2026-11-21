"""统一时区处理：项目内部时间一律使用 Asia/Shanghai。"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


def now() -> datetime:
    """当前时间（带 Asia/Shanghai 时区）。"""
    return datetime.now(SHANGHAI)


def today() -> date:
    """当前交易日历日期（Asia/Shanghai）。"""
    return now().date()


def ensure_shanghai(value: datetime) -> datetime:
    """把 datetime 统一为带 Asia/Shanghai 时区的时间。

    无时区的时间按 Asia/Shanghai 解释；有时区的时间转换为 Asia/Shanghai。
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=SHANGHAI)
    return value.astimezone(SHANGHAI)


def isoformat(value: datetime) -> str:
    """输出带时区的 ISO 8601 字符串（秒级精度）。"""
    return ensure_shanghai(value).isoformat(timespec="seconds")


def parse_datetime(value: str) -> datetime:
    """解析 ISO 8601 字符串，并统一到 Asia/Shanghai。"""
    return ensure_shanghai(datetime.fromisoformat(value))
