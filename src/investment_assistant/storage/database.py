"""SQLite 数据访问层。

- 每个连接都开启 WAL、busy_timeout、foreign_keys。
- 写操作使用参数化 SQL 和短事务。
- 数据库层负责 TEXT/INTEGER 与 Pydantic 模型之间的转换。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from investment_assistant.models import (
    AdjustFactor,
    AlertEvent,
    AlertRule,
    ApiUsage,
    DeliveryStatus,
    Frequency,
    MarketQuote,
    ResearchReport,
    Stock,
    WatchlistItem,
)
from investment_assistant.symbols import normalize_symbol
from investment_assistant.timeutil import isoformat, now

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCHEMA_PATH = PROJECT_ROOT / "database" / "schema.sql"

TABLES = (
    "stocks",
    "market_quotes",
    "adjust_factors",
    "technical_indicators",
    "watchlists",
    "alert_rules",
    "alert_events",
    "research_reports",
    "api_usage",
    "news",
)


class DatabaseError(RuntimeError):
    """数据库操作失败。"""


class Database:
    """SQLite 数据库封装。"""

    def __init__(
        self,
        path: str | Path,
        schema_path: str | Path | None = None,
        busy_timeout_ms: int = 5000,
    ) -> None:
        self.path = Path(path).expanduser()
        self.schema_path = Path(schema_path) if schema_path else DEFAULT_SCHEMA_PATH
        self.busy_timeout_ms = int(busy_timeout_ms)

    # ------------------------------------------------------------------ 连接

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            str(self.path),
            timeout=max(self.busy_timeout_ms / 1000, 0.1),
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms}")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    # ---------------------------------------------------------------- 初始化

    def initialize(self) -> dict[str, Any]:
        """创建目录、执行 schema（可重复执行），返回数据库状态。"""
        schema_path = Path(self.schema_path)
        if not schema_path.exists():
            raise DatabaseError(f"schema 文件不存在：{schema_path}")

        self.path.parent.mkdir(parents=True, exist_ok=True)
        sql = schema_path.read_text(encoding="utf-8")
        with self._connection() as connection:
            connection.executescript(sql)

        return self.info()

    def info(self) -> dict[str, Any]:
        """返回 journal_mode、busy_timeout 和表列表。"""
        with self._connection() as connection:
            journal_mode = str(connection.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            busy_timeout = int(connection.execute("PRAGMA busy_timeout").fetchone()[0])
            tables = [
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
        return {
            "path": str(self.path),
            "journal_mode": journal_mode,
            "busy_timeout_ms": busy_timeout,
            "tables": tables,
        }

    def count(self, table: str) -> int:
        if table not in TABLES:
            raise ValueError(f"未知数据表：{table}")
        with self._connection() as connection:
            row = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        return int(row[0])

    # ------------------------------------------------------------------ 股票

    def upsert_stock(self, stock: Stock) -> Stock:
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO stocks
                    (symbol, name, exchange, security_type, board, industry,
                     list_status, is_st, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    name = excluded.name,
                    exchange = excluded.exchange,
                    security_type = excluded.security_type,
                    board = excluded.board,
                    industry = excluded.industry,
                    list_status = excluded.list_status,
                    is_st = excluded.is_st,
                    updated_at = excluded.updated_at
                """,
                (
                    stock.symbol,
                    stock.name,
                    stock.exchange.value,
                    stock.security_type.value,
                    stock.board,
                    stock.industry,
                    stock.list_status.value,
                    int(stock.is_st),
                    isoformat(stock.created_at),
                    isoformat(stock.updated_at),
                ),
            )
        saved = self.get_stock(stock.symbol)
        if saved is None:  # pragma: no cover - 插入后必然存在
            raise DatabaseError(f"股票写入失败：{stock.symbol}")
        return saved

    def get_stock(self, symbol: str) -> Stock | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM stocks WHERE symbol = ?", (symbol,)
            ).fetchone()
        return Stock(**dict(row)) if row else None

    def get_stock_by_name(self, name: str) -> Stock | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM stocks WHERE name = ? ORDER BY symbol LIMIT 1", (name,)
            ).fetchone()
        return Stock(**dict(row)) if row else None

    def list_stocks(self) -> list[Stock]:
        with self._connection() as connection:
            rows = connection.execute("SELECT * FROM stocks ORDER BY symbol").fetchall()
        return [Stock(**dict(row)) for row in rows]

    # ------------------------------------------------------------------ 行情

    def upsert_quote(self, quote: MarketQuote) -> MarketQuote:
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO market_quotes
                    (symbol, timestamp, frequency, open, high, low, close, pre_close,
                     pct_change, volume, amount, turnover_rate, is_final, source,
                     collected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, timestamp, frequency) DO UPDATE SET
                    open = excluded.open,
                    high = excluded.high,
                    low = excluded.low,
                    close = excluded.close,
                    pre_close = excluded.pre_close,
                    pct_change = excluded.pct_change,
                    volume = excluded.volume,
                    amount = excluded.amount,
                    turnover_rate = excluded.turnover_rate,
                    is_final = excluded.is_final,
                    source = excluded.source,
                    collected_at = excluded.collected_at
                """,
                (
                    quote.symbol,
                    isoformat(quote.timestamp),
                    quote.frequency.value,
                    quote.open,
                    quote.high,
                    quote.low,
                    quote.close,
                    quote.pre_close,
                    quote.pct_change,
                    quote.volume,
                    quote.amount,
                    quote.turnover_rate,
                    int(quote.is_final),
                    quote.source,
                    isoformat(quote.collected_at),
                ),
            )
        saved = self.get_quote(quote.symbol, quote.timestamp, quote.frequency)
        if saved is None:  # pragma: no cover
            raise DatabaseError(f"行情写入失败：{quote.symbol}")
        return saved

    def get_quote(
        self,
        symbol: str,
        timestamp: datetime,
        frequency: Frequency = Frequency.DAILY,
    ) -> MarketQuote | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM market_quotes "
                "WHERE symbol = ? AND timestamp = ? AND frequency = ?",
                (symbol, isoformat(timestamp), frequency.value),
            ).fetchone()
        return MarketQuote(**dict(row)) if row else None

    def get_quotes(
        self,
        symbol: str,
        start: datetime | None = None,
        end: datetime | None = None,
        frequency: Frequency | None = None,
        limit: int = 200,
    ) -> list[MarketQuote]:
        where = "symbol = ?"
        params: list[Any] = [symbol]
        if start is not None:
            where += " AND timestamp >= ?"
            params.append(isoformat(start))
        if end is not None:
            where += " AND timestamp <= ?"
            params.append(isoformat(end))
        if frequency is not None:
            where += " AND frequency = ?"
            params.append(frequency.value)
        sql = (
            f"SELECT * FROM (SELECT * FROM market_quotes WHERE {where} "
            "ORDER BY timestamp DESC LIMIT ?) ORDER BY timestamp ASC"
        )
        params.append(limit)
        with self._connection() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [MarketQuote(**dict(row)) for row in rows]

    def latest_quote(self, symbol: str) -> MarketQuote | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM market_quotes WHERE symbol = ? "
                "ORDER BY timestamp DESC LIMIT 1",
                (symbol,),
            ).fetchone()
        return MarketQuote(**dict(row)) if row else None

    # ------------------------------------------------------------------ 复权

    def upsert_adjust_factor(self, factor: AdjustFactor) -> AdjustFactor:
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO adjust_factors
                    (symbol, trade_date, factor, source, collected_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(symbol, trade_date) DO UPDATE SET
                    factor = excluded.factor,
                    source = excluded.source,
                    collected_at = excluded.collected_at
                """,
                (
                    factor.symbol,
                    factor.trade_date.isoformat(),
                    factor.factor,
                    factor.source,
                    isoformat(factor.collected_at),
                ),
            )
        saved = self.get_adjust_factors(factor.symbol)
        for item in saved:
            if item.trade_date == factor.trade_date:
                return item
        raise DatabaseError(f"复权因子写入失败：{factor.symbol} {factor.trade_date}")

    def get_adjust_factors(self, symbol: str) -> list[AdjustFactor]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM adjust_factors WHERE symbol = ? ORDER BY trade_date",
                (symbol,),
            ).fetchall()
        return [AdjustFactor(**dict(row)) for row in rows]

    # ------------------------------------------------------------------ 自选股

    def add_watchlist(self, symbol: str, note: str | None = None) -> WatchlistItem:
        canonical = normalize_symbol(symbol).canonical
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO watchlists (symbol, created_at, enabled, note)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    enabled = 1,
                    note = excluded.note
                """,
                (canonical, isoformat(now()), note),
            )
        item = self.get_watchlist_item(canonical)
        if item is None:  # pragma: no cover
            raise DatabaseError(f"自选股写入失败：{canonical}")
        return item

    def get_watchlist_item(self, symbol: str) -> WatchlistItem | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM watchlists WHERE symbol = ?", (symbol,)
            ).fetchone()
        return WatchlistItem(**dict(row)) if row else None

    def list_watchlist(self) -> list[WatchlistItem]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM watchlists ORDER BY created_at, symbol"
            ).fetchall()
        return [WatchlistItem(**dict(row)) for row in rows]

    def remove_watchlist(self, symbol: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM watchlists WHERE symbol = ?", (symbol,))
            deleted = cursor.rowcount
        return deleted > 0

    def set_watchlist_enabled(self, symbol: str, enabled: bool) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE watchlists SET enabled = ? WHERE symbol = ?",
                (int(enabled), symbol),
            )
            updated = cursor.rowcount
        return updated > 0

    # ------------------------------------------------------------------ 预警规则

    def create_alert_rule(self, rule: AlertRule) -> AlertRule:
        params = json.dumps(rule.params, ensure_ascii=False)
        last_state = (
            json.dumps(rule.last_state, ensure_ascii=False)
            if rule.last_state is not None
            else None
        )
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO alert_rules
                    (symbol, rule_type, params, trigger_mode, last_state, enabled,
                     cooldown_minutes, last_triggered_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule.symbol,
                    rule.rule_type,
                    params,
                    rule.trigger_mode.value,
                    last_state,
                    int(rule.enabled),
                    rule.cooldown_minutes,
                    isoformat(rule.last_triggered_at) if rule.last_triggered_at else None,
                    isoformat(rule.created_at),
                    isoformat(rule.updated_at),
                ),
            )
            rule_id = int(cursor.lastrowid)
        saved = self.get_alert_rule(rule_id)
        if saved is None:  # pragma: no cover
            raise DatabaseError("预警规则写入失败")
        return saved

    def get_alert_rule(self, rule_id: int) -> AlertRule | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM alert_rules WHERE id = ?", (rule_id,)
            ).fetchone()
        return self._alert_rule_from_row(row) if row else None

    def list_alert_rules(self, symbol: str | None = None) -> list[AlertRule]:
        sql = "SELECT * FROM alert_rules"
        params: tuple[Any, ...] = ()
        if symbol is not None:
            sql += " WHERE symbol = ?"
            params = (symbol,)
        sql += " ORDER BY id"
        with self._connection() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [self._alert_rule_from_row(row) for row in rows]

    def set_alert_rule_enabled(self, rule_id: int, enabled: bool) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE alert_rules SET enabled = ?, updated_at = ? WHERE id = ?",
                (int(enabled), isoformat(now()), rule_id),
            )
            updated = cursor.rowcount
        return updated > 0

    def update_alert_rule_state(
        self,
        rule_id: int,
        last_state: Any,
        last_triggered_at: datetime | None = None,
    ) -> bool:
        last_state_json = (
            json.dumps(last_state, ensure_ascii=False) if last_state is not None else None
        )
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE alert_rules "
                "SET last_state = ?, last_triggered_at = ?, updated_at = ? WHERE id = ?",
                (
                    last_state_json,
                    isoformat(last_triggered_at) if last_triggered_at else None,
                    isoformat(now()),
                    rule_id,
                ),
            )
            updated = cursor.rowcount
        return updated > 0

    def update_alert_rule_last_state(self, rule_id: int, last_state: Any) -> bool:
        last_state_json = (
            json.dumps(last_state, ensure_ascii=False) if last_state is not None else None
        )
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE alert_rules SET last_state = ?, updated_at = ? WHERE id = ?",
                (last_state_json, isoformat(now()), rule_id),
            )
            updated = cursor.rowcount
        return updated > 0

    def delete_alert_rule(self, rule_id: int) -> bool:
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM alert_rules WHERE id = ?", (rule_id,))
            deleted = cursor.rowcount
        return deleted > 0

    def _alert_rule_from_row(self, row: sqlite3.Row) -> AlertRule:
        data = dict(row)
        data["params"] = json.loads(data["params"] or "{}")
        if data.get("last_state") is not None:
            data["last_state"] = json.loads(data["last_state"])
        return AlertRule(**data)

    # ------------------------------------------------------------------ 预警事件

    def record_alert_event(self, event: AlertEvent) -> AlertEvent:
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO alert_events
                    (rule_id, symbol, triggered_at, trigger_value, quote_timestamp,
                     source, message, delivery_channel, delivery_status, delivered_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.rule_id,
                    event.symbol,
                    isoformat(event.triggered_at),
                    event.trigger_value,
                    isoformat(event.quote_timestamp) if event.quote_timestamp else None,
                    event.source,
                    event.message,
                    event.delivery_channel,
                    event.delivery_status.value,
                    isoformat(event.delivered_at) if event.delivered_at else None,
                ),
            )
            event_id = int(cursor.lastrowid)
        saved = self.get_alert_event(event_id)
        if saved is None:  # pragma: no cover
            raise DatabaseError("预警事件写入失败")
        return saved

    def get_alert_event(self, event_id: int) -> AlertEvent | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM alert_events WHERE id = ?", (event_id,)
            ).fetchone()
        return AlertEvent(**dict(row)) if row else None

    def list_alert_events(self, limit: int = 100) -> list[AlertEvent]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM alert_events ORDER BY triggered_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [AlertEvent(**dict(row)) for row in rows]

    # ------------------------------------------------------------------ 报告

    def save_report(self, report: ResearchReport) -> ResearchReport:
        snapshot = (
            json.dumps(report.data_snapshot, ensure_ascii=False)
            if report.data_snapshot is not None
            else None
        )
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO research_reports
                    (report_type, title, content, model, data_snapshot, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    report.report_type,
                    report.title,
                    report.content,
                    report.model,
                    snapshot,
                    isoformat(report.created_at),
                ),
            )
            report_id = int(cursor.lastrowid)
        saved = self.get_report(report_id)
        if saved is None:  # pragma: no cover
            raise DatabaseError("报告写入失败")
        return saved

    def get_report(self, report_id: int) -> ResearchReport | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM research_reports WHERE id = ?", (report_id,)
            ).fetchone()
        return self._report_from_row(row) if row else None

    def list_reports(self, limit: int = 50) -> list[ResearchReport]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM research_reports ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._report_from_row(row) for row in rows]

    def _report_from_row(self, row: sqlite3.Row) -> ResearchReport:
        data = dict(row)
        if data.get("data_snapshot") is not None:
            data["data_snapshot"] = json.loads(data["data_snapshot"])
        return ResearchReport(**data)

    # ------------------------------------------------------------------ 模型用量

    def record_api_usage(self, usage: ApiUsage) -> ApiUsage:
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO api_usage
                    (model, task_type, input_tokens_cache_hit, input_tokens_cache_miss,
                     output_tokens, estimated_cost, related_report_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    usage.model,
                    usage.task_type,
                    usage.input_tokens_cache_hit,
                    usage.input_tokens_cache_miss,
                    usage.output_tokens,
                    usage.estimated_cost,
                    usage.related_report_id,
                    isoformat(usage.created_at),
                ),
            )
            usage_id = int(cursor.lastrowid)
        saved = self.get_api_usage(usage_id)
        if saved is None:  # pragma: no cover
            raise DatabaseError("API 用量写入失败")
        return saved

    def get_api_usage(self, usage_id: int) -> ApiUsage | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM api_usage WHERE id = ?", (usage_id,)
            ).fetchone()
        return ApiUsage(**dict(row)) if row else None

    def list_api_usage(self, limit: int = 100) -> list[ApiUsage]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM api_usage ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [ApiUsage(**dict(row)) for row in rows]

    # ------------------------------------------------------------------ 其他

    def set_alert_event_delivery(
        self,
        event_id: int,
        status: DeliveryStatus,
        delivered_at: datetime | None = None,
    ) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE alert_events SET delivery_status = ?, delivered_at = ? WHERE id = ?",
                (
                    status.value,
                    isoformat(delivered_at) if delivered_at else None,
                    event_id,
                ),
            )
            updated = cursor.rowcount
        return updated > 0
