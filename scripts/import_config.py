#!/usr/bin/env python3
"""把 YAML 中的自选股 / 预警规则首次导入数据库。

数据库是运行时唯一数据源；已有数据时默认跳过，需 --force 才会再次导入。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.alerts.rules import RULE_MODES  # noqa: E402
from investment_assistant.config import load_environment, load_settings  # noqa: E402
from investment_assistant.models import AlertRule, TriggerMode  # noqa: E402
from investment_assistant.storage.database import Database  # noqa: E402
from investment_assistant.symbols import normalize_symbol  # noqa: E402


def import_watchlist(database: Database, path: Path, force: bool) -> int:
    if database.count("watchlists") and not force:
        print("watchlists 已有数据，跳过（--force 可强制导入）")
        return 0
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = data.get("watchlist") or []
    count = 0
    for entry in entries:
        if isinstance(entry, str):
            symbol, note = entry, None
        else:
            symbol, note = entry["symbol"], entry.get("note")
        database.add_watchlist(symbol, note=note)
        count += 1
    print(f"导入自选股 {count} 条")
    return count


def import_rules(database: Database, path: Path, force: bool) -> int:
    if database.count("alert_rules") and not force:
        print("alert_rules 已有数据，跳过（--force 可强制导入）")
        return 0
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules = data.get("rules") or []
    count = 0
    for item in rules:
        rule_type = item["rule_type"]
        if rule_type not in RULE_MODES:
            raise ValueError(f"未知规则类型：{rule_type}")
        database.create_alert_rule(
            AlertRule(
                symbol=normalize_symbol(item["symbol"]).canonical,
                rule_type=rule_type,
                params=item.get("params") or {},
                trigger_mode=TriggerMode(RULE_MODES[rule_type]),
                cooldown_minutes=int(item.get("cooldown_minutes", 60)),
            )
        )
        count += 1
    print(f"导入提醒规则 {count} 条")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="导入 YAML 自选股 / 预警规则")
    parser.add_argument("--settings", type=Path, default=None)
    parser.add_argument("--watchlist", type=Path, default=PROJECT_ROOT / "config/watchlist.yaml")
    parser.add_argument("--rules", type=Path, default=PROJECT_ROOT / "config/alert_rules.yaml")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    load_environment()
    settings = load_settings(args.settings)
    database = Database(
        settings.database.path,
        schema_path=settings.database.schema_path,
        busy_timeout_ms=settings.database.busy_timeout_ms,
    )
    database.initialize()
    try:
        if args.watchlist.exists():
            import_watchlist(database, args.watchlist, args.force)
        if args.rules.exists():
            import_rules(database, args.rules, args.force)
    except Exception as exc:
        print(f"导入失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(database.info(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
