"""预警执行引擎：读数据库、判断规则、记录事件、推送。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

import pandas as pd

from investment_assistant.alerts.rules import RuleContext, RuleError, evaluate_rule
from investment_assistant.analysis.qfq import build_qfq_frame
from investment_assistant.analysis.technical import rsi_last
from investment_assistant.market.calendar import TradingCalendar
from investment_assistant.market.retry import RetryPolicy
from investment_assistant.messaging.base import DeliveryResult, Notifier
from investment_assistant.models import (
    AlertEvent,
    AlertRule,
    DeliveryStatus,
    Frequency,
    MarketQuote,
)
from investment_assistant.storage.database import Database
from investment_assistant.timeutil import ensure_shanghai, isoformat, now

logger = logging.getLogger(__name__)

VOLUME_WINDOW = 20
RSI_PERIOD = 14


@dataclass
class AlertRunResult:
    evaluated: int = 0
    triggered: int = 0
    delivered: int = 0
    failed: int = 0
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    events: list[AlertEvent] = field(default_factory=list)


def session_fraction(moment: datetime, calendar: TradingCalendar) -> float:
    """盘中已交易时长占全天 240 分钟的比例（0–1）。"""
    local = ensure_shanghai(moment)
    if not calendar.is_trading_day(local.date()):
        return 0.0
    current = local.time()
    morning_start = time(9, 30)
    morning_end = time(11, 30)
    afternoon_start = time(13, 0)
    afternoon_end = time(15, 0)
    if current < morning_start:
        return 0.0
    if current <= morning_end:
        elapsed = (current.hour * 60 + current.minute) - (9 * 60 + 30)
    elif current < afternoon_start:
        elapsed = 120
    elif current <= afternoon_end:
        elapsed = 120 + (current.hour * 60 + current.minute) - 13 * 60
    else:
        elapsed = 240
    return max(0.0, min(1.0, elapsed / 240))


def is_quote_stale(
    quote: MarketQuote,
    moment: datetime,
    stale_minutes: int,
) -> bool:
    age = ensure_shanghai(moment) - ensure_shanghai(quote.timestamp)
    return age > timedelta(minutes=stale_minutes)


class AlertEngine:
    def __init__(
        self,
        database: Database,
        calendar: TradingCalendar,
        notifier: Notifier,
        *,
        stale_minutes: int = 10,
        retry: RetryPolicy | None = None,
        clock=now,
    ) -> None:
        self.database = database
        self.calendar = calendar
        self.notifier = notifier
        self.stale_minutes = stale_minutes
        self.retry = retry or RetryPolicy(attempts=2, base_delay=0.5, max_delay=2.0)
        self._clock = clock

    def run(
        self,
        symbols: list[str] | None = None,
        now: datetime | None = None,
    ) -> AlertRunResult:
        current = ensure_shanghai(now or self._clock())
        result = AlertRunResult()
        rules = [rule for rule in self.database.list_alert_rules() if rule.enabled]
        if symbols is not None:
            allowed = set(symbols)
            rules = [rule for rule in rules if rule.symbol in allowed]

        for rule in rules:
            try:
                self._process_rule(rule, current, result)
            except Exception as exc:
                result.errors.append(
                    f"规则 {rule.id} ({rule.symbol})：{type(exc).__name__}: {exc}"
                )
                logger.warning("预警规则 %s 执行失败：%s", rule.id, exc)
        return result

    def _process_rule(self, rule: AlertRule, current: datetime, result: AlertRunResult) -> None:
        quote = self.database.latest_quote(rule.symbol)
        if quote is None:
            result.skipped.append(f"{rule.symbol} 没有行情")
            return
        if is_quote_stale(quote, current, self.stale_minutes):
            result.skipped.append(
                f"{rule.symbol} 行情过期（{isoformat(quote.timestamp)}，"
                f"阈值 {self.stale_minutes} 分钟）"
            )
            return

        try:
            context = self._build_context(rule, quote, current)
            signal = evaluate_rule(rule, context)
        except RuleError as exc:
            result.errors.append(f"规则 {rule.id}：{exc}")
            return

        result.evaluated += 1
        if signal.triggered and not self._cooldown_ok(rule, current):
            result.skipped.append(f"{rule.symbol} 规则 {rule.id} 处于冷却期")
            self.database.update_alert_rule_last_state(rule.id, signal.state)
            return

        if not signal.triggered:
            self.database.update_alert_rule_last_state(rule.id, signal.state)
            return

        event = AlertEvent(
            rule_id=rule.id,
            symbol=rule.symbol,
            triggered_at=current,
            trigger_value=signal.value,
            quote_timestamp=quote.timestamp,
            source=quote.source,
            message=signal.message,
            delivery_channel=self.notifier.name,
            delivery_status=DeliveryStatus.PENDING,
        )
        saved = self.database.record_alert_event(event)
        delivery = self._deliver(saved, quote)
        self.database.set_alert_event_delivery(
            saved.id,
            DeliveryStatus.SENT if delivery.success else DeliveryStatus.FAILED,
            current if delivery.success else None,
        )
        self.database.update_alert_rule_state(rule.id, signal.state, current)
        result.triggered += 1
        if delivery.success:
            result.delivered += 1
        else:
            result.failed += 1
        result.events.append(
            saved.model_copy(
                update={
                    "delivery_status": DeliveryStatus.SENT
                    if delivery.success
                    else DeliveryStatus.FAILED,
                    "delivery_channel": delivery.channel,
                }
            )
        )

    def retry_failed(self, limit: int = 50) -> int:
        """重发未成功的预警事件，返回成功数量。"""
        delivered = 0
        events = [
            event
            for event in self.database.list_alert_events(limit=limit * 2)
            if event.delivery_status is not DeliveryStatus.SENT
        ][:limit]
        for event in events:
            quote = self.database.latest_quote(event.symbol)
            if quote is None:
                continue
            delivery = self._deliver(event, quote)
            if delivery.success:
                self.database.set_alert_event_delivery(
                    event.id, DeliveryStatus.SENT, self._clock()
                )
                delivered += 1
        return delivered

    def _build_context(self, rule: AlertRule, quote: MarketQuote, current: datetime) -> RuleContext:
        history = self.database.get_quotes(
            rule.symbol, frequency=Frequency.DAILY, limit=300
        )
        factors = self.database.get_adjust_factors(rule.symbol)

        ma_value = None
        rsi_value = None
        if history and factors:
            qfq = build_qfq_frame(
                pd.DataFrame(
                    [
                        {
                            "date": item.timestamp,
                            "open": item.open,
                            "high": item.high,
                            "low": item.low,
                            "close": item.close,
                            "volume": item.volume,
                        }
                        for item in history
                    ]
                ),
                pd.DataFrame(
                    [{"trade_date": item.trade_date, "factor": item.factor} for item in factors]
                ),
            )
            closes = [float(value) for value in qfq["close"].tolist()]
            if qfq["date"].iloc[-1] == pd.Timestamp(quote.timestamp.date()):
                closes[-1] = float(quote.close)
            else:
                closes.append(float(quote.close))
            if rule.rule_type in ("cross_above_ma", "cross_below_ma"):
                period = int(rule.params.get("period", 20))
                if len(closes) >= period:
                    ma_value = sum(closes[-period:]) / period
            if rule.rule_type in ("rsi_above", "rsi_below"):
                rsi_value = rsi_last(closes, RSI_PERIOD)

        volumes = [
            float(item.volume)
            for item in history
            if item.volume is not None
            and item.timestamp.date() < quote.timestamp.date()
        ]
        average_volume = (
            sum(volumes[-VOLUME_WINDOW:]) / len(volumes[-VOLUME_WINDOW:])
            if volumes
            else None
        )
        return RuleContext(
            quote=quote,
            ma_value=ma_value,
            rsi_value=rsi_value,
            average_volume=average_volume,
            session_fraction=session_fraction(current, self.calendar),
        )

    @staticmethod
    def _cooldown_ok(rule: AlertRule, current: datetime) -> bool:
        if rule.cooldown_minutes <= 0 or rule.last_triggered_at is None:
            return True
        last = ensure_shanghai(rule.last_triggered_at)
        return current - last >= timedelta(minutes=rule.cooldown_minutes)

    def _deliver(self, event: AlertEvent, quote: MarketQuote) -> DeliveryResult:
        title = f"{event.symbol} 预警"
        message = (
            f"{event.message}\n"
            f"行情时间：{isoformat(quote.timestamp)}  来源：{quote.source or '-'}"
        )
        last = DeliveryResult(False, self.notifier.name, "未尝试")
        for attempt in range(self.retry.attempts):
            try:
                last = self.notifier.send(title, message)
            except Exception as exc:
                last = DeliveryResult(False, self.notifier.name, f"{type(exc).__name__}: {exc}")
            if last.success:
                return last
            if attempt < self.retry.attempts - 1:
                self.retry.sleep(min(self.retry.max_delay, self.retry.base_delay * (2**attempt)))
        return last
