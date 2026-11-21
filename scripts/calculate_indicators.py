#!/usr/bin/env python3
"""按需计算自选股技术指标（不落库，供收盘任务预热/校验）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.analysis.service import AnalysisError, TechnicalAnalyzer  # noqa: E402
from investment_assistant.config import load_environment, load_settings  # noqa: E402
from investment_assistant.storage.database import Database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="计算自选股技术指标")
    parser.add_argument("--settings", type=Path, default=None)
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
    symbols = args.symbols or [item.symbol for item in database.list_watchlist() if item.enabled]
    analyzer = TechnicalAnalyzer(database)
    errors = 0
    for symbol in symbols:
        try:
            analysis = analyzer.analyze(symbol)
            print(
                f"[指标] {analysis.symbol} 收盘 {analysis.price:.2f} "
                f"RSI {analysis.indicators['rsi14']} ADX {analysis.indicators['adx14']}"
            )
        except AnalysisError as exc:
            print(f"[跳过] {symbol} {exc}", file=sys.stderr)
            errors += 1
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
