"""配置与密钥加载测试（不访问网络）。"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from investment_assistant.config import (
    PROJECT_ROOT,
    SecretNotFound,
    SecretStore,
    load_environment,
    load_settings,
)

SRC = PROJECT_ROOT / "src"


def _write_settings(tmp_path: Path) -> Path:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    path = config_dir / "settings.yaml"
    path.write_text(
        """
app:
  name: test-assistant
  timezone: Asia/Shanghai
database:
  path: data/test.db
  schema_path: database/schema.sql
  busy_timeout_ms: 1234
logging:
  dir: logs-test
  level: debug
  retention_days: 7
""",
        encoding="utf-8",
    )
    return path


def test_load_settings_resolves_relative_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("IA_DB_PATH", "IA_LOG_DIR", "IA_LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings(_write_settings(tmp_path), base_dir=tmp_path)
    assert settings.app.name == "test-assistant"
    assert settings.database.path == (tmp_path / "data/test.db").resolve()
    assert settings.database.schema_path == (tmp_path / "database/schema.sql").resolve()
    assert settings.database.busy_timeout_ms == 1234
    assert settings.logging.dir == (tmp_path / "logs-test").resolve()
    assert settings.logging.level == "debug"


def test_env_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IA_DB_PATH", str(tmp_path / "override.db"))
    monkeypatch.setenv("IA_LOG_DIR", str(tmp_path / "override-logs"))
    monkeypatch.setenv("IA_LOG_LEVEL", "warning")
    settings = load_settings(_write_settings(tmp_path), base_dir=tmp_path)
    assert settings.database.path == (tmp_path / "override.db").resolve()
    assert settings.logging.dir == (tmp_path / "override-logs").resolve()
    assert settings.logging.level == "WARNING"


def test_default_settings_file() -> None:
    settings = load_settings()
    assert settings.database.path == (PROJECT_ROOT / "data/investment_assistant.db").resolve()
    assert settings.database.schema_path == (PROJECT_ROOT / "database/schema.sql").resolve()
    assert settings.logging.dir == (PROJECT_ROOT / "logs").resolve()


def test_secret_store_env_and_dotenv_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("DEMO_KEY=from-dotenv\n", encoding="utf-8")
    dotenv.chmod(0o600)
    monkeypatch.delenv("DEMO_KEY", raising=False)

    assert SecretStore(dotenv_path=dotenv).get("DEMO_KEY") == "from-dotenv"

    monkeypatch.setenv("DEMO_KEY", "from-env")
    assert SecretStore(dotenv_path=dotenv).get("DEMO_KEY") == "from-env"


def test_secret_store_required_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MISSING_KEY", raising=False)
    with pytest.raises(SecretNotFound):
        SecretStore(dotenv_path=tmp_path / "missing.env").get("MISSING_KEY", required=True)


def test_secret_store_reads_dotenv_under_env_i(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("DEMO_KEY=from-dotenv\n", encoding="utf-8")
    dotenv.chmod(0o600)

    code = (
        "from investment_assistant.config import SecretStore\n"
        f"print(SecretStore(dotenv_path={str(dotenv)!r}).get('DEMO_KEY'))\n"
    )
    environment = {
        "HOME": str(tmp_path),
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(SRC),
    }
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "from-dotenv"


def test_secret_store_keychain_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_security = bin_dir / "security"
    fake_security.write_text("#!/bin/sh\necho keychain-secret\n", encoding="utf-8")
    fake_security.chmod(stat.S_IRWXU)

    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.delenv("DEMO_KEY", raising=False)

    store = SecretStore(dotenv_path=tmp_path / "missing.env")
    assert store.get("DEMO_KEY") == "keychain-secret"


def test_load_environment_does_not_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("DEMO_KEY=from-dotenv\n", encoding="utf-8")
    dotenv.chmod(0o600)
    monkeypatch.setenv("DEMO_KEY", "from-env")
    load_environment(dotenv)
    assert os.environ["DEMO_KEY"] == "from-env"


def test_no_hardcoded_secrets_in_source() -> None:
    pattern = re.compile(r"sk-[A-Za-z0-9]{8,}")
    for path in (PROJECT_ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not pattern.search(text), f"源码中出现疑似硬编码 Key：{path}"
