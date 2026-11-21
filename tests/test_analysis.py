"""技术分析服务与 CLI 测试（离线）。"""

from __future__ import annotations

import json
from datetime import datetime, time

import pandas as pd
import pytest

from investment_assistant.analysis.service import AnalysisError, TechnicalAnalyzer
from investment_assistant.main import main
from investment_assistant.models import (
    AdjustFactor,
    Exchange,
    Frequency,
    MarketQuote,
    SecurityType,
    Stock,
)
from investment_assistant.timeutil import SHANGHAI


def seed(database, fixtures_dir, *, with_factors: bool = True, limit: int | None = None) -> None:
    database.upsert_stock(
        Stock(
            symbol="600519.SH",
            name="贵州茅台",
            exchange=Exchange.SH,
            security_type=SecurityType.STOCK,
            board="主板",
        )
    )
    frame = pd.read_csv(fixtures_dir / "real_daily_600519.csv")
    if limit is not None:
        frame = frame.tail(limit)
    for row in frame.itertuples(index=False):
        trade_date = pd.Timestamp(row.date).date()
        database.upsert_quote(
            MarketQuote(
                symbol="600519.SH",
                timestamp=datetime.combine(trade_date, time(15, 0), tzinfo=SHANGHAI),
                frequency=Frequency.DAILY,
                open=float(row.open),
                high=float(row.high),
                low=float(row.low),
                close=float(row.close),
                volume=float(row.volume),
                amount=float(row.amount),
                turnover_rate=float(row.turnover) * 100,
                is_final=True,
                source="akshare:sina-daily",
            )
        )
    if with_factors:
        factors = pd.read_csv(fixtures_dir / "hfq_factors_600519.csv")
        for row in factors.itertuples(index=False):
            database.upsert_adjust_factor(
                AdjustFactor(
                    symbol="600519.SH",
                    trade_date=pd.Timestamp(row.date).date(),
                    factor=float(row.hfq_factor),
                    source="akshare",
                )
            )


def test_analyze_stock(database, fixtures_dir) -> None:
    seed(database, fixtures_dir)
    analysis = TechnicalAnalyzer(database).analyze("600519.SH")

    assert analysis.symbol == "600519.SH"
    assert analysis.name == "贵州茅台"
    assert analysis.price > 0
    assert analysis.is_final is True
    assert analysis.params_version == "v1"
    assert analysis.adjustment_type == "qfq"
    assert analysis.indicators["rsi14"] is not None
    assert analysis.indicators["ma"]["ma250"] is not None
    assert analysis.derived["returns"]["250d"] is not None
    assert len(analysis.recent_bars) == 20
    assert analysis.recent_bars[-1]["close"] == pytest.approx(round(analysis.price, 2))


def test_analysis_to_dict_is_json_serializable(database, fixtures_dir) -> None:
    seed(database, fixtures_dir)
    payload = TechnicalAnalyzer(database).analyze("600519.SH").to_dict()
    text = json.dumps(payload, ensure_ascii=False)
    assert "derived" in text
    assert payload["quote_time"].endswith("+08:00")


def test_missing_factors_raise(database, fixtures_dir) -> None:
    seed(database, fixtures_dir, with_factors=False)
    with pytest.raises(AnalysisError):
        TechnicalAnalyzer(database).analyze("600519.SH")


def test_insufficient_quotes_raise(database, fixtures_dir) -> None:
    seed(database, fixtures_dir, limit=1)
    with pytest.raises(AnalysisError):
        TechnicalAnalyzer(database).analyze("600519.SH")


def test_cli_analyze(database, fixtures_dir, capsys) -> None:
    seed(database, fixtures_dir)
    assert main(["analyze", "600519"], database=database) == 0
    output = capsys.readouterr().out
    assert "贵州茅台（600519.SH）技术分析" in output
    assert "均线：" in output
    assert "MACD：" in output
    assert "数据来源：" in output
    assert "不构成投资建议" in output


def test_cli_analyze_json(database, fixtures_dir, capsys) -> None:
    seed(database, fixtures_dir)
    assert main(["analyze", "600519", "--json"], database=database) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["symbol"] == "600519.SH"
    assert "derived" in payload


def test_cli_indicators(database, fixtures_dir, capsys) -> None:
    seed(database, fixtures_dir)
    assert main(["indicators", "600519"], database=database) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["rsi14"] is not None
    assert payload["ma"]["ma20"] is not None
