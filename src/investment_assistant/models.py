"""基础数据模型（Pydantic v2）。

字段与 ``database/schema.sql`` 对齐；数据库层负责把 TEXT/INTEGER 转换为模型。
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from investment_assistant.symbols import validate_canonical
from investment_assistant.timeutil import ensure_shanghai, now


class Exchange(StrEnum):
    SH = "SH"
    SZ = "SZ"
    BJ = "BJ"


class SecurityType(StrEnum):
    STOCK = "stock"
    INDEX = "index"


class ListStatus(StrEnum):
    LISTED = "上市"
    SUSPENDED = "停牌"
    DELISTED = "退市"


class Frequency(StrEnum):
    DAILY = "daily"
    SNAPSHOT = "snapshot"


class TriggerMode(StrEnum):
    CROSS = "cross"
    CONDITION = "condition"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"


class BaseRecord(BaseModel):
    """所有记录共用的配置和时区归一化。"""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        protected_namespaces=(),
    )

    id: int | None = None

    @model_validator(mode="after")
    def _ensure_datetime_timezone(self):
        for field_name in type(self).model_fields:
            value = getattr(self, field_name)
            if isinstance(value, datetime):
                setattr(self, field_name, ensure_shanghai(value))
        return self


class Stock(BaseRecord):
    symbol: str
    name: str
    exchange: Exchange
    security_type: SecurityType = SecurityType.STOCK
    board: str | None = None
    industry: str | None = None
    list_status: ListStatus = ListStatus.LISTED
    is_st: bool = False
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return validate_canonical(value)

    @model_validator(mode="after")
    def _exchange_matches_symbol(self):
        if not self.symbol.endswith(f".{self.exchange.value}"):
            raise ValueError("symbol 与 exchange 不一致")
        return self


class MarketQuote(BaseRecord):
    symbol: str
    timestamp: datetime
    frequency: Frequency = Frequency.DAILY
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float
    pre_close: float | None = None
    pct_change: float | None = None
    volume: float | None = None
    amount: float | None = None
    turnover_rate: float | None = None
    is_final: bool = True
    source: str
    collected_at: datetime = Field(default_factory=now)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return validate_canonical(value)


class AdjustFactor(BaseRecord):
    symbol: str
    trade_date: date
    factor: float = Field(gt=0)
    source: str
    collected_at: datetime = Field(default_factory=now)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return validate_canonical(value)


class TechnicalIndicator(BaseRecord):
    symbol: str
    timestamp: datetime
    adjustment_type: str = "qfq"
    params_version: str = "v1"
    ma5: float | None = None
    ma10: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    ma120: float | None = None
    ma250: float | None = None
    macd_dif: float | None = None
    macd_dea: float | None = None
    macd_hist: float | None = None
    rsi: float | None = None
    boll_upper: float | None = None
    boll_mid: float | None = None
    boll_lower: float | None = None
    atr: float | None = None
    obv: float | None = None
    adx: float | None = None
    calculated_at: datetime = Field(default_factory=now)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return validate_canonical(value)


class WatchlistItem(BaseRecord):
    symbol: str
    created_at: datetime = Field(default_factory=now)
    enabled: bool = True
    note: str | None = None

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return validate_canonical(value)


class AlertRule(BaseRecord):
    symbol: str
    rule_type: str
    params: dict[str, Any] = Field(default_factory=dict)
    trigger_mode: TriggerMode
    last_state: Any = None
    enabled: bool = True
    cooldown_minutes: int = Field(default=0, ge=0)
    last_triggered_at: datetime | None = None
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return validate_canonical(value)


class AlertEvent(BaseRecord):
    rule_id: int
    symbol: str
    triggered_at: datetime = Field(default_factory=now)
    trigger_value: float | None = None
    quote_timestamp: datetime | None = None
    source: str | None = None
    message: str | None = None
    delivery_channel: str | None = None
    delivery_status: DeliveryStatus = DeliveryStatus.PENDING
    delivered_at: datetime | None = None

    @field_validator("symbol")
    @classmethod
    def _validate_symbol(cls, value: str) -> str:
        return validate_canonical(value)


class ResearchReport(BaseRecord):
    report_type: str
    title: str
    content: str
    model: str | None = None
    data_snapshot: dict[str, Any] | None = None
    created_at: datetime = Field(default_factory=now)


class ApiUsage(BaseRecord):
    model: str
    task_type: str
    input_tokens_cache_hit: int = Field(default=0, ge=0)
    input_tokens_cache_miss: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    estimated_cost: float = Field(default=0, ge=0)
    related_report_id: int | None = None
    created_at: datetime = Field(default_factory=now)


class News(BaseRecord):
    title: str
    content: str | None = None
    source: str
    url: str | None = None
    published_at: datetime | None = None
    collected_at: datetime = Field(default_factory=now)
    category: str | None = None
    related_symbols: list[str] | None = None
    importance: int | None = None
