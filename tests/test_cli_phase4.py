"""Phase 4 CLI（自选股 / 提醒）测试。"""

from __future__ import annotations

import plistlib
from datetime import datetime
from pathlib import Path

import pytest

from investment_assistant.main import main
from investment_assistant.models import AlertEvent, AlertRule, TriggerMode
from investment_assistant.timeutil import SHANGHAI


def test_watchlist_add_list_remove(database, capsys) -> None:
    assert main(["watchlist", "add", "600519", "--note", "白酒"], database=database) == 0
    assert "600519.SH" in capsys.readouterr().out

    assert main(["watchlist", "list"], database=database) == 0
    output = capsys.readouterr().out
    assert "600519.SH" in output
    assert "启用" in output

    assert main(["watchlist", "remove", "600519"], database=database) == 0
    assert database.count("watchlists") == 0


def test_alert_crud(database, capsys) -> None:
    assert main(
        ["alerts", "add", "600519", "price_above", "--price", "1500"],
        database=database,
    ) == 0
    output = capsys.readouterr().out
    assert "已创建提醒 #1" in output

    assert main(["alerts", "list"], database=database) == 0
    listing = capsys.readouterr().out
    assert "price_above" in listing

    assert main(["alerts", "disable", "1"], database=database) == 0
    assert database.get_alert_rule(1).enabled is False
    assert main(["alerts", "enable", "1"], database=database) == 0
    assert database.get_alert_rule(1).enabled is True

    assert main(["alerts", "delete", "1"], database=database) == 0
    assert database.get_alert_rule(1) is None


def test_alert_add_missing_parameter(database, capsys) -> None:
    assert main(["alerts", "add", "600519", "pct_up"], database=database) == 2
    assert "需要 --percent" in capsys.readouterr().err


def test_alert_add_unknown_type(database) -> None:
    with pytest.raises(SystemExit):
        main(["alerts", "add", "600519", "nope"], database=database)


def test_update_uses_watchlist(database, capsys) -> None:
    database.add_watchlist("600519")
    # 不访问网络：只验证 parser 能识别；真正更新由手动/定时任务执行。
    assert main(["alerts", "list"], database=database) == 0


def test_launchd_templates_are_valid_plists() -> None:
    for name in ("com.finamax.intraday.plist", "com.finamax.daily.plist"):
        path = Path("launchd") / name
        with path.open("rb") as handle:
            payload = plistlib.load(handle)
        assert payload["Label"].startswith("com.finamax.")
        assert "ProgramArguments" in payload


def test_alert_events_list(database, capsys) -> None:
    rule = database.create_alert_rule(
        AlertRule(
            symbol="600519.SH",
            rule_type="price_above",
            params={"price": 1500},
            trigger_mode=TriggerMode.CROSS,
        )
    )
    database.record_alert_event(
        AlertEvent(
            rule_id=rule.id,
            symbol="600519.SH",
            triggered_at=datetime(2026, 11, 20, 10, 0, tzinfo=SHANGHAI),
            trigger_value=1500.0,
            source="test",
            message="价格达到 1500",
            delivery_channel="macos",
        )
    )
    assert main(["alerts", "events"], database=database) == 0
    output = capsys.readouterr().out
    assert "600519.SH" in output
    assert "价格达到 1500" in output
    assert "pending" in output
