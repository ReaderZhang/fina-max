#!/usr/bin/env python3
"""收盘后任务：更新日线、计算指标、备份数据库。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.analysis.service import AnalysisError, TechnicalAnalyzer  # noqa: E402
from investment_assistant.config import load_environment, load_settings  # noqa: E402
from investment_assistant.data_sources.akshare_source import AkshareSource  # noqa: E402
from investment_assistant.market.calendar import TradingCalendar  # noqa: E402
from investment_assistant.market.quotes import QuoteService  # noqa: E402
from investment_assistant.storage.backup import backup_database  # noqa: E402
from investment_assistant.storage.database import Database  # noqa: E402
from investment_assistant.timeutil import now  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="收盘后任务")
    parser.add_argument("--settings", type=Path, default=None)
    parser.add_argument("--no-backup", action="store_true")
    parser.add_argument("--force", action="store_true", help="非交易日也执行")
    args = parser.parse_args()

    load_environment()
    settings = load_settings(args.settings)
    database = Database(
        settings.database.path,
        schema_path=settings.database.schema_path,
        busy_timeout_ms=settings.database.busy_timeout_ms,
    )
    database.initialize()

    source = AkshareSource()
    calendar = TradingCalendar.from_source(source)
    today = now().date()
    if not calendar.is_trading_day(today) and not args.force:
        print(json.dumps({"skipped": "非交易日", "date": today.isoformat()}, ensure_ascii=False))
        return 0

    symbols = [item.symbol for item in database.list_watchlist() if item.enabled]
    service = QuoteService(database, source, calendar)
    summary = service.update_market(symbols, include_indices=True)

    analyzer = TechnicalAnalyzer(database)
    indicators = []
    for symbol in symbols:
        try:
            analysis = analyzer.analyze(symbol)
            indicators.append(analysis.symbol)
        except AnalysisError:
            pass

    backup_path = None
    if not args.no_backup:
        backup_path = backup_database(
            settings.database.path,
            settings.database.backup_dir,
            keep=settings.database.backup_keep,
        )

    print(
        json.dumps(
            {
                "updated": [result.symbol for result in summary.results],
                "errors": summary.errors,
                "indicators": indicators,
                "backup": str(backup_path) if backup_path else None,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not summary.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
