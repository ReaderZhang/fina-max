"""技术分析服务：读取数据库、生成前复权序列、计算指标和 derived。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from investment_assistant.analysis.derived import build_derived
from investment_assistant.analysis.qfq import build_qfq_frame
from investment_assistant.analysis.technical import IndicatorParams, compute_indicators
from investment_assistant.models import Frequency
from investment_assistant.storage.database import Database
from investment_assistant.timeutil import isoformat, now


class AnalysisError(RuntimeError):
    """无法生成分析结果（缺数据 / 缺复权因子等）。"""


@dataclass
class TechnicalAnalysis:
    symbol: str
    name: str
    price: float
    quote_time: datetime
    is_final: bool
    calculated_at: datetime
    params_version: str
    adjustment_type: str
    source: str
    indicators: dict[str, Any] = field(default_factory=dict)
    derived: dict[str, Any] = field(default_factory=dict)
    recent_bars: list[dict[str, Any]] = field(default_factory=list)
    data_quality: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "price": self.price,
            "quote_time": isoformat(self.quote_time),
            "is_final": self.is_final,
            "calculated_at": isoformat(self.calculated_at),
            "params_version": self.params_version,
            "adjustment_type": self.adjustment_type,
            "source": self.source,
            "indicators": self.indicators,
            "derived": self.derived,
            "recent_bars": self.recent_bars,
            "data_quality": self.data_quality,
        }


def _number(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(number) or np.isinf(number):
        return None
    return round(number, digits)


class TechnicalAnalyzer:
    """按需计算技术分析，不把指标落库。"""

    def __init__(
        self,
        database: Database,
        params: IndicatorParams | None = None,
        *,
        history_limit: int = 600,
        clock=now,
    ) -> None:
        self.database = database
        self.params = params or IndicatorParams()
        self.history_limit = history_limit
        self._clock = clock

    def analyze(self, symbol: str) -> TechnicalAnalysis:
        stock = self.database.get_stock(symbol)
        if stock is None:
            raise AnalysisError(f"股票不存在：{symbol}，请先更新行情")

        quotes = self.database.get_quotes(
            symbol,
            frequency=Frequency.DAILY,
            limit=self.history_limit,
        )
        if len(quotes) < 2:
            raise AnalysisError(f"{symbol} 历史行情不足，无法计算指标")

        factors = self.database.get_adjust_factors(symbol)
        if not factors:
            raise AnalysisError(f"{symbol} 缺少复权因子，无法生成前复权序列")

        frame = self._quotes_to_frame(quotes)
        qfq = build_qfq_frame(frame, self._factors_to_frame(factors))
        indicators = compute_indicators(qfq, self.params)
        derived = build_derived(qfq, indicators, self.params)

        latest = quotes[-1]
        warnings: list[str] = []
        if len(qfq) < max(self.params.ma_periods):
            warnings.append(
                f"历史不足 {max(self.params.ma_periods)} 个交易日，部分长周期指标不可用"
            )
        if not latest.is_final:
            warnings.append("当日行情未收盘，指标为盘中值")

        analysis = TechnicalAnalysis(
            symbol=stock.symbol,
            name=stock.name,
            price=float(qfq["close"].iloc[-1]),
            quote_time=latest.timestamp,
            is_final=latest.is_final,
            calculated_at=self._clock(),
            params_version=self.params.version,
            adjustment_type="qfq",
            source=latest.source,
            indicators=self._indicator_payload(indicators),
            derived=derived,
            recent_bars=self._recent_bars(qfq),
            data_quality={
                "is_suspended": False,
                "is_stale": not latest.is_final,
                "missing_fields": [],
                "warnings": warnings,
            },
        )
        return analysis

    @staticmethod
    def _quotes_to_frame(quotes) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "date": quote.timestamp,
                    "open": quote.open,
                    "high": quote.high,
                    "low": quote.low,
                    "close": quote.close,
                    "volume": quote.volume,
                    "amount": quote.amount,
                }
                for quote in quotes
            ]
        )

    @staticmethod
    def _factors_to_frame(factors) -> pd.DataFrame:
        return pd.DataFrame(
            [{"trade_date": item.trade_date, "factor": item.factor} for item in factors]
        )

    def _indicator_payload(self, indicators: pd.DataFrame) -> dict[str, Any]:
        last = indicators.iloc[-1]
        return {
            "calculated_at": isoformat(self._clock()),
            "adjustment_type": "qfq",
            "params_version": self.params.version,
            "ma": {
                f"ma{period}": _number(last.get(f"ma{period}"))
                for period in self.params.ma_periods
            },
            "macd": {
                "dif": _number(last.get("macd_dif")),
                "dea": _number(last.get("macd_dea")),
                "hist": _number(last.get("macd_hist")),
            },
            "rsi14": _number(last.get("rsi")),
            "boll": {
                "upper": _number(last.get("boll_upper")),
                "mid": _number(last.get("boll_mid")),
                "lower": _number(last.get("boll_lower")),
            },
            "atr14": _number(last.get("atr")),
            "obv": _number(last.get("obv"), 2),
            "adx14": _number(last.get("adx")),
        }

    @staticmethod
    def _recent_bars(qfq: pd.DataFrame, count: int = 20) -> list[dict[str, Any]]:
        frame = qfq.copy()
        frame["pct_change"] = frame["close"].pct_change() * 100
        bars = []
        for row in frame.tail(count).itertuples(index=False):
            bars.append(
                {
                    "date": row.date.strftime("%Y-%m-%d")
                    if hasattr(row.date, "strftime")
                    else str(row.date),
                    "open": _number(row.open, 2),
                    "high": _number(row.high, 2),
                    "low": _number(row.low, 2),
                    "close": _number(row.close, 2),
                    "pct_change": _number(row.pct_change, 2),
                    "volume": _number(getattr(row, "volume", None), 0),
                }
            )
        return bars
