"""测试公共配置。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def project_root() -> Path:
    return PROJECT_ROOT


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def fake_source(fixtures_dir: Path):
    from tests.helpers import FakeSource

    return FakeSource.from_fixtures(fixtures_dir)


@pytest.fixture
def trading_calendar(fake_source):
    from investment_assistant.market.calendar import TradingCalendar

    return TradingCalendar.from_source(fake_source)


@pytest.fixture
def database(tmp_path: Path, project_root: Path):
    from investment_assistant.storage.database import Database

    db = Database(tmp_path / "test.db", schema_path=project_root / "database" / "schema.sql")
    db.initialize()
    return db
