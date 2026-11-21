"""数据库备份测试。"""

from __future__ import annotations

import sqlite3

from investment_assistant.models import Exchange, SecurityType, Stock
from investment_assistant.storage.backup import backup_database
from investment_assistant.storage.database import Database


def test_backup_and_restore(tmp_path, project_root) -> None:
    db_path = tmp_path / "app.db"
    database = Database(db_path, schema_path=project_root / "database" / "schema.sql")
    database.initialize()
    database.upsert_stock(
        Stock(
            symbol="600519.SH",
            name="贵州茅台",
            exchange=Exchange.SH,
            security_type=SecurityType.STOCK,
        )
    )

    backup_dir = tmp_path / "backups"
    target = backup_database(db_path, backup_dir, keep=2)
    assert target.exists()

    connection = sqlite3.connect(target)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        count = connection.execute("SELECT COUNT(*) FROM stocks").fetchone()[0]
    finally:
        connection.close()
    assert count == 1


def test_backup_retention(tmp_path, project_root) -> None:
    db_path = tmp_path / "app.db"
    database = Database(db_path, schema_path=project_root / "database" / "schema.sql")
    database.initialize()
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for name in ("app-20200101-000000.db", "app-20200102-000000.db", "app-20200103-000000.db"):
        (backup_dir / name).write_bytes(b"old")

    target = backup_database(db_path, backup_dir, keep=2)
    assert target.exists()
    remaining = sorted(path.name for path in backup_dir.glob("app-*.db"))
    assert len(remaining) == 2
    assert target.name in remaining
