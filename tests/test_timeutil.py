"""时区处理测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from investment_assistant.timeutil import (
    SHANGHAI,
    ensure_shanghai,
    isoformat,
    now,
    parse_datetime,
    today,
)


def test_naive_datetime_is_interpreted_as_shanghai() -> None:
    value = ensure_shanghai(datetime(2026, 11, 18, 15, 0, 0))
    assert value.tzinfo == SHANGHAI
    assert value.utcoffset() == timedelta(hours=8)


def test_utc_is_converted_to_shanghai() -> None:
    value = ensure_shanghai(datetime(2026, 11, 18, 1, 30, tzinfo=UTC))
    assert value.hour == 9
    assert value.minute == 30
    assert value.utcoffset() == timedelta(hours=8)


def test_isoformat_contains_offset() -> None:
    text = isoformat(datetime(2026, 11, 18, 15, 0, 0))
    assert text == "2026-11-18T15:00:00+08:00"


def test_parse_datetime_roundtrip() -> None:
    original = datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI)
    parsed = parse_datetime(isoformat(original))
    assert parsed == original
    assert parsed.tzinfo == SHANGHAI


def test_now_and_today() -> None:
    current = now()
    assert current.tzinfo == SHANGHAI
    assert today() == current.date()
