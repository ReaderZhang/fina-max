#!/usr/bin/env python3
"""盘中预警任务：非交易时段直接退出，刷新快照后执行规则。"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.alerts.engine import AlertEngine  # noqa: E402
from investment_assistant.config import load_environment, load_settings  # noqa: E402
from investment_assistant.data_sources.akshare_source import AkshareSource  # noqa: E402
from investment_assistant.market.calendar import TradingCalendar  # noqa: E402
from investment_assistant.market.quotes import QuoteService  # noqa: E402
from investment_assistant.messaging.notifier import build_notifier  # noqa: E402
from investment_assistant.storage.database import Database  # noqa: E402
from investment_assistant.timeutil import ensure_shanghai, now  # noqa: E402


def in_session(moment: datetime) -> bool:
    local = ensure_shanghai(moment)
    if local.weekday() >= 5:
        return False
    current = local.time()
    return (time(9, 30) <= current <= time(11, 30)) or (
        time(13, 0) <= current <= time(15, 0)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="盘中预警")
    parser.add_argument("--settings", type=Path, default=None)
    parser.add_argument("--force", action="store_true", help="忽略交易时段限制（调试用）")
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()

    load_environment()
    settings = load_settings(args.settings)
    current = now()
    if not args.force and not in_session(current):
        print(
            json.dumps(
                {"skipped": "非交易时段", "time": current.isoformat()},
                ensure_ascii=False,
            )
        )
        return 0

    database = Database(
        settings.database.path,
        schema_path=settings.database.schema_path,
        busy_timeout_ms=settings.database.busy_timeout_ms,
    )
    database.initialize()
    symbols = [item.symbol for item in database.list_watchlist() if item.enabled]
    if not symbols:
        print(json.dumps({"skipped": "自选股为空"}, ensure_ascii=False))
        return 0

    source = AkshareSource()
    calendar = TradingCalendar.from_source(source)
    if not calendar.is_trading_day(current.date()) and not args.force:
        print(
            json.dumps(
                {"skipped": "非交易日", "date": current.date().isoformat()},
                ensure_ascii=False,
            )
        )
        return 0

    service = QuoteService(database, source, calendar)
    try:
        service.refresh_snapshots(symbols)
    except Exception as exc:
        print(f"刷新快照失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    engine = AlertEngine(
        database,
        calendar,
        build_notifier(settings),
        stale_minutes=settings.alerts.stale_quote_minutes,
    )
    result = engine.run(symbols=symbols, now=current)
    delivered = 0
    if args.retry_failed:
        delivered = engine.retry_failed()
    print(
        json.dumps(
            {
                "evaluated": result.evaluated,
                "triggered": result.triggered,
                "delivered": result.delivered,
                "failed": result.failed,
                "retried": delivered,
                "skipped": result.skipped,
                "errors": result.errors,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not result.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
