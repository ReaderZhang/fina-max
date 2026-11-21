"""行情采集、清洗与入库。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import pandas as pd

from investment_assistant.data_sources.base import (
    DataSourceError,
    MarketDataSource,
    QuoteSnapshot,
    normalize_daily_frame,
    normalize_factor_frame,
)
from investment_assistant.market.calendar import CLOSE_TIME, TradingCalendar
from investment_assistant.market.retry import RateLimiter, RetryPolicy
from investment_assistant.market.stocks import MAJOR_INDICES, StockService
from investment_assistant.models import AdjustFactor, Frequency, MarketQuote
from investment_assistant.storage.database import Database
from investment_assistant.symbols import normalize_symbol
from investment_assistant.timeutil import SHANGHAI, ensure_shanghai, now

logger = logging.getLogger(__name__)

FACTOR_HISTORY_START = date(2000, 1, 1)
DEFAULT_HISTORY_DAYS = 500


@dataclass
class UpdateResult:
    symbol: str
    rows: int
    factors: int
    last_date: date | None
    source: str


@dataclass
class UpdateSummary:
    results: list[UpdateResult] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)


class QuoteService:
    """行情更新与快照入库。"""

    def __init__(
        self,
        database: Database,
        source: MarketDataSource,
        calendar: TradingCalendar,
        *,
        clock: Callable[[], datetime] = now,
        retry: RetryPolicy | None = None,
        limiter: RateLimiter | None = None,
        stock_service: StockService | None = None,
    ) -> None:
        self.database = database
        self.source = source
        self.calendar = calendar
        self._clock = clock
        self.retry = retry or RetryPolicy()
        self.limiter = limiter or RateLimiter()
        self.stocks = stock_service or StockService(database, source)

    # ------------------------------------------------------------------ 更新

    def update_stock(
        self,
        symbol: str,
        days: int = DEFAULT_HISTORY_DAYS,
        name: str | None = None,
    ) -> UpdateResult:
        normalized = normalize_symbol(symbol)
        end = self.calendar.latest_trading_day(self._current().date())
        start = end - timedelta(days=max(days * 2, 730))
        self.stocks.ensure(normalized.canonical, "stock", name=name)

        daily = normalize_daily_frame(
            self._call(self.source.fetch_stock_daily, normalized.canonical, start, end)
        )
        factor_frame = self._normalize_factors(
            self._call(
                self.source.fetch_adjust_factors,
                normalized.canonical,
                FACTOR_HISTORY_START,
                end,
            )
        )

        factor_count = 0
        for row in factor_frame.itertuples(index=False):
            self.database.upsert_adjust_factor(
                AdjustFactor(
                    symbol=normalized.canonical,
                    trade_date=row.trade_date,
                    factor=float(row.factor),
                    source=self.source.name,
                    collected_at=self._current(),
                )
            )
            factor_count += 1

        quotes = self._quotes_from_frame(daily, normalized.canonical, "akshare:sina-daily")
        for quote in quotes:
            self.database.upsert_quote(quote)

        return UpdateResult(
            symbol=normalized.canonical,
            rows=len(quotes),
            factors=factor_count,
            last_date=quotes[-1].timestamp.date() if quotes else None,
            source=self.source.name,
        )

    def update_index(self, symbol: str) -> UpdateResult:
        normalized = normalize_symbol(symbol, security_type="index")
        end = self.calendar.latest_trading_day(self._current().date())
        start = end - timedelta(days=730)
        self.stocks.ensure(normalized.canonical, "index", MAJOR_INDICES.get(normalized.canonical))

        daily = normalize_daily_frame(
            self._call(self.source.fetch_index_daily, normalized.canonical, start, end)
        )
        quotes = self._quotes_from_frame(daily, normalized.canonical, "akshare:sina-index")

        last_date = quotes[-1].timestamp.date() if quotes else None
        try:
            snapshot = self._call(self.source.fetch_snapshots, [normalized.canonical])[0]
        except DataSourceError as exc:
            logger.warning("指数 %s 快照获取失败，保留日线数据：%s", normalized.canonical, exc)
            snapshot = None

        if snapshot is not None:
            if last_date == snapshot.quote_date and quotes:
                latest = quotes[-1]
                pct_change = (
                    (snapshot.price / snapshot.pre_close - 1) * 100
                    if snapshot.pre_close
                    else latest.pct_change
                )
                quotes[-1] = latest.model_copy(
                    update={
                        "amount": snapshot.amount,
                        "pre_close": snapshot.pre_close,
                        "pct_change": pct_change,
                        "source": f"{latest.source}+{snapshot.source}",
                        "collected_at": self._current(),
                    }
                )
            elif last_date is None or snapshot.quote_date > last_date:
                quotes.append(
                    self._quote_from_snapshot(
                        snapshot,
                        frequency=Frequency.DAILY,
                        timestamp=datetime.combine(
                            snapshot.quote_date, CLOSE_TIME, tzinfo=SHANGHAI
                        ),
                        source=snapshot.source,
                        volume_multiplier=100.0,
                    )
                )
            else:
                logger.warning(
                    "指数 %s 日线最后日期 %s，快照日期 %s，均早于最近交易日 %s",
                    normalized.canonical,
                    last_date,
                    snapshot.quote_date,
                    end,
                )

        for quote in quotes:
            self.database.upsert_quote(quote)

        return UpdateResult(
            symbol=normalized.canonical,
            rows=len(quotes),
            factors=0,
            last_date=quotes[-1].timestamp.date() if quotes else None,
            source=self.source.name,
        )

    def update_market(
        self,
        symbols: list[str] | None = None,
        *,
        include_indices: bool = True,
        days: int = DEFAULT_HISTORY_DAYS,
    ) -> UpdateSummary:
        summary = UpdateSummary()
        for symbol in symbols or []:
            try:
                summary.results.append(self.update_stock(symbol, days=days))
            except Exception as exc:
                summary.errors.append((symbol, f"{type(exc).__name__}: {exc}"))
                logger.warning("更新 %s 失败：%s", symbol, exc)

        if include_indices:
            for symbol in MAJOR_INDICES:
                try:
                    summary.results.append(self.update_index(symbol))
                except Exception as exc:
                    summary.errors.append((symbol, f"{type(exc).__name__}: {exc}"))
                    logger.warning("更新指数 %s 失败：%s", symbol, exc)
        return summary

    def refresh_snapshots(self, symbols: list[str]) -> list[MarketQuote]:
        snapshots = self._call(self.source.fetch_snapshots, symbols)
        quotes = []
        for snapshot in snapshots:
            quote = self._quote_from_snapshot(
                snapshot,
                frequency=Frequency.SNAPSHOT,
                timestamp=self._snapshot_timestamp(snapshot),
                source=snapshot.source,
            )
            self.database.upsert_quote(quote)
            quotes.append(quote)
        return quotes

    # ------------------------------------------------------------------ 内部

    def _call(self, func, *args):
        self.limiter.wait()
        return self.retry.run(func, *args)

    def _current(self) -> datetime:
        return ensure_shanghai(self._clock())

    def _is_final(self, day: date) -> bool:
        current = self._current()
        if day < current.date():
            return True
        if day > current.date():
            return False
        return current.time() >= CLOSE_TIME

    @staticmethod
    def _normalize_factors(frame: pd.DataFrame) -> pd.DataFrame:
        if {"trade_date", "factor"}.issubset(frame.columns):
            out = frame[["trade_date", "factor"]].copy()
            out["trade_date"] = pd.to_datetime(out["trade_date"]).dt.date
            out["factor"] = pd.to_numeric(out["factor"], errors="coerce")
            return out.dropna().sort_values("trade_date").reset_index(drop=True)
        return normalize_factor_frame(frame)

    def _quotes_from_frame(
        self,
        frame: pd.DataFrame,
        symbol: str,
        source: str,
    ) -> list[MarketQuote]:
        quotes: list[MarketQuote] = []
        previous_close: float | None = None
        collected_at = self._current()
        for row in frame.itertuples(index=False):
            close = float(row.close)
            pct_change = None
            if previous_close:
                pct_change = (close / previous_close - 1) * 100
            quotes.append(
                MarketQuote(
                    symbol=symbol,
                    timestamp=datetime.combine(row.date, CLOSE_TIME, tzinfo=SHANGHAI),
                    frequency=Frequency.DAILY,
                    open=float(row.open),
                    high=float(row.high),
                    low=float(row.low),
                    close=close,
                    pre_close=previous_close,
                    pct_change=pct_change,
                    volume=self._optional_float(row.volume),
                    amount=self._optional_float(row.amount),
                    turnover_rate=self._optional_float(row.turnover_rate),
                    is_final=self._is_final(row.date),
                    source=source,
                    collected_at=collected_at,
                )
            )
            previous_close = close
        return quotes

    def _quote_from_snapshot(
        self,
        snapshot: QuoteSnapshot,
        *,
        frequency: Frequency,
        timestamp: datetime,
        source: str,
        volume_multiplier: float = 1.0,
    ) -> MarketQuote:
        pct_change = None
        if snapshot.pre_close:
            pct_change = (snapshot.price / snapshot.pre_close - 1) * 100
        return MarketQuote(
            symbol=snapshot.symbol,
            timestamp=timestamp,
            frequency=frequency,
            open=snapshot.open,
            high=snapshot.high,
            low=snapshot.low,
            close=snapshot.price,
            pre_close=snapshot.pre_close,
            pct_change=pct_change,
            volume=snapshot.volume * volume_multiplier,
            amount=snapshot.amount,
            turnover_rate=None,
            is_final=self._is_final(timestamp.date()),
            source=source,
            collected_at=self._current(),
        )

    @staticmethod
    def _snapshot_timestamp(snapshot: QuoteSnapshot) -> datetime:
        quote_time = time.fromisoformat(snapshot.quote_time)
        return datetime.combine(snapshot.quote_date, quote_time, tzinfo=SHANGHAI)

    @staticmethod
    def _optional_float(value) -> float | None:
        if value is None or pd.isna(value):
            return None
        return float(value)
