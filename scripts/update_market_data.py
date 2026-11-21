#!/usr/bin/env python3
"""手动更新自选股和主要指数行情。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.config import load_environment, load_settings  # noqa: E402
from investment_assistant.data_sources.akshare_source import AkshareSource  # noqa: E402
from investment_assistant.market.calendar import TradingCalendar  # noqa: E402
from investment_assistant.market.quotes import QuoteService  # noqa: E402
from investment_assistant.storage.database import Database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="更新行情")
    parser.add_argument("--settings", type=Path, default=None)
    parser.add_argument("--days", type=int, default=500)
    parser.add_argument("--no-indices", action="store_true")
    parser.add_argument("symbols", nargs="*")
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
    symbols = args.symbols or [item.symbol for item in database.list_watchlist() if item.enabled]
    service = QuoteService(database, source, calendar)
    summary = service.update_market(
        symbols, include_indices=not args.no_indices, days=args.days
    )
    for result in summary.results:
        print(
            f"[更新] {result.symbol} {result.rows} 行 因子 {result.factors} "
            f"最后日期 {result.last_date}"
        )
    for symbol, error in summary.errors:
        print(f"[失败] {symbol} {error}", file=sys.stderr)
    return 0 if not summary.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
