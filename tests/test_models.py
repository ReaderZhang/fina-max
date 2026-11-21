"""Pydantic 模型测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from investment_assistant.models import (
    AlertEvent,
    AlertRule,
    ApiUsage,
    DeliveryStatus,
    Exchange,
    Frequency,
    MarketQuote,
    News,
    ResearchReport,
    Stock,
    TechnicalIndicator,
    TriggerMode,
    WatchlistItem,
)
from investment_assistant.timeutil import SHANGHAI


def test_stock_normalizes_naive_datetime() -> None:
    stock = Stock(
        symbol="600519.SH",
        name="贵州茅台",
        exchange=Exchange.SH,
        created_at=datetime(2026, 11, 18, 15, 0),
        updated_at=datetime(2026, 11, 18, 15, 0),
    )
    assert stock.created_at.tzinfo == SHANGHAI
    assert stock.security_type.value == "stock"


def test_stock_rejects_invalid_symbol() -> None:
    with pytest.raises(ValidationError):
        Stock(symbol="600519", name="贵州茅台", exchange=Exchange.SH)


def test_stock_rejects_exchange_mismatch() -> None:
    with pytest.raises(ValidationError):
        Stock(symbol="600519.SH", name="贵州茅台", exchange=Exchange.SZ)


def test_market_quote_parses_enum_and_bool() -> None:
    quote = MarketQuote(
        symbol="600519.SH",
        timestamp=datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
        frequency="daily",
        close=1442.66,
        is_final=0,
        source="sina",
    )
    assert quote.frequency is Frequency.DAILY
    assert quote.is_final is False
    assert quote.timestamp.tzinfo == SHANGHAI


def test_market_quote_requires_close() -> None:
    with pytest.raises(ValidationError):
        MarketQuote(
            symbol="600519.SH",
            timestamp=datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
            source="sina",
        )


def test_alert_rule_last_state_and_params() -> None:
    rule = AlertRule(
        symbol="600519.SH",
        rule_type="price_above",
        params={"price": 1500},
        trigger_mode=TriggerMode.CROSS,
        last_state={"active": False},
        cooldown_minutes=60,
    )
    assert rule.params["price"] == 1500
    assert rule.last_state == {"active": False}
    assert rule.trigger_mode is TriggerMode.CROSS


def test_alert_event_defaults_pending() -> None:
    event = AlertEvent(
        rule_id=1,
        symbol="600519.SH",
        trigger_value=1500.0,
        quote_timestamp=datetime(2026, 11, 18, 15, 0, tzinfo=UTC),
    )
    assert event.delivery_status is DeliveryStatus.PENDING
    assert event.quote_timestamp is not None
    assert event.quote_timestamp.utcoffset() == timedelta(hours=8)


def test_report_and_api_usage() -> None:
    report = ResearchReport(
        report_type="market_brief",
        title="收盘总结",
        content="内容",
        model="deepseek-flash",
        data_snapshot={"trade_date": "2026-11-18"},
    )
    assert report.model == "deepseek-flash"
    usage = ApiUsage(
        model="deepseek-flash",
        task_type="market_brief",
        input_tokens_cache_hit=100,
        input_tokens_cache_miss=200,
        output_tokens=300,
        estimated_cost=0.01,
        related_report_id=1,
    )
    assert usage.output_tokens == 300


def test_technical_indicator_and_watchlist() -> None:
    indicator = TechnicalIndicator(
        symbol="600519.SH",
        timestamp=datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
        ma20=1400.0,
    )
    assert indicator.params_version == "v1"
    item = WatchlistItem(symbol="600519.SH", note="白酒")
    assert item.enabled is True


def test_news_model() -> None:
    news = News(
        title="测试新闻",
        source="测试来源",
        related_symbols=["600519.SH"],
        published_at=datetime(2026, 11, 18, 8, 0, tzinfo=SHANGHAI),
    )
    assert news.related_symbols == ["600519.SH"]
    assert news.published_at is not None
