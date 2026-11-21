"""预警规则定义与判断（纯函数，不访问数据库/网络）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from investment_assistant.models import AlertRule, MarketQuote

# 规则类型 -> 触发方式（与 PRD 3.4 一致）
RULE_MODES: dict[str, str] = {
    "price_above": "cross",
    "price_below": "cross",
    "pct_up": "condition",
    "pct_down": "condition",
    "cross_above_ma": "cross",
    "cross_below_ma": "cross",
    "volume_spike": "condition",
    "rsi_above": "cross",
    "rsi_below": "cross",
}


class RuleError(ValueError):
    """规则参数或类型不合法。"""


@dataclass(frozen=True)
class RuleContext:
    """规则判断需要的上下文。"""

    quote: MarketQuote
    ma_value: float | None = None
    rsi_value: float | None = None
    average_volume: float | None = None
    session_fraction: float = 1.0


@dataclass(frozen=True)
class RuleSignal:
    triggered: bool
    state: bool | None
    value: float | None
    message: str


def _param(rule: AlertRule, key: str, default: Any = None) -> Any:
    value = rule.params.get(key, default)
    if value is None:
        raise RuleError(f"{rule.rule_type} 缺少参数 {key}")
    return value


def _mode(rule: AlertRule) -> str:
    expected = RULE_MODES.get(rule.rule_type)
    if expected is None:
        raise RuleError(f"未知规则类型：{rule.rule_type}")
    actual = rule.trigger_mode.value
    if actual != expected:
        raise RuleError(f"{rule.rule_type} 的触发方式应为 {expected}，实际为 {actual}")
    return expected


def _cross_triggered(state: bool | None, last_state: Any) -> bool:
    if state is None:
        return False
    if not isinstance(last_state, bool):
        return False
    return state and not last_state


def evaluate_rule(rule: AlertRule, context: RuleContext) -> RuleSignal:
    """判断一条规则，返回当前状态、触发结果和说明。"""
    mode = _mode(rule)
    quote = context.quote
    close = float(quote.close)

    if rule.rule_type == "price_above":
        price = float(_param(rule, "price"))
        state = close >= price
        message = f"{quote.symbol} 价格 {close:.2f} 达到/高于 {price:.2f}"
        value = close
    elif rule.rule_type == "price_below":
        price = float(_param(rule, "price"))
        state = close <= price
        message = f"{quote.symbol} 价格 {close:.2f} 达到/低于 {price:.2f}"
        value = close
    elif rule.rule_type == "pct_up":
        percent = float(_param(rule, "percent"))
        pct = quote.pct_change
        state = pct is not None and float(pct) >= percent
        message = f"{quote.symbol} 涨幅 {pct:+.2f}% 达到 {percent:.2f}%"
        value = float(pct) if pct is not None else None
    elif rule.rule_type == "pct_down":
        percent = float(_param(rule, "percent"))
        pct = quote.pct_change
        state = pct is not None and float(pct) <= -percent
        message = f"{quote.symbol} 跌幅 {pct:+.2f}% 达到 -{percent:.2f}%"
        value = float(pct) if pct is not None else None
    elif rule.rule_type in ("cross_above_ma", "cross_below_ma"):
        period = int(rule.params.get("period", 20))
        ma = context.ma_value
        if ma is None:
            return RuleSignal(False, None, close, f"{quote.symbol} MA{period} 数据不足")
        if rule.rule_type == "cross_above_ma":
            state = close >= ma
            message = f"{quote.symbol} 价格 {close:.2f} 突破 MA{period} {ma:.2f}"
        else:
            state = close <= ma
            message = f"{quote.symbol} 价格 {close:.2f} 跌破 MA{period} {ma:.2f}"
        value = close
    elif rule.rule_type == "volume_spike":
        multiplier = float(_param(rule, "multiplier", 2.0))
        window = int(rule.params.get("window", 20))
        average = context.average_volume
        if average is None or average <= 0 or context.session_fraction <= 0:
            return RuleSignal(False, None, quote.volume, "成交量基准或交易进度不足")
        expected = average * context.session_fraction
        volume = float(quote.volume or 0)
        ratio = volume / expected if expected > 0 else None
        state = ratio is not None and ratio >= multiplier
        message = (
            f"{quote.symbol} 成交量 {volume:,.0f} 为折算基准的 "
            f"{ratio:.2f} 倍（阈值 {multiplier:.2f}，{window} 日均量）"
            if ratio is not None
            else "成交量数据不足"
        )
        value = ratio
    elif rule.rule_type in ("rsi_above", "rsi_below"):
        threshold = float(_param(rule, "threshold"))
        rsi = context.rsi_value
        if rsi is None:
            return RuleSignal(False, None, None, f"{quote.symbol} RSI 数据不足")
        state = rsi >= threshold if rule.rule_type == "rsi_above" else rsi <= threshold
        direction = "高于" if rule.rule_type == "rsi_above" else "低于"
        message = f"{quote.symbol} RSI {rsi:.2f} {direction} {threshold:.2f}"
        value = rsi
    else:  # pragma: no cover - _mode 已校验
        raise RuleError(f"未知规则类型：{rule.rule_type}")

    triggered = _cross_triggered(state, rule.last_state) if mode == "cross" else bool(state)
    return RuleSignal(triggered=triggered, state=state, value=value, message=message)
