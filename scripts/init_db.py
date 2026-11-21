#!/usr/bin/env python3
"""初始化 SQLite 数据库。

用法：
    uv run python scripts/init_db.py
    uv run python scripts/init_db.py --db-path data/test.db
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:  # 允许未安装时直接运行
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.config import load_environment, load_settings  # noqa: E402
from investment_assistant.logging_setup import configure_logging  # noqa: E402
from investment_assistant.storage.database import Database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化 SQLite 数据库")
    parser.add_argument("--settings", type=Path, default=None, help="settings.yaml 路径")
    parser.add_argument("--db-path", type=Path, default=None, help="覆盖数据库路径")
    parser.add_argument("--schema", type=Path, default=None, help="覆盖 schema.sql 路径")
    args = parser.parse_args()

    load_environment()
    settings = load_settings(args.settings)

    if args.db_path is not None:
        settings.database.path = args.db_path.expanduser().resolve()
    if args.schema is not None:
        settings.database.schema_path = args.schema.expanduser().resolve()

    logger = configure_logging(
        settings.logging.dir,
        level=settings.logging.level,
        retention_days=settings.logging.retention_days,
    )

    database = Database(
        settings.database.path,
        schema_path=settings.database.schema_path,
        busy_timeout_ms=settings.database.busy_timeout_ms,
    )
    try:
        info = database.initialize()
    except Exception as exc:
        logger.error("数据库初始化失败：%s", exc)
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    logger.info("数据库初始化完成：%s", info)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
