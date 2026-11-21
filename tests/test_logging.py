"""日志配置与日期轮转测试。"""

from __future__ import annotations

import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from investment_assistant.logging_setup import configure_logging, get_logger


def _close_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def test_writes_file_and_console_is_optional(tmp_path: Path) -> None:
    logger = configure_logging(tmp_path, level="INFO", retention_days=7, console=False)
    try:
        logger.info("hello phase1")
        for handler in logger.handlers:
            handler.flush()
        log_file = tmp_path / "investment_assistant.log"
        assert log_file.exists()
        assert "hello phase1" in log_file.read_text(encoding="utf-8")
    finally:
        _close_handlers(logger)


def test_rotates_by_date(tmp_path: Path) -> None:
    logger = configure_logging(tmp_path, level="INFO", retention_days=7, console=False)
    try:
        logger.info("before rollover")
        handler = next(
            item for item in logger.handlers if isinstance(item, TimedRotatingFileHandler)
        )
        handler.doRollover()
        backups = list(tmp_path.glob("investment_assistant.log.*"))
        assert backups, "轮转后应生成带日期后缀的备份文件"

        logger.info("after rollover")
        handler.flush()
        assert (tmp_path / "investment_assistant.log").exists()
        assert "after rollover" in (tmp_path / "investment_assistant.log").read_text(
            encoding="utf-8"
        )
    finally:
        _close_handlers(logger)


def test_get_child_logger() -> None:
    logger = get_logger("storage")
    assert logger.name == "investment_assistant.storage"
    assert get_logger().name == "investment_assistant"
