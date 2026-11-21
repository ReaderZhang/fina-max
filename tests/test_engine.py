"""预警引擎集成测试（离线）。"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from investment_assistant.alerts.engine import (
    AlertEngine,
    is_quote_stale,
    session_fraction,
)
from investment_assistant.market.calendar import TradingCalendar
from investment_assistant.market.retry import RetryPolicy
from investment_assistant.messaging.base import DeliveryResult
from investment_assistant.models import (
    AdjustFactor,
    AlertRule,
    DeliveryStatus,
    Exchange,
    Frequency,
    MarketQuote,
    SecurityType,
    Stock,
    TriggerMode,
)
from investment_assistant.storage.database import Database
from investment_assistant.timeutil import SHANGHAI

NOW = datetime(2026, 11, 18, 10, 30, tzinfo=SHANGHAI)


class FakeNotifier:
    def __init__(self, success: bool = True) -> None:
        self.name = "fake"
        self.success = success
        self.calls: list[tuple[str, str]] = []

    def send(self, title: str, message: str) -> DeliveryResult:
        self.calls.append((title, message))
        return DeliveryResult(self.success, self.name, None if self.success else "send failed")


def make_calendar() -> TradingCalendar:
    start = date(2026, 9, 1)
    dates = [
        start + timedelta(days=index)
        for index in range(120)
        if (start + timedelta(days=index)).weekday() < 5
    ]
    return TradingCalendar(dates)


def seed(database) -> None:
    database.upsert_stock(
        Stock(
            symbol="600519.SH",
            name="贵州茅台",
            exchange=Exchange.SH,
            security_type=SecurityType.STOCK,
        )
    )
    for index in range(60):
        day = date(2026, 11, 17) - timedelta(days=59 - index)
        database.upsert_quote(
            MarketQuote(
                symbol="600519.SH",
                timestamp=datetime.combine(day, time(15, 0), tzinfo=SHANGHAI),
                frequency=Frequency.DAILY,
                open=100,
                high=101,
                low=99,
                close=100,
                volume=1000,
                amount=100000,
                is_final=True,
                source="test:daily",
            )
        )
    database.upsert_adjust_factor(
        AdjustFactor(
            symbol="600519.SH",
            trade_date=date(2026, 1, 1),
            factor=1.0,
            source="test",
        )
    )
    database.upsert_quote(
        MarketQuote(
            symbol="600519.SH",
            timestamp=NOW,
            frequency=Frequency.SNAPSHOT,
            open=145,
            high=151,
            low=99,
            close=150,
            pre_close=100,
            pct_change=50,
            volume=1200,
            amount=200000,
            is_final=False,
            source="test:snapshot",
        )
    )


def make_rule(
    database,
    rule_type: str = "price_above",
    params: dict | None = None,
    mode: TriggerMode = TriggerMode.CROSS,
    last_state=None,
    cooldown: int = 0,
) -> AlertRule:
    return database.create_alert_rule(
        AlertRule(
            symbol="600519.SH",
            rule_type=rule_type,
            params=params or {"price": 120},
            trigger_mode=mode,
            last_state=last_state,
            cooldown_minutes=cooldown,
        )
    )


def make_engine(database, notifier=None, calendar=None) -> AlertEngine:
    return AlertEngine(
        database,
        calendar or make_calendar(),
        notifier or FakeNotifier(),
        stale_minutes=10,
        retry=RetryPolicy(attempts=1, sleep=lambda _: None),
    )


def test_price_above_triggers_and_records_event(database) -> None:
    seed(database)
    rule = make_rule(database, last_state=False)
    notifier = FakeNotifier()
    engine = make_engine(database, notifier)

    result = engine.run(now=NOW + timedelta(minutes=1))
    assert result.evaluated == 1
    assert result.triggered == 1
    assert result.delivered == 1
    assert len(result.events) == 1
    assert notifier.calls

    event = database.list_alert_events()[0]
    assert event.rule_id == rule.id
    assert event.delivery_status is DeliveryStatus.SENT
    assert event.delivery_channel == "fake"
    assert event.message

    updated = database.get_alert_rule(rule.id)
    assert updated.last_state is True
    assert updated.last_triggered_at is not None


def test_cross_does_not_repeat(database) -> None:
    seed(database)
    make_rule(database, last_state=False)
    engine = make_engine(database)

    engine.run(now=NOW + timedelta(minutes=1))
    second = engine.run(now=NOW + timedelta(minutes=2))
    assert second.triggered == 0
    assert database.count("alert_events") == 1


def test_condition_rule_cooldown(database) -> None:
    seed(database)
    make_rule(
        database,
        rule_type="pct_up",
        params={"percent": 5},
        mode=TriggerMode.CONDITION,
        cooldown=60,
    )
    engine = make_engine(database)

    first = engine.run(now=NOW + timedelta(minutes=1))
    assert first.triggered == 1
    second = engine.run(now=NOW + timedelta(minutes=2))
    assert second.triggered == 0
    assert any("冷却期" in reason for reason in second.skipped)
    assert database.count("alert_events") == 1


def test_stale_quote_is_skipped(database) -> None:
    seed(database)
    make_rule(database, last_state=False)
    engine = make_engine(database)
    result = engine.run(now=NOW + timedelta(hours=1))
    assert result.evaluated == 0
    assert result.triggered == 0
    assert any("行情过期" in reason for reason in result.skipped)
    assert database.count("alert_events") == 0


def test_cross_above_ma_uses_history(database) -> None:
    seed(database)
    make_rule(
        database,
        rule_type="cross_above_ma",
        params={"period": 20},
        mode=TriggerMode.CROSS,
        last_state=False,
    )
    result = make_engine(database).run(now=NOW + timedelta(minutes=1))
    assert result.triggered == 1
    event = database.list_alert_events()[0]
    assert "MA20" in (event.message or "")


def test_volume_spike_uses_session_fraction(database) -> None:
    seed(database)
    make_rule(
        database,
        rule_type="volume_spike",
        params={"multiplier": 2, "window": 20},
        mode=TriggerMode.CONDITION,
    )
    result = make_engine(database).run(now=NOW + timedelta(minutes=1))
    assert result.triggered == 1
    event = database.list_alert_events()[0]
    assert "折算基准" in (event.message or "")


def test_failed_delivery_can_be_retried(database) -> None:
    seed(database)
    make_rule(database, last_state=False)
    notifier = FakeNotifier(success=False)
    engine = make_engine(database, notifier)
    engine.run(now=NOW + timedelta(minutes=1))

    event = database.list_alert_events()[0]
    assert event.delivery_status is DeliveryStatus.FAILED

    notifier.success = True
    assert engine.retry_failed() == 1
    assert database.get_alert_event(event.id).delivery_status is DeliveryStatus.SENT


def test_session_fraction() -> None:
    calendar = make_calendar()

    def at(hour: int, minute: int) -> datetime:
        return datetime(2026, 11, 18, hour, minute, tzinfo=SHANGHAI)

    assert session_fraction(at(9, 0), calendar) == 0.0
    assert session_fraction(at(10, 30), calendar) == pytest.approx(0.25)
    assert session_fraction(at(12, 0), calendar) == pytest.approx(0.5)
    assert session_fraction(at(14, 0), calendar) == pytest.approx(180 / 240)
    assert session_fraction(at(15, 0), calendar) == 1.0
    assert session_fraction(datetime(2026, 11, 21, 10, 0, tzinfo=SHANGHAI), calendar) == 0.0


def test_is_quote_stale() -> None:
    quote = MarketQuote(
        symbol="600519.SH",
        timestamp=NOW,
        close=100,
        source="test",
    )
    assert is_quote_stale(quote, NOW + timedelta(minutes=5), 10) is False
    assert is_quote_stale(quote, NOW + timedelta(minutes=11), 10) is True


def test_rule_state_persists_across_database_reopen(database) -> None:
    seed(database)
    rule = make_rule(database, last_state=False)
    engine = make_engine(database)
    engine.run(now=NOW + timedelta(minutes=1))

    reopened = Database(database.path, schema_path="database/schema.sql")
    reloaded = reopened.get_alert_rule(rule.id)
    assert reloaded is not None
    assert reloaded.last_state is True
    assert reloaded.last_triggered_at is not None
