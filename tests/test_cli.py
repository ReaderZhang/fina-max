"""命令行行情查询测试（不联网）。"""

from __future__ import annotations

import json
from datetime import datetime

from investment_assistant.main import main
from investment_assistant.models import (
    Exchange,
    Frequency,
    MarketQuote,
    SecurityType,
    Stock,
)
from investment_assistant.timeutil import SHANGHAI


def seed(database) -> None:
    database.upsert_stock(
        Stock(
            symbol="600519.SH",
            name="贵州茅台",
            exchange=Exchange.SH,
            security_type=SecurityType.STOCK,
            board="主板",
        )
    )
    database.upsert_quote(
        MarketQuote(
            symbol="600519.SH",
            timestamp=datetime(2026, 11, 18, 15, 0, tzinfo=SHANGHAI),
            frequency=Frequency.DAILY,
            open=1404.0,
            high=1450.0,
            low=1394.0,
            close=1442.66,
            pre_close=1410.27,
            pct_change=2.3,
            volume=4177984,
            amount=5954834070,
            source="akshare:sina-daily",
        )
    )


def test_query_output(database, capsys) -> None:
    seed(database)
    assert main(["query", "600519"], database=database) == 0
    output = capsys.readouterr().out
    assert "贵州茅台（600519.SH）" in output
    assert "收盘价：1442.66" in output
    assert "数据来源：akshare:sina-daily" in output


def test_query_json(database, capsys) -> None:
    seed(database)
    assert main(["query", "600519", "--json"], database=database) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["stock"]["symbol"] == "600519.SH"
    assert payload["quote"]["close"] == 1442.66


def test_history_output(database, capsys) -> None:
    seed(database)
    assert main(["history", "600519", "--days", "5"], database=database) == 0
    output = capsys.readouterr().out
    assert "最近 1 个交易日" in output
    assert "2026-11-18" in output


def test_indices_output(database, capsys) -> None:
    assert main(["indices"], database=database) == 0
    output = capsys.readouterr().out
    assert "上证指数" in output
    assert "沪深 300" in output


def test_unknown_query_returns_error(database, capsys) -> None:
    assert main(["query", "不存在"], database=database) == 1
    assert "未找到" in capsys.readouterr().err
