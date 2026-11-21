-- Phase 1 数据库结构（按 PRD.md 第四章）
-- 所有时间字段使用带时区的 ISO 8601 字符串（Asia/Shanghai）。
-- 布尔字段使用 INTEGER 0/1；JSON 字段使用 TEXT 存储 JSON 文本。
-- 本文件可重复执行（CREATE ... IF NOT EXISTS）。

CREATE TABLE IF NOT EXISTS stocks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT    NOT NULL UNIQUE,
    name            TEXT    NOT NULL,
    exchange        TEXT    NOT NULL CHECK (exchange IN ('SH', 'SZ', 'BJ')),
    security_type   TEXT    NOT NULL CHECK (security_type IN ('stock', 'index')),
    board           TEXT,
    industry        TEXT,
    list_status     TEXT    NOT NULL DEFAULT '上市',
    is_st           INTEGER NOT NULL DEFAULT 0 CHECK (is_st IN (0, 1)),
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS market_quotes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT    NOT NULL,
    timestamp       TEXT    NOT NULL,
    frequency       TEXT    NOT NULL CHECK (frequency IN ('daily', 'snapshot')),
    open            REAL,
    high            REAL,
    low             REAL,
    close           REAL    NOT NULL,
    pre_close       REAL,
    pct_change      REAL,
    volume          REAL,
    amount          REAL,
    turnover_rate   REAL,
    is_final        INTEGER NOT NULL DEFAULT 1 CHECK (is_final IN (0, 1)),
    source          TEXT    NOT NULL,
    collected_at    TEXT    NOT NULL,
    UNIQUE (symbol, timestamp, frequency)
);

CREATE TABLE IF NOT EXISTS adjust_factors (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT    NOT NULL,
    trade_date      TEXT    NOT NULL,
    factor          REAL    NOT NULL CHECK (factor > 0),
    source          TEXT    NOT NULL,
    collected_at    TEXT    NOT NULL,
    UNIQUE (symbol, trade_date)
);

CREATE TABLE IF NOT EXISTS technical_indicators (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT    NOT NULL,
    timestamp       TEXT    NOT NULL,
    adjustment_type TEXT    NOT NULL DEFAULT 'qfq',
    params_version  TEXT    NOT NULL DEFAULT 'v1',
    ma5             REAL,
    ma10            REAL,
    ma20            REAL,
    ma60            REAL,
    ma120           REAL,
    ma250           REAL,
    macd_dif        REAL,
    macd_dea        REAL,
    macd_hist       REAL,
    rsi             REAL,
    boll_upper      REAL,
    boll_mid        REAL,
    boll_lower      REAL,
    atr             REAL,
    obv             REAL,
    adx             REAL,
    calculated_at   TEXT    NOT NULL,
    UNIQUE (symbol, timestamp, params_version)
);

CREATE TABLE IF NOT EXISTS watchlists (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT    NOT NULL UNIQUE,
    created_at      TEXT    NOT NULL,
    enabled         INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    note            TEXT
);

CREATE TABLE IF NOT EXISTS alert_rules (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol              TEXT    NOT NULL,
    rule_type           TEXT    NOT NULL,
    params              TEXT    NOT NULL DEFAULT '{}',
    trigger_mode        TEXT    NOT NULL CHECK (trigger_mode IN ('cross', 'condition')),
    last_state          TEXT,
    enabled             INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    cooldown_minutes    INTEGER NOT NULL DEFAULT 0,
    last_triggered_at   TEXT,
    created_at          TEXT    NOT NULL,
    updated_at          TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS alert_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id             INTEGER NOT NULL,
    symbol              TEXT    NOT NULL,
    triggered_at        TEXT    NOT NULL,
    trigger_value       REAL,
    quote_timestamp     TEXT,
    source              TEXT,
    message             TEXT,
    delivery_channel    TEXT,
    delivery_status     TEXT    NOT NULL DEFAULT 'pending'
                        CHECK (delivery_status IN ('pending', 'sent', 'failed')),
    delivered_at        TEXT
);

CREATE TABLE IF NOT EXISTS research_reports (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type     TEXT    NOT NULL,
    title           TEXT    NOT NULL,
    content         TEXT    NOT NULL,
    model           TEXT,
    data_snapshot   TEXT,
    created_at      TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS api_usage (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    model                   TEXT    NOT NULL,
    task_type               TEXT    NOT NULL,
    input_tokens_cache_hit  INTEGER NOT NULL DEFAULT 0,
    input_tokens_cache_miss INTEGER NOT NULL DEFAULT 0,
    output_tokens           INTEGER NOT NULL DEFAULT 0,
    estimated_cost          REAL    NOT NULL DEFAULT 0,
    related_report_id       INTEGER,
    created_at              TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS news (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT    NOT NULL,
    content         TEXT,
    source          TEXT    NOT NULL,
    url             TEXT,
    published_at    TEXT,
    collected_at    TEXT    NOT NULL,
    category        TEXT,
    related_symbols TEXT,
    importance      INTEGER
);

CREATE INDEX IF NOT EXISTS idx_market_quotes_symbol_ts
    ON market_quotes (symbol, timestamp);

CREATE INDEX IF NOT EXISTS idx_adjust_factors_symbol
    ON adjust_factors (symbol);

CREATE INDEX IF NOT EXISTS idx_alert_rules_symbol
    ON alert_rules (symbol);

CREATE INDEX IF NOT EXISTS idx_alert_events_triggered_at
    ON alert_events (triggered_at);

CREATE INDEX IF NOT EXISTS idx_api_usage_created_at
    ON api_usage (created_at);

CREATE INDEX IF NOT EXISTS idx_news_published_at
    ON news (published_at);
