"""配置与密钥加载。

- 配置：``config/settings.yaml``（相对路径以项目根目录为基准）。
- 密钥：优先环境变量，其次项目根目录 ``.env``，最后 macOS Keychain。
- launchd 不读取 shell 配置，所以程序必须通过本模块自行加载密钥。
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

import yaml
from dotenv import dotenv_values, load_dotenv
from pydantic import BaseModel, ConfigDict, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.yaml"
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"

logger = logging.getLogger(__name__)


class SecretNotFound(RuntimeError):
    """需要的密钥不存在。"""


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = "investment-assistant"
    timezone: str = "Asia/Shanghai"


class DatabaseSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Path = Path("data/investment_assistant.db")
    schema_path: Path = Path("database/schema.sql")
    backup_dir: Path = Path("data/backups")
    backup_keep: int = Field(default=7, ge=1)
    busy_timeout_ms: int = Field(default=5000, ge=0)


class AlertSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stale_quote_minutes: int = Field(default=10, ge=1)
    intraday_check_seconds: int = Field(default=300, ge=30)


class MessagingSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channels: list[str] = Field(default_factory=lambda: ["macos"])
    bark_key_env: str = "BARK_KEY"
    macos_sound: str | None = None


class LoggingSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dir: Path = Path("logs")
    level: str = "INFO"
    retention_days: int = Field(default=30, ge=1)


class IndicatorSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ma_periods: list[int] = Field(default_factory=lambda: [5, 10, 20, 60, 120, 250])
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    rsi_period: int = 14
    boll_period: int = 20
    boll_std: float = 2.0
    boll_ddof: int = 1
    atr_period: int = 14
    adx_period: int = 14
    volume_window: int = 20
    params_version: str = "v1"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app: AppSettings = Field(default_factory=AppSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    indicators: IndicatorSettings = Field(default_factory=IndicatorSettings)
    alerts: AlertSettings = Field(default_factory=AlertSettings)
    messaging: MessagingSettings = Field(default_factory=MessagingSettings)


def _resolve(base_dir: Path, path: Path) -> Path:
    path = Path(path).expanduser()
    return path if path.is_absolute() else (base_dir / path).resolve()


def load_settings(
    path: str | Path | None = None,
    base_dir: str | Path | None = None,
) -> Settings:
    """加载 YAML 配置，并把相对路径解析为绝对路径。

    环境变量覆盖（便于测试和 launchd 固定路径）：
    ``IA_DB_PATH``、``IA_LOG_DIR``、``IA_LOG_LEVEL``。
    """
    base = Path(base_dir).resolve() if base_dir is not None else PROJECT_ROOT
    settings_path = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    if not settings_path.is_absolute():
        settings_path = base / settings_path

    raw = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
    settings = Settings.model_validate(raw)

    settings.database.path = _resolve(base, settings.database.path)
    settings.database.schema_path = _resolve(base, settings.database.schema_path)
    settings.logging.dir = _resolve(base, settings.logging.dir)
    settings.database.backup_dir = _resolve(base, settings.database.backup_dir)

    if db_path := os.environ.get("IA_DB_PATH"):
        settings.database.path = _resolve(base, Path(db_path))
    if log_dir := os.environ.get("IA_LOG_DIR"):
        settings.logging.dir = _resolve(base, Path(log_dir))
    if log_level := os.environ.get("IA_LOG_LEVEL"):
        settings.logging.level = log_level.upper()

    return settings


def load_environment(dotenv_path: str | Path | None = None) -> Path:
    """加载 ``.env`` 到进程环境（不覆盖已有环境变量）。

    返回实际使用的 ``.env`` 路径。文件权限不满足 600 时只记录警告，不阻止运行。
    """
    path = Path(dotenv_path).expanduser() if dotenv_path is not None else DEFAULT_ENV_PATH
    if not path.exists():
        return path

    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        logger.warning("配置文件权限为 %o，建议 chmod 600：%s", mode, path)

    load_dotenv(path, override=False)
    return path


class SecretStore:
    """按优先级读取密钥：环境变量 -> .env -> macOS Keychain。"""

    def __init__(
        self,
        dotenv_path: str | Path | None = None,
        keychain_service_prefix: str = "",
    ) -> None:
        self.dotenv_path = (
            Path(dotenv_path).expanduser() if dotenv_path is not None else DEFAULT_ENV_PATH
        )
        self.keychain_service_prefix = keychain_service_prefix
        self._dotenv = dotenv_values(self.dotenv_path) if self.dotenv_path.exists() else {}

    def get(self, name: str, *, required: bool = False) -> str | None:
        candidates = (
            os.environ.get(name),
            self._dotenv.get(name),
            self._keychain(name),
        )
        for value in candidates:
            if value:
                return value
        if required:
            raise SecretNotFound(f"缺少密钥：{name}")
        return None

    def _keychain(self, name: str) -> str | None:
        security = shutil.which("security")
        if security is None:
            return None
        service = f"{self.keychain_service_prefix}{name}"
        try:
            result = subprocess.run(
                [security, "find-generic-password", "-s", service, "-w"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        return result.stdout.strip() or None


def get_secret(
    name: str,
    *,
    required: bool = False,
    dotenv_path: str | Path | None = None,
) -> str | None:
    """便捷函数：创建默认 ``SecretStore`` 并读取一个密钥。"""
    return SecretStore(dotenv_path=dotenv_path).get(name, required=required)
