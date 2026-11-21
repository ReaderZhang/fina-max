"""命令行入口：行情更新与查询。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from investment_assistant.alerts.rules import RULE_MODES
from investment_assistant.analysis.service import (
    AnalysisError,
    TechnicalAnalysis,
    TechnicalAnalyzer,
)
from investment_assistant.analysis.technical import IndicatorParams
from investment_assistant.config import load_environment, load_settings
from investment_assistant.data_sources.akshare_source import AkshareSource
from investment_assistant.logging_setup import configure_logging
from investment_assistant.market.calendar import TradingCalendar
from investment_assistant.market.quotes import QuoteService
from investment_assistant.market.stocks import MAJOR_INDICES, StockService
from investment_assistant.messaging.macos import MacOSNotifier
from investment_assistant.models import (
    AlertRule,
    MarketQuote,
    Stock,
    TriggerMode,
)
from investment_assistant.storage.database import Database
from investment_assistant.symbols import SymbolError, normalize_symbol
from investment_assistant.timeutil import isoformat


def format_quote(stock: Stock, quote: MarketQuote) -> str:
    """把行情渲染为便于阅读的文本。"""
    pct = "-" if quote.pct_change is None else f"{quote.pct_change:+.2f}%"
    volume = "-" if quote.volume is None else f"{quote.volume:,.0f}"
    amount = "-" if quote.amount is None else f"{quote.amount:,.0f}"
    lines = [
        f"{stock.name}（{stock.symbol}）",
        f"行情时间：{quote.timestamp.isoformat(timespec='seconds')}",
        f"收盘价：{quote.close:.2f}",
        f"涨跌幅：{pct}",
        f"成交量：{volume}",
        f"成交额：{amount}",
        f"数据来源：{quote.source}",
        f"采集时间：{isoformat(quote.collected_at)}",
        f"是否收盘数据：{'是' if quote.is_final else '否'}",
    ]
    return "\n".join(lines)


def _trend_label(analysis: TechnicalAnalysis) -> str:
    ma = analysis.indicators.get("ma", {})
    ma20 = ma.get("ma20")
    ma60 = ma.get("ma60")
    alignment = analysis.derived.get("ma_alignment", "")
    if ma20 is None or ma60 is None:
        return "数据不足"
    price = analysis.price
    if " < " in alignment and price < ma20 and ma20 < ma60:
        return "中期趋势偏弱"
    if " > " in alignment and price > ma20 and ma20 > ma60:
        return "中期趋势偏强"
    return "震荡"


def _zone_label(zone: str) -> str:
    return {
        "overbought": "超买区间",
        "oversold": "超卖区间",
        "neutral": "中性区间",
        "unknown": "数据不足",
    }.get(zone, zone)


def _format_levels(levels: list[dict]) -> str:
    if not levels:
        return "无"
    return "；".join(f"{item['price']:.2f}（{item['basis']}）" for item in levels)


def format_analysis(analysis: TechnicalAnalysis) -> str:
    indicators = analysis.indicators
    derived = analysis.derived
    macd = indicators.get("macd", {})
    hist = macd.get("hist")
    lines = [
        f"{analysis.name}（{analysis.symbol}）技术分析",
        f"行情时间：{isoformat(analysis.quote_time)}（{'收盘' if analysis.is_final else '盘中'}）",
        f"指标计算时间：{isoformat(analysis.calculated_at)}",
        "",
        f"趋势：{_trend_label(analysis)}",
        f"均线：{derived.get('ma_alignment', '数据不足')}",
        f"MACD：DIF {macd.get('dif', '-')} / DEA {macd.get('dea', '-')} / "
        f"柱 {hist if hist is not None else '-'}"
        f"（{'正值' if hist is not None and hist >= 0 else '负值'}区域）",
        f"RSI：{indicators.get('rsi14', '-')}（{_zone_label(derived.get('rsi_zone', 'unknown'))}）",
        f"成交量：20 日量比 {derived.get('volume_ratio_20d', '-')}",
        f"波动率：ATR 占价格 {derived.get('atr_pct', '-')}%",
        f"支撑：{_format_levels(derived.get('support_levels', []))}",
        f"压力：{_format_levels(derived.get('resistance_levels', []))}",
        f"风险：{_risk_text(analysis)}",
        "",
        f"数据来源：{analysis.source}",
        "以上内容仅为信息整理，不构成投资建议。",
    ]
    warnings = analysis.data_quality.get("warnings") or []
    if warnings:
        lines.insert(-2, "数据提示：" + "；".join(warnings))
    return "\n".join(lines)


def _risk_text(analysis: TechnicalAnalysis) -> str:
    zone = analysis.derived.get("rsi_zone")
    trend = _trend_label(analysis)
    if zone == "oversold":
        return "短期跌幅较大，但超卖不等于反转，需等待趋势确认"
    if zone == "overbought":
        return "短期涨幅较大，注意回落风险"
    if trend == "中期趋势偏弱":
        return "尚未出现明确的趋势反转确认"
    if trend == "中期趋势偏强":
        return "趋势偏强，但需注意高位波动"
    return "方向不明，关注支撑和压力位的有效性"


def format_history(stock: Stock, quotes: list[MarketQuote]) -> str:
    lines = [f"{stock.name}（{stock.symbol}）最近 {len(quotes)} 个交易日"]
    for quote in quotes:
        pct = "-" if quote.pct_change is None else f"{quote.pct_change:+.2f}%"
        lines.append(
            f"{quote.timestamp.date().isoformat()}  "
            f"开 {quote.open:.2f}  高 {quote.high:.2f}  低 {quote.low:.2f}  "
            f"收 {quote.close:.2f}  涨跌 {pct}  量 {quote.volume or 0:,.0f}"
        )
    return "\n".join(lines)


def _indicator_params(settings) -> IndicatorParams:
    config = settings.indicators
    return IndicatorParams(
        ma_periods=tuple(config.ma_periods),
        macd_fast=config.macd_fast,
        macd_slow=config.macd_slow,
        macd_signal=config.macd_signal,
        rsi_period=config.rsi_period,
        boll_period=config.boll_period,
        boll_std=config.boll_std,
        boll_ddof=config.boll_ddof,
        atr_period=config.atr_period,
        adx_period=config.adx_period,
        volume_window=config.volume_window,
        version=config.params_version,
    )


def _build_database(settings) -> Database:
    database = Database(
        settings.database.path,
        schema_path=settings.database.schema_path,
        busy_timeout_ms=settings.database.busy_timeout_ms,
    )
    database.initialize()
    return database


def _cmd_update(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    source = AkshareSource()
    calendar = TradingCalendar.from_source(source)
    service = QuoteService(database, source, calendar, stock_service=StockService(database, source))

    symbols = list(args.symbols or [])
    if not symbols:
        symbols = [
            item.symbol for item in database.list_watchlist() if item.enabled
        ]
    include_indices = not args.no_indices
    if not symbols and not include_indices:
        print("没有指定股票，自选股为空，也没有启用指数更新。", file=sys.stderr)
        return 2

    summary = service.update_market(
        symbols, include_indices=include_indices, days=args.days
    )
    for result in summary.results:
        print(
            f"[更新] {result.symbol}  {result.rows} 行  因子 {result.factors}  "
            f"最后日期 {result.last_date}  来源 {result.source}"
        )
    for symbol, error in summary.errors:
        print(f"[失败] {symbol}  {error}", file=sys.stderr)
    return 0 if not summary.errors else 1


def _resolve_stock(database: Database, query: str) -> Stock | None:
    return StockService(database).resolve(query)


def _cmd_query(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    stock = _resolve_stock(database, args.query)
    if stock is None:
        print(
            f"未找到 {args.query!r}。先运行： investment-assistant update --indices",
            file=sys.stderr,
        )
        return 1
    quote = database.latest_quote(stock.symbol)
    if quote is None:
        print(f"{stock.name}（{stock.symbol}）还没有行情数据。", file=sys.stderr)
        print(f"先运行： investment-assistant update {stock.symbol}", file=sys.stderr)
        return 1

    if args.json:
        payload = {
            "stock": stock.model_dump(mode="json"),
            "quote": quote.model_dump(mode="json"),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_quote(stock, quote))
    return 0


def _cmd_history(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    stock = _resolve_stock(database, args.query)
    if stock is None:
        print(f"未找到 {args.query!r}。", file=sys.stderr)
        return 1
    quotes = database.get_quotes(stock.symbol, limit=args.days)
    if not quotes:
        print(f"{stock.name}（{stock.symbol}）还没有历史行情。", file=sys.stderr)
        return 1
    if args.json:
        payload = [quote.model_dump(mode="json") for quote in quotes]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_history(stock, quotes))
    return 0


def _cmd_indices(args, settings) -> int:
    print("\n".join(f"{symbol}  {name}" for symbol, name in MAJOR_INDICES.items()))
    return 0


def _cmd_analyze(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    stock = _resolve_stock(database, args.query)
    if stock is None:
        print(f"未找到 {args.query!r}。", file=sys.stderr)
        return 1
    try:
        analysis = TechnicalAnalyzer(database, _indicator_params(settings)).analyze(stock.symbol)
    except AnalysisError as exc:
        print(f"无法分析：{exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(analysis.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(format_analysis(analysis))
    return 0


def _cmd_indicators(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    stock = _resolve_stock(database, args.query)
    if stock is None:
        print(f"未找到 {args.query!r}。", file=sys.stderr)
        return 1
    try:
        analysis = TechnicalAnalyzer(database, _indicator_params(settings)).analyze(stock.symbol)
    except AnalysisError as exc:
        print(f"无法分析：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(analysis.indicators, ensure_ascii=False, indent=2))
    return 0


def _cmd_watchlist_add(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    item = database.add_watchlist(args.symbol, note=args.note)
    print(f"已添加自选股：{item.symbol}" + (f"（{item.note}）" if item.note else ""))
    return 0


def _cmd_watchlist_remove(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    stock = _resolve_stock(database, args.symbol)
    if stock is not None:
        symbol = stock.symbol
    else:
        try:
            symbol = normalize_symbol(args.symbol).canonical
        except SymbolError:
            symbol = args.symbol
    if database.remove_watchlist(symbol):
        print(f"已删除自选股：{symbol}")
        return 0
    print(f"自选股不存在：{symbol}", file=sys.stderr)
    return 1


def _cmd_watchlist_list(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    items = database.list_watchlist()
    if not items:
        print("自选股为空。")
        return 0
    for item in items:
        stock = database.get_stock(item.symbol)
        quote = database.latest_quote(item.symbol)
        status = "启用" if item.enabled else "停用"
        name = stock.name if stock else "-"
        if quote is None:
            print(f"{item.symbol}  {name}  {status}  无行情")
        else:
            pct = "-" if quote.pct_change is None else f"{quote.pct_change:+.2f}%"
            print(f"{item.symbol}  {name}  {status}  {quote.close:.2f}  {pct}")
    return 0


def _alert_params(args) -> dict:
    if args.type in ("price_above", "price_below"):
        if args.price is None:
            raise ValueError(f"{args.type} 需要 --price")
        return {"price": args.price}
    if args.type in ("pct_up", "pct_down"):
        if args.percent is None:
            raise ValueError(f"{args.type} 需要 --percent")
        return {"percent": args.percent}
    if args.type in ("cross_above_ma", "cross_below_ma"):
        return {"period": args.period}
    if args.type == "volume_spike":
        return {"multiplier": args.multiplier, "window": args.window}
    if args.type in ("rsi_above", "rsi_below"):
        if args.threshold is None:
            raise ValueError(f"{args.type} 需要 --threshold")
        return {"threshold": args.threshold}
    raise ValueError(f"未知规则类型：{args.type}")


def _cmd_alerts_add(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    if args.type not in RULE_MODES:
        print(f"未知规则类型：{args.type}", file=sys.stderr)
        return 2
    try:
        params = _alert_params(args)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    stock = _resolve_stock(database, args.symbol)
    if stock is not None:
        symbol = stock.symbol
    else:
        try:
            symbol = normalize_symbol(args.symbol).canonical
        except SymbolError:
            print(f"无法识别的股票代码：{args.symbol}", file=sys.stderr)
            return 2
    rule = database.create_alert_rule(
        AlertRule(
            symbol=symbol,
            rule_type=args.type,
            params=params,
            trigger_mode=TriggerMode(RULE_MODES[args.type]),
            cooldown_minutes=args.cooldown,
        )
    )
    print(f"已创建提醒 #{rule.id}：{rule.symbol} {rule.rule_type} {rule.params}")
    return 0


def _cmd_alerts_list(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    rules = database.list_alert_rules(symbol=args.symbol)
    if not rules:
        print("没有提醒规则。")
        return 0
    for rule in rules:
        enabled = "启用" if rule.enabled else "停用"
        print(
            f"#{rule.id}  {rule.symbol}  {rule.rule_type}  "
            f"{rule.trigger_mode.value}  {enabled}  {rule.params}"
        )
    return 0


def _cmd_alerts_toggle(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    enabled = args.action == "enable"
    if database.set_alert_rule_enabled(args.id, enabled):
        print(f"已{'启用' if enabled else '停用'}提醒 #{args.id}")
        return 0
    print(f"提醒不存在：#{args.id}", file=sys.stderr)
    return 1


def _cmd_alerts_events(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    events = database.list_alert_events(limit=args.limit)
    if not events:
        print("没有触发记录。")
        return 0
    for event in events:
        print(
            f"#{event.id}  {event.triggered_at.isoformat(timespec='seconds')}  "
            f"{event.symbol}  {event.delivery_status.value}  "
            f"{event.message or '-'}"
        )
    return 0


def _cmd_alerts_delete(args, settings) -> int:
    database = getattr(args, "database", None) or _build_database(settings)
    if database.delete_alert_rule(args.id):
        print(f"已删除提醒 #{args.id}")
        return 0
    print(f"提醒不存在：#{args.id}", file=sys.stderr)
    return 1


def _cmd_notify_test(args, settings) -> int:
    notifier = MacOSNotifier(sound=args.sound or settings.messaging.macos_sound)
    result = notifier.send(args.title, args.message)
    print(
        json.dumps(
            {
                "success": result.success,
                "channel": result.channel,
                "error": result.error,
            },
            ensure_ascii=False,
        )
    )
    return 0 if result.success else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="investment-assistant", description="A 股个人投资助理")
    parser.add_argument("--settings", type=Path, default=None, help="settings.yaml 路径")
    subparsers = parser.add_subparsers(dest="command", required=True)

    update = subparsers.add_parser("update", help="更新行情数据")
    update.add_argument("symbols", nargs="*", help="股票代码，例如 600519")
    update.add_argument("--days", type=int, default=500, help="历史交易日长度（默认 500）")
    update.add_argument("--no-indices", action="store_true", help="不更新主要指数")
    update.set_defaults(func=_cmd_update)

    query = subparsers.add_parser("query", help="查询最新行情")
    query.add_argument("query", help="股票代码或名称，例如 600519 / 上证指数")
    query.add_argument("--json", action="store_true", help="输出 JSON")
    query.set_defaults(func=_cmd_query)

    history = subparsers.add_parser("history", help="查询历史行情")
    history.add_argument("query", help="股票代码或名称")
    history.add_argument("--days", type=int, default=30, help="显示多少个交易日（默认 30）")
    history.add_argument("--json", action="store_true", help="输出 JSON")
    history.set_defaults(func=_cmd_history)

    indices = subparsers.add_parser("indices", help="列出主要指数")
    indices.set_defaults(func=_cmd_indices)

    watchlist = subparsers.add_parser("watchlist", help="自选股管理")
    watch_actions = watchlist.add_subparsers(dest="action", required=True)
    watch_add = watch_actions.add_parser("add", help="添加自选股")
    watch_add.add_argument("symbol")
    watch_add.add_argument("--note", default=None)
    watch_add.set_defaults(func=_cmd_watchlist_add)
    watch_remove = watch_actions.add_parser("remove", help="删除自选股")
    watch_remove.add_argument("symbol")
    watch_remove.set_defaults(func=_cmd_watchlist_remove)
    watch_list = watch_actions.add_parser("list", help="查看自选股")
    watch_list.set_defaults(func=_cmd_watchlist_list)

    alerts = subparsers.add_parser("alerts", help="提醒规则管理")
    alert_actions = alerts.add_subparsers(dest="action", required=True)
    alert_add = alert_actions.add_parser("add", help="创建提醒")
    alert_add.add_argument("symbol")
    alert_add.add_argument("type", choices=sorted(RULE_MODES))
    alert_add.add_argument("--price", type=float)
    alert_add.add_argument("--percent", type=float)
    alert_add.add_argument("--period", type=int, default=20)
    alert_add.add_argument("--multiplier", type=float, default=2.0)
    alert_add.add_argument("--window", type=int, default=20)
    alert_add.add_argument("--threshold", type=float)
    alert_add.add_argument("--cooldown", type=int, default=60)
    alert_add.set_defaults(func=_cmd_alerts_add)
    alert_list = alert_actions.add_parser("list", help="查看提醒")
    alert_list.add_argument("--symbol", default=None)
    alert_list.set_defaults(func=_cmd_alerts_list)
    for action_name, action_label in (("enable", "启用"), ("disable", "停用")):
        action_parser = alert_actions.add_parser(action_name, help=f"{action_label}提醒")
        action_parser.add_argument("id", type=int)
        action_parser.set_defaults(func=_cmd_alerts_toggle, action=action_name)
    alert_delete = alert_actions.add_parser("delete", help="删除提醒")
    alert_delete.add_argument("id", type=int)
    alert_delete.set_defaults(func=_cmd_alerts_delete)
    alert_events = alert_actions.add_parser("events", help="查看触发记录")
    alert_events.add_argument("--limit", type=int, default=20)
    alert_events.set_defaults(func=_cmd_alerts_events)

    analyze = subparsers.add_parser("analyze", help="技术分析")
    analyze.add_argument("query", help="股票代码或名称")
    analyze.add_argument("--json", action="store_true", help="输出 JSON")
    analyze.set_defaults(func=_cmd_analyze)

    indicators = subparsers.add_parser("indicators", help="输出指标数值")
    indicators.add_argument("query", help="股票代码或名称")
    indicators.set_defaults(func=_cmd_indicators)

    notify_test = subparsers.add_parser("notify-test", help="发送一条 macOS 测试通知")
    notify_test.add_argument("--title", default="投资助理测试")
    notify_test.add_argument("--message", default="这是一条来自投资助理的测试通知")
    notify_test.add_argument("--sound", default=None, help="例如 Glass")
    notify_test.set_defaults(func=_cmd_notify_test)
    return parser


def main(argv: list[str] | None = None, *, database: Database | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    load_environment()
    settings = load_settings(args.settings)
    configure_logging(
        settings.logging.dir,
        level=settings.logging.level,
        retention_days=settings.logging.retention_days,
        console=False,
    )

    args.database = database
    try:
        return args.func(args, settings)
    except Exception as exc:
        print(f"错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
