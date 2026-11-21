"""行情采集、清洗和 retry 测试。"""

from __future__ import annotations

from datetime import datetime

import pytest

from investment_assistant.data_sources.base import DataSourceError
from investment_assistant.market.quotes import QuoteService
from investment_assistant.market.retry import RateLimiter, RetryPolicy
from investment_assistant.timeutil import SHANGHAI


def make_service(database, fake_source, calendar, clock):
    return QuoteService(
        database,
        fake_source,
        calendar,
        clock=lambda: clock,
        retry=RetryPolicy(attempts=1),
        limiter=RateLimiter(0),
    )


def test_update_stock_stores_quotes_and_factors(
    database, fake_source, trading_calendar
) -> None:
    clock = datetime(2026, 11, 18, 16, 0, tzinfo=SHANGHAI)
    result = make_service(database, fake_source, trading_calendar, clock).update_stock("600519")

    assert result.symbol == "600519.SH"
    assert result.rows == 5
    assert result.factors == 5
    assert result.last_date.isoformat() == "2026-11-18"
    assert database.count("market_quotes") == 5
    assert database.count("adjust_factors") == 5

    latest = database.latest_quote("600519.SH")
    assert latest.close == pytest.approx(1442.66)
    assert latest.pre_close == pytest.approx(1438.0)
    assert latest.pct_change == pytest.approx((1442.66 / 1438.0 - 1) * 100)
    assert latest.is_final is True
    assert latest.source == "akshare:sina-daily"

    first = database.get_quotes("600519.SH")[0]
    assert first.turnover_rate == pytest.approx(0.3188)


def test_update_stock_is_idempotent(database, fake_source, trading_calendar) -> None:
    clock = datetime(2026, 11, 18, 16, 0, tzinfo=SHANGHAI)
    service = make_service(database, fake_source, trading_calendar, clock)
    service.update_stock("600519")
    service.update_stock("600519")
    assert database.count("market_quotes") == 5
    assert database.count("adjust_factors") == 5


def test_daily_bar_before_close_is_not_final(database, fake_source, trading_calendar) -> None:
    clock = datetime(2026, 11, 18, 10, 0, tzinfo=SHANGHAI)
    make_service(database, fake_source, trading_calendar, clock).update_stock("600519")
    latest = database.latest_quote("600519.SH")
    assert latest.is_final is False


def test_update_index_patches_latest_day_with_snapshot(
    database, fake_source, trading_calendar
) -> None:
    clock = datetime(2026, 11, 18, 16, 0, tzinfo=SHANGHAI)
    result = make_service(database, fake_source, trading_calendar, clock).update_index("000001.SH")

    assert result.symbol == "000001.SH"
    assert result.rows == 5  # 4 根日线 + 1 根快照补丁
    assert result.last_date.isoformat() == "2026-11-18"
    latest = database.latest_quote("000001.SH")
    assert latest.timestamp.date().isoformat() == "2026-11-18"
    assert latest.close == pytest.approx(3590.0)
    assert latest.source == "sina:hq"


def test_refresh_snapshots(database, fake_source, trading_calendar) -> None:
    clock = datetime(2026, 11, 18, 16, 0, tzinfo=SHANGHAI)
    service = make_service(database, fake_source, trading_calendar, clock)
    quotes = service.refresh_snapshots(["600519.SH"])
    assert len(quotes) == 1
    assert quotes[0].frequency.value == "snapshot"
    assert quotes[0].timestamp.strftime("%H:%M:%S") == "15:34:59"


def test_retry_policy_exponential_backoff() -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def flaky() -> str:
        calls.append(1)
        if len(calls) < 3:
            raise DataSourceError("temporary")
        return "ok"

    policy = RetryPolicy(attempts=3, base_delay=0.5, max_delay=8, sleep=sleeps.append)
    assert policy.run(flaky) == "ok"
    assert sleeps == [0.5, 1.0]


def test_retry_policy_reraises_last_error() -> None:
    def always_fail() -> None:
        raise DataSourceError("boom")

    policy = RetryPolicy(attempts=2, base_delay=0.01, sleep=lambda _: None)
    with pytest.raises(DataSourceError):
        policy.run(always_fail)


def test_rate_limiter_waits() -> None:
    times = [0.0, 0.2, 0.5]
    sleeps: list[float] = []
    limiter = RateLimiter(1.0, clock=lambda: times.pop(0), sleep=sleeps.append)
    limiter.wait()
    limiter.wait()
    assert sleeps == [pytest.approx(0.8)]
