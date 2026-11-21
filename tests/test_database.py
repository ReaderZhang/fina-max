"""数据库读写接口测试（全部离线）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from investment_assistant.models import (
    AdjustFactor,
    AlertEvent,
    AlertRule,
    ApiUsage,
    DeliveryStatus,
    Exchange,
    Frequency,
    MarketQuote,
    ResearchReport,
    SecurityType,
    Stock,
    TriggerMode,
)
from investment_assistant.storage.database import TABLES, Database
from investment_assistant.timeutil import SHANGHAI


@pytest.fixture
def db(tmp_path: Path, project_root: Path) -> Database:
    database = Database(tmp_path / "test.db", schema_path=project_root / "database" / "schema.sql")
    database.initialize()
    return database


def make_stock(**overrides) -> Stock:
    values = {
        "symbol": "600519.SH",
        "name": "贵州茅台",
        "exchange": Exchange.SH,
        "security_type": SecurityType.STOCK,
        "board": "主板",
        "industry": "白酒",
        "created_at": datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
        "updated_at": datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
    }
    values.update(overrides)
    return Stock(**values)


def make_quote(**overrides) -> MarketQuote:
    values = {
        "symbol": "600519.SH",
        "timestamp": datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
        "frequency": Frequency.DAILY,
        "open": 1400.0,
        "high": 1450.0,
        "low": 1390.0,
        "close": 1442.66,
        "pre_close": 1410.27,
        "pct_change": 2.3,
        "volume": 4177984.0,
        "amount": 5954834070.0,
        "turnover_rate": 0.33,
        "is_final": True,
        "source": "sina",
        "collected_at": datetime(2026, 11, 18, 15, 30, tzinfo=SHANGHAI),
    }
    values.update(overrides)
    return MarketQuote(**values)


def test_initialize_wal_and_busy_timeout(db: Database) -> None:
    info = db.info()
    assert info["journal_mode"] == "wal"
    assert info["busy_timeout_ms"] == 5000
    assert set(TABLES).issubset(set(info["tables"]))


def test_initialize_is_idempotent(db: Database) -> None:
    first = db.info()["tables"]
    second = db.initialize()["tables"]
    assert first == second
    assert db.count("stocks") == 0


def test_custom_busy_timeout(tmp_path: Path, project_root: Path) -> None:
    database = Database(
        tmp_path / "custom.db",
        schema_path=project_root / "database" / "schema.sql",
        busy_timeout_ms=2500,
    )
    info = database.initialize()
    assert info["busy_timeout_ms"] == 2500


def test_stock_roundtrip(db: Database) -> None:
    saved = db.upsert_stock(make_stock())
    assert saved.id is not None
    loaded = db.get_stock("600519.SH")
    assert loaded is not None
    assert loaded.name == "贵州茅台"
    assert loaded.exchange is Exchange.SH
    assert loaded.security_type is SecurityType.STOCK
    assert loaded.list_status.value == "上市"
    assert loaded.is_st is False
    assert loaded.created_at.tzinfo == SHANGHAI


def test_stock_upsert_updates_fields(db: Database) -> None:
    db.upsert_stock(make_stock())
    db.upsert_stock(make_stock(name="贵州茅台(更新)"))
    assert db.count("stocks") == 1
    assert db.get_stock("600519.SH").name == "贵州茅台(更新)"


def test_quote_upsert_deduplicates(db: Database) -> None:
    db.upsert_quote(make_quote())
    db.upsert_quote(make_quote(close=1450.0, is_final=False, source="sina-live"))

    assert db.count("market_quotes") == 1
    latest = db.latest_quote("600519.SH")
    assert latest is not None
    assert latest.close == 1450.0
    assert latest.is_final is False
    assert latest.source == "sina-live"


def test_quote_window_query(db: Database) -> None:
    first = datetime(2026, 11, 17, 15, 0, tzinfo=SHANGHAI)
    second = datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI)
    db.upsert_quote(make_quote(timestamp=first, close=1435.26))
    db.upsert_quote(make_quote(timestamp=second, close=1442.66))

    quotes = db.get_quotes("600519.SH")
    assert [quote.close for quote in quotes] == [1435.26, 1442.66]

    window = db.get_quotes("600519.SH", start=second, end=second)
    assert len(window) == 1
    assert window[0].close == 1442.66


def test_adjust_factor_upsert(db: Database) -> None:
    first = AdjustFactor(
        symbol="600519.SH",
        trade_date=datetime(2026, 6, 26).date(),
        factor=1.0,
        source="sina",
    )
    saved = db.upsert_adjust_factor(first)
    assert saved.factor == 1.0

    db.upsert_adjust_factor(
        AdjustFactor(
            symbol="600519.SH",
            trade_date=datetime(2026, 6, 26).date(),
            factor=1.05,
            source="sina",
        )
    )
    factors = db.get_adjust_factors("600519.SH")
    assert len(factors) == 1
    assert factors[0].factor == 1.05


def test_watchlist_crud(db: Database) -> None:
    item = db.add_watchlist("600519", note="白酒")
    assert item.symbol == "600519.SH"
    assert item.enabled is True
    assert db.count("watchlists") == 1

    assert db.set_watchlist_enabled("600519.SH", False) is True
    assert db.get_watchlist_item("600519.SH").enabled is False

    assert db.remove_watchlist("600519.SH") is True
    assert db.get_watchlist_item("600519.SH") is None
    assert db.remove_watchlist("600519.SH") is False


def test_alert_rule_crud(db: Database) -> None:
    rule = AlertRule(
        symbol="600519.SH",
        rule_type="price_above",
        params={"price": 1500},
        trigger_mode=TriggerMode.CROSS,
        cooldown_minutes=60,
    )
    saved = db.create_alert_rule(rule)
    assert saved.id is not None
    assert saved.params == {"price": 1500}

    assert len(db.list_alert_rules()) == 1
    assert db.list_alert_rules("600519.SH")[0].id == saved.id

    assert db.set_alert_rule_enabled(saved.id, False) is True
    assert db.get_alert_rule(saved.id).enabled is False

    triggered_at = datetime(2026, 11, 18, 15, 1, tzinfo=SHANGHAI)
    assert db.update_alert_rule_state(saved.id, {"active": True}, triggered_at) is True
    updated = db.get_alert_rule(saved.id)
    assert updated.last_state == {"active": True}
    assert updated.last_triggered_at == triggered_at

    assert db.delete_alert_rule(saved.id) is True
    assert db.get_alert_rule(saved.id) is None


def test_alert_event_and_delivery(db: Database) -> None:
    rule = db.create_alert_rule(
        AlertRule(
            symbol="600519.SH",
            rule_type="price_above",
            params={"price": 1500},
            trigger_mode=TriggerMode.CROSS,
        )
    )
    event = AlertEvent(
        rule_id=rule.id,
        symbol="600519.SH",
        trigger_value=1500.0,
        quote_timestamp=datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
        source="sina",
        message="价格突破 1500",
        delivery_channel="macos",
    )
    saved = db.record_alert_event(event)
    assert saved.id is not None
    assert saved.delivery_status is DeliveryStatus.PENDING

    delivered_at = datetime(2026, 11, 18, 15, 1, tzinfo=SHANGHAI)
    assert db.set_alert_event_delivery(saved.id, DeliveryStatus.SENT, delivered_at) is True
    reloaded = db.get_alert_event(saved.id)
    assert reloaded.delivery_status is DeliveryStatus.SENT
    assert reloaded.delivered_at == delivered_at

    events = db.list_alert_events()
    assert len(events) == 1
    assert events[0].message == "价格突破 1500"


def test_report_and_api_usage(db: Database) -> None:
    report = ResearchReport(
        report_type="market_brief",
        title="收盘总结",
        content="测试内容",
        model="deepseek-flash",
        data_snapshot={"trade_date": "2026-11-18"},
    )
    saved = db.save_report(report)
    assert saved.id is not None
    loaded = db.get_report(saved.id)
    assert loaded.data_snapshot == {"trade_date": "2026-11-18"}
    assert len(db.list_reports()) == 1

    usage = ApiUsage(
        model="deepseek-flash",
        task_type="market_brief",
        input_tokens_cache_hit=10,
        input_tokens_cache_miss=20,
        output_tokens=30,
        estimated_cost=0.001,
        related_report_id=saved.id,
    )
    saved_usage = db.record_api_usage(usage)
    assert saved_usage.id is not None
    assert saved_usage.related_report_id == saved.id
    assert len(db.list_api_usage()) == 1


def test_count_and_unknown_table(db: Database) -> None:
    assert db.count("stocks") == 0
    with pytest.raises(ValueError):
        db.count("not_a_table")


def test_news_table_exists_but_no_writer(db: Database) -> None:
    info = db.info()
    assert "news" in info["tables"]
    assert db.count("news") == 0


def test_quotes_sorted_by_timestamp(db: Database) -> None:
    later = datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI)
    earlier = later - timedelta(days=1)
    db.upsert_quote(make_quote(timestamp=later, close=1442.66))
    db.upsert_quote(make_quote(timestamp=earlier, close=1435.26))
    assert [q.close for q in db.get_quotes("600519.SH")] == [1435.26, 1442.66]
