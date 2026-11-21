"""日志配置：按日期轮转的文件日志 + 可选控制台输出。"""

from __future__ import annotations

import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

LOG_FILE_NAME = "investment_assistant.log"
LOGGER_NAME = "investment_assistant"
_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def configure_logging(
    log_dir: str | Path,
    level: str = "INFO",
    retention_days: int = 30,
    *,
    console: bool = True,
    logger_name: str = LOGGER_NAME,
) -> logging.Logger:
    """配置日志并返回 logger。

    文件日志在每天午夜轮转，保留 ``retention_days`` 份历史文件。
    重复调用会替换旧 handler，避免重复输出。
    """
    log_path = Path(log_dir).expanduser()
    log_path.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(logger_name)
    logger.setLevel(level.upper())
    logger.propagate = False

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(_FORMAT)

    file_handler = TimedRotatingFileHandler(
        log_path / LOG_FILE_NAME,
        when="midnight",
        backupCount=retention_days,
        encoding="utf-8",
        delay=True,
    )
    file_handler.suffix = "%Y-%m-%d"
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """获取项目 logger（或子 logger）。"""
    if not name:
        return logging.getLogger(LOGGER_NAME)
    return logging.getLogger(f"{LOGGER_NAME}.{name}")
