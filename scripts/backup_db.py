#!/usr/bin/env python3
"""备份 SQLite 数据库（在线备份 API）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from investment_assistant.config import load_environment, load_settings  # noqa: E402
from investment_assistant.storage.backup import backup_database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="备份数据库")
    parser.add_argument("--settings", type=Path, default=None)
    parser.add_argument("--db-path", type=Path, default=None)
    parser.add_argument("--backup-dir", type=Path, default=None)
    parser.add_argument("--keep", type=int, default=None)
    args = parser.parse_args()

    load_environment()
    settings = load_settings(args.settings)
    db_path = args.db_path or settings.database.path
    backup_dir = args.backup_dir or settings.database.backup_dir
    keep = args.keep or settings.database.backup_keep
    try:
        target = backup_database(db_path, backup_dir, keep=keep)
    except Exception as exc:
        print(f"备份失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"备份完成：{target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
