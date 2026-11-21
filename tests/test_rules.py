"""预警规则判断测试。"""

from __future__ import annotations

from datetime import datetime

import pytest

from investment_assistant.alerts.rules import RuleContext, RuleError, evaluate_rule
from investment_assistant.models import (
    AlertRule,
    Frequency,
    MarketQuote,
    TriggerMode,
)
from investment_assistant.timeutil import SHANGHAI


def quote(price: float = 150.0, pct: float | None = 5.0, volume: float = 1200) -> MarketQuote:
    return MarketQuote(
        symbol="600519.SH",
        timestamp=datetime(2026, 11, 18, 10, 30, tzinfo=SHANGHAI),
        frequency=Frequency.SNAPSHOT,
        open=145.0,
        high=max(price, 150.0),
        low=140.0,
        close=price,
        pre_close=100.0,
        pct_change=pct,
        volume=volume,
        amount=1000000,
        is_final=False,
        source="sina:hq",
    )


def rule(rule_type: str, params: dict, mode: TriggerMode, last_state=None, cooldown=0) -> AlertRule:
    return AlertRule(
        symbol="600519.SH",
        rule_type=rule_type,
        params=params,
        trigger_mode=mode,
        last_state=last_state,
        cooldown_minutes=cooldown,
    )


def context(**overrides) -> RuleContext:
    values = {
        "quote": quote(),
        "ma_value": 120.0,
        "rsi_value": 75.0,
        "average_volume": 1000.0,
        "session_fraction": 0.5,
    }
    values.update(overrides)
    return RuleContext(**values)


def test_price_above_cross_first_observation_does_not_trigger() -> None:
    signal = evaluate_rule(
        rule("price_above", {"price": 120}, TriggerMode.CROSS, last_state=None), context()
    )
    assert signal.state is True
    assert signal.triggered is False


def test_price_above_cross_triggers_on_transition() -> None:
    signal = evaluate_rule(
        rule("price_above", {"price": 120}, TriggerMode.CROSS, last_state=False), context()
    )
    assert signal.triggered is True
    assert signal.value == 150.0


def test_price_above_cross_does_not_repeat() -> None:
    signal = evaluate_rule(
        rule("price_above", {"price": 120}, TriggerMode.CROSS, last_state=True), context()
    )
    assert signal.triggered is False


def test_price_below_cross() -> None:
    signal = evaluate_rule(
        rule("price_below", {"price": 160}, TriggerMode.CROSS, last_state=False),
        context(quote=quote(price=150)),
    )
    assert signal.state is True
    assert signal.triggered is True


def test_pct_up_and_down_condition() -> None:
    up = evaluate_rule(rule("pct_up", {"percent": 3}, TriggerMode.CONDITION), context())
    assert up.state is True and up.triggered is True
    down = evaluate_rule(
        rule("pct_down", {"percent": 3}, TriggerMode.CONDITION),
        context(quote=quote(pct=-4.0)),
    )
    assert down.state is True and down.triggered is True


def test_cross_above_ma() -> None:
    signal = evaluate_rule(
        rule("cross_above_ma", {"period": 20}, TriggerMode.CROSS, last_state=False),
        context(ma_value=120.0),
    )
    assert signal.state is True
    assert signal.triggered is True
    assert "MA20" in signal.message


def test_cross_below_ma() -> None:
    signal = evaluate_rule(
        rule("cross_below_ma", {"period": 20}, TriggerMode.CROSS, last_state=False),
        context(quote=quote(price=110.0), ma_value=120.0),
    )
    assert signal.state is True
    assert signal.triggered is True


def test_volume_spike_uses_session_fraction() -> None:
    signal = evaluate_rule(
        rule("volume_spike", {"multiplier": 2, "window": 20}, TriggerMode.CONDITION),
        context(average_volume=1000.0, session_fraction=0.5),
    )
    assert signal.state is True
    assert signal.triggered is True
    assert signal.value == pytest.approx(2.4)


def test_volume_spike_no_progress_does_not_trigger() -> None:
    signal = evaluate_rule(
        rule("volume_spike", {"multiplier": 2}, TriggerMode.CONDITION),
        context(session_fraction=0.0),
    )
    assert signal.state is None
    assert signal.triggered is False


def test_rsi_above_and_below() -> None:
    above = evaluate_rule(
        rule("rsi_above", {"threshold": 70}, TriggerMode.CROSS, last_state=False),
        context(rsi_value=75.0),
    )
    assert above.state is True and above.triggered is True
    below = evaluate_rule(
        rule("rsi_below", {"threshold": 30}, TriggerMode.CROSS, last_state=False),
        context(rsi_value=25.0),
    )
    assert below.state is True and below.triggered is True


def test_ma_data_missing_does_not_trigger() -> None:
    signal = evaluate_rule(
        rule("cross_above_ma", {"period": 20}, TriggerMode.CROSS, last_state=False),
        context(ma_value=None),
    )
    assert signal.state is None
    assert signal.triggered is False


def test_invalid_rule_type_and_mode() -> None:
    with pytest.raises(RuleError):
        evaluate_rule(
            rule("not_exists", {}, TriggerMode.CROSS),
            context(),
        )
    with pytest.raises(RuleError):
        evaluate_rule(
            rule("price_above", {"price": 1}, TriggerMode.CONDITION),
            context(),
        )


def test_missing_parameter() -> None:
    with pytest.raises(RuleError):
        evaluate_rule(rule("price_above", {}, TriggerMode.CROSS), context())
