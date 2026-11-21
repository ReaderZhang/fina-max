"""SQLite 在线备份与保留策略。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from investment_assistant.timeutil import now


class BackupError(RuntimeError):
    """数据库备份失败。"""


def backup_database(
    database_path: str | Path,
    backup_dir: str | Path,
    keep: int = 7,
) -> Path:
    """使用 SQLite 在线备份 API 备份数据库，并只保留最近 ``keep`` 份。

    不使用文件复制，避免复制到正在写入的半成品。
    """
    source_path = Path(database_path).expanduser()
    if not source_path.exists():
        raise BackupError(f"数据库不存在：{source_path}")
    if keep < 1:
        raise ValueError("keep 必须 >= 1")

    directory = Path(backup_dir).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = now().strftime("%Y%m%d-%H%M%S")
    target = directory / f"{source_path.stem}-{stamp}.db"

    source = sqlite3.connect(str(source_path))
    destination = sqlite3.connect(str(target))
    try:
        source.backup(destination)
        check = destination.execute("PRAGMA integrity_check").fetchone()
        if not check or str(check[0]).lower() != "ok":
            raise BackupError(f"备份完整性检查失败：{check}")
    except Exception:
        destination.close()
        source.close()
        target.unlink(missing_ok=True)
        raise
    else:
        destination.close()
        source.close()

    backups = sorted(directory.glob(f"{source_path.stem}-*.db"))
    for old in backups[:-keep]:
        old.unlink(missing_ok=True)
    return target
