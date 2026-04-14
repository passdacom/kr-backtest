"""
kr-backtest DB module — SQLite with WAL mode.
Thread-safe via threading.Lock on write operations.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime
from typing import Any

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest.db")

_lock = threading.Lock()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add new columns to existing tables if missing."""
    existing = {row[1] for row in conn.execute("PRAGMA table_info(signal_returns)")}
    for col in ("max_gain_5d", "max_loss_5d", "max_gain_60d", "max_loss_60d"):
        if col not in existing:
            conn.execute(f"ALTER TABLE signal_returns ADD COLUMN {col} REAL")
    conn.commit()


def init_db() -> None:
    with _lock:
        conn = get_conn()
        try:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT
                );

                CREATE TABLE IF NOT EXISTS stock_universe (
                    symbol     TEXT,
                    name       TEXT,
                    market     TEXT,
                    active     INTEGER DEFAULT 1,
                    updated_at TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_stock_universe_symbol
                    ON stock_universe(symbol);

                CREATE TABLE IF NOT EXISTS signal_events (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_date       TEXT NOT NULL,
                    symbol          TEXT NOT NULL,
                    name            TEXT,
                    market          TEXT,
                    signals_json    TEXT,
                    price_close     REAL,
                    volume          INTEGER,
                    trade_value_eok REAL,
                    rsi14           REAL,
                    trend_score     REAL,
                    momentum_score  REAL,
                    quality_score   REAL,
                    raw_data_json   TEXT,
                    created_at      TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_signal_events_date
                    ON signal_events(scan_date);
                CREATE INDEX IF NOT EXISTS idx_signal_events_symbol
                    ON signal_events(symbol);

                CREATE TABLE IF NOT EXISTS price_history (
                    symbol TEXT NOT NULL,
                    date   TEXT NOT NULL,
                    open   REAL,
                    high   REAL,
                    low    REAL,
                    close  REAL,
                    volume INTEGER,
                    PRIMARY KEY (symbol, date)
                );

                CREATE TABLE IF NOT EXISTS signal_returns (
                    signal_event_id INTEGER PRIMARY KEY
                        REFERENCES signal_events(id) ON DELETE CASCADE,
                    return_5d       REAL,
                    return_10d      REAL,
                    return_20d      REAL,
                    return_60d      REAL,
                    max_gain_5d     REAL,
                    max_loss_5d     REAL,
                    max_gain_20d    REAL,
                    max_loss_20d    REAL,
                    max_gain_60d    REAL,
                    max_loss_60d    REAL,
                    updated_at      TEXT
                );

                CREATE TABLE IF NOT EXISTS scan_runs (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_date        TEXT,
                    market           TEXT,
                    total_scanned    INTEGER,
                    signals_found    INTEGER,
                    duration_seconds REAL,
                    status           TEXT,
                    error_msg        TEXT,
                    created_at       TEXT
                );
            """)
            conn.commit()
            _migrate(conn)
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

def save_settings(key: str, value: str) -> None:
    with _lock:
        conn = get_conn()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)",
                (key, value),
            )
            conn.commit()
        finally:
            conn.close()


def get_settings(key: str) -> str | None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None
    finally:
        conn.close()


def get_all_settings() -> dict[str, str]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Signal Events
# ---------------------------------------------------------------------------

def save_signal_events(events: list[dict[str, Any]]) -> None:
    if not events:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _lock:
        conn = get_conn()
        try:
            for ev in events:
                signals = ev.get("signals") or ev.get("signals_json") or []
                signals_json = json.dumps(signals, ensure_ascii=False) if isinstance(signals, list) else str(signals)
                raw_data = ev.get("raw_data") or ev.get("raw_data_json")
                raw_json = json.dumps(raw_data, ensure_ascii=False) if raw_data is not None else None
                conn.execute(
                    """INSERT INTO signal_events
                       (scan_date, symbol, name, market, signals_json,
                        price_close, volume, trade_value_eok,
                        rsi14, trend_score, momentum_score, quality_score,
                        raw_data_json, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        ev.get("scan_date"),
                        ev.get("symbol"),
                        ev.get("name"),
                        ev.get("market"),
                        signals_json,
                        ev.get("price_close"),
                        ev.get("volume"),
                        ev.get("trade_value_eok"),
                        ev.get("rsi14"),
                        ev.get("trend_score"),
                        ev.get("momentum_score"),
                        ev.get("quality_score"),
                        raw_json,
                        now,
                    ),
                )
            conn.commit()
        finally:
            conn.close()


def get_signal_events(
    date_from: str | None = None,
    date_to: str | None = None,
    signals: list[str] | None = None,
    symbol: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if date_from:
        clauses.append("scan_date >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("scan_date <= ?")
        params.append(date_to)
    if symbol:
        clauses.append("symbol = ?")
        params.append(symbol)

    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    sql = f"SELECT * FROM signal_events{where} ORDER BY scan_date DESC, id DESC LIMIT ?"
    params.append(limit)

    conn = get_conn()
    try:
        rows = conn.execute(sql, params).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["signals"] = json.loads(d.get("signals_json") or "[]")
            except Exception:
                d["signals"] = []
            if signals:
                if not any(s in d["signals"] for s in signals):
                    continue
            result.append(d)
        return result
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Price History
# ---------------------------------------------------------------------------

def save_price_history(symbol: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with _lock:
        conn = get_conn()
        try:
            for r in rows:
                date_val = str(r.get("date") or "").replace("-", "")
                if len(date_val) == 8:
                    date_val = f"{date_val[:4]}-{date_val[4:6]}-{date_val[6:8]}"
                conn.execute(
                    """INSERT OR REPLACE INTO price_history
                       (symbol, date, open, high, low, close, volume)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        symbol,
                        date_val,
                        r.get("open"),
                        r.get("high"),
                        r.get("low"),
                        r.get("close"),
                        r.get("volume"),
                    ),
                )
            conn.commit()
        finally:
            conn.close()


def get_price_history(
    symbol: str,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list[dict[str, Any]]:
    clauses = ["symbol = ?"]
    params: list[Any] = [symbol]
    if date_from:
        clauses.append("date >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("date <= ?")
        params.append(date_to)
    where = " WHERE " + " AND ".join(clauses)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM price_history{where} ORDER BY date ASC", params
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_next_trade_date(symbol: str, from_date: str, n_days: int) -> str | None:
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT date FROM price_history
               WHERE symbol = ? AND date > ?
               ORDER BY date ASC LIMIT ?""",
            (symbol, from_date, n_days),
        ).fetchall()
        if rows and len(rows) >= n_days:
            return rows[-1]["date"]
        return rows[-1]["date"] if rows else None
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Scan Runs
# ---------------------------------------------------------------------------

def save_scan_run(
    scan_date: str,
    market: str,
    total: int,
    found: int,
    duration: float,
    status: str,
    error_msg: str | None = None,
) -> int:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _lock:
        conn = get_conn()
        try:
            cur = conn.execute(
                """INSERT INTO scan_runs
                   (scan_date, market, total_scanned, signals_found,
                    duration_seconds, status, error_msg, created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (scan_date, market, total, found, duration, status, error_msg, now),
            )
            conn.commit()
            return cur.lastrowid or 0
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Signal Returns
# ---------------------------------------------------------------------------

def update_signal_returns(event_id: int, returns: dict[str, Any]) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _lock:
        conn = get_conn()
        try:
            conn.execute(
                """INSERT OR REPLACE INTO signal_returns
                   (signal_event_id, return_5d, return_10d, return_20d, return_60d,
                    max_gain_5d, max_loss_5d, max_gain_20d, max_loss_20d,
                    max_gain_60d, max_loss_60d, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    event_id,
                    returns.get("return_5d"),
                    returns.get("return_10d"),
                    returns.get("return_20d"),
                    returns.get("return_60d"),
                    returns.get("max_gain_5d"),
                    returns.get("max_loss_5d"),
                    returns.get("max_gain_20d"),
                    returns.get("max_loss_20d"),
                    returns.get("max_gain_60d"),
                    returns.get("max_loss_60d"),
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()


def get_pending_return_events() -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT se.* FROM signal_events se
               LEFT JOIN signal_returns sr ON sr.signal_event_id = se.id
               WHERE sr.signal_event_id IS NULL
               ORDER BY se.scan_date ASC, se.id ASC"""
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_signal_stats(period: str | None = None) -> list[dict[str, Any]]:
    params: list[Any] = []
    date_filter = ""
    if period == "3m":
        date_filter = "AND se.scan_date >= date('now', '-3 months')"
    elif period == "6m":
        date_filter = "AND se.scan_date >= date('now', '-6 months')"

    conn = get_conn()
    try:
        rows = conn.execute(
            f"""SELECT
                 j.value AS signal_name,
                 COUNT(DISTINCT se.id) AS event_count,
                 AVG(sr.return_5d)  AS avg_return_5d,
                 AVG(sr.return_20d) AS avg_return_20d,
                 AVG(sr.return_60d) AS avg_return_60d,
                 AVG(sr.max_gain_20d) AS avg_max_gain_20d,
                 AVG(sr.max_loss_20d) AS avg_max_loss_20d,
                 SUM(CASE WHEN sr.return_5d  > 0 THEN 1 ELSE 0 END) AS win_5d,
                 SUM(CASE WHEN sr.return_20d > 0 THEN 1 ELSE 0 END) AS win_20d,
                 SUM(CASE WHEN sr.return_60d > 0 THEN 1 ELSE 0 END) AS win_60d,
                 COUNT(sr.signal_event_id) AS evaluated_count
               FROM signal_events se,
                    json_each(se.signals_json) j
               LEFT JOIN signal_returns sr ON sr.signal_event_id = se.id
               WHERE 1=1 {date_filter}
               GROUP BY j.value
               ORDER BY event_count DESC"""
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            ev = d.get("evaluated_count") or 0
            d["win_rate_5d"]  = round(d["win_5d"]  / ev * 100, 1) if ev > 0 else None
            d["win_rate_20d"] = round(d["win_20d"] / ev * 100, 1) if ev > 0 else None
            d["win_rate_60d"] = round(d["win_60d"] / ev * 100, 1) if ev > 0 else None
            result.append(d)
        return result
    finally:
        conn.close()


def get_signal_scorecard(signal_name: str, period: str | None = None) -> dict[str, Any]:
    """Detailed scorecard for a single signal: distributions, MDD, per-stock breakdown."""
    date_filter = ""
    if period == "3m":
        date_filter = "AND se.scan_date >= date('now', '-3 months')"
    elif period == "6m":
        date_filter = "AND se.scan_date >= date('now', '-6 months')"

    conn = get_conn()
    try:
        rows = conn.execute(
            f"""SELECT se.scan_date, se.symbol, se.name, se.market,
                       se.price_close, se.rsi14, se.trend_score, se.momentum_score,
                       sr.return_5d, sr.return_20d, sr.return_60d,
                       sr.max_gain_5d, sr.max_loss_5d,
                       sr.max_gain_20d, sr.max_loss_20d,
                       sr.max_gain_60d, sr.max_loss_60d
                FROM signal_events se,
                     json_each(se.signals_json) j
                LEFT JOIN signal_returns sr ON sr.signal_event_id = se.id
                WHERE j.value = ? {date_filter}
                ORDER BY se.scan_date DESC""",
            (signal_name,),
        ).fetchall()

        events = [dict(r) for r in rows]
        evaluated = [e for e in events if e.get("return_20d") is not None]

        def safe_avg(vals):
            v = [x for x in vals if x is not None]
            return round(sum(v) / len(v), 2) if v else None

        def win_rate(vals):
            v = [x for x in vals if x is not None]
            return round(sum(1 for x in v if x > 0) / len(v) * 100, 1) if v else None

        # Return distribution buckets for histogram
        def bucket_distribution(vals):
            buckets = [
                ("< -10%", lambda x: x < -10),
                ("-10~-5%", lambda x: -10 <= x < -5),
                ("-5~0%", lambda x: -5 <= x < 0),
                ("0~5%", lambda x: 0 <= x < 5),
                ("5~10%", lambda x: 5 <= x < 10),
                ("10~20%", lambda x: 10 <= x < 20),
                ("> 20%", lambda x: x >= 20),
            ]
            v = [x for x in vals if x is not None]
            return [{"label": label, "count": sum(1 for x in v if fn(x))} for label, fn in buckets]

        r20 = [e.get("return_20d") for e in evaluated]
        r5  = [e.get("return_5d")  for e in evaluated]
        r60 = [e.get("return_60d") for e in evaluated]

        # Recent events (last 10)
        recent = events[:10]

        return {
            "signal_name": signal_name,
            "total_count": len(events),
            "evaluated_count": len(evaluated),
            "stats_5d": {
                "avg_return": safe_avg(r5),
                "win_rate": win_rate(r5),
                "avg_max_gain": safe_avg([e.get("max_gain_5d") for e in evaluated]),
                "avg_max_loss": safe_avg([e.get("max_loss_5d") for e in evaluated]),
            },
            "stats_20d": {
                "avg_return": safe_avg(r20),
                "win_rate": win_rate(r20),
                "avg_max_gain": safe_avg([e.get("max_gain_20d") for e in evaluated]),
                "avg_max_loss": safe_avg([e.get("max_loss_20d") for e in evaluated]),
            },
            "stats_60d": {
                "avg_return": safe_avg(r60),
                "win_rate": win_rate(r60),
                "avg_max_gain": safe_avg([e.get("max_gain_60d") for e in evaluated]),
                "avg_max_loss": safe_avg([e.get("max_loss_60d") for e in evaluated]),
            },
            "distribution_20d": bucket_distribution(r20),
            "recent_events": recent,
        }
    finally:
        conn.close()


def get_stock_signal_history(symbol: str) -> dict[str, Any]:
    """All signal events for a specific stock with returns."""
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT se.scan_date, se.symbol, se.name, se.market,
                      se.signals_json, se.price_close, se.rsi14,
                      se.trend_score, se.momentum_score,
                      sr.return_5d, sr.return_20d, sr.return_60d,
                      sr.max_gain_20d, sr.max_loss_20d
               FROM signal_events se
               LEFT JOIN signal_returns sr ON sr.signal_event_id = se.id
               WHERE se.symbol = ?
               ORDER BY se.scan_date DESC""",
            (symbol,),
        ).fetchall()
        events = []
        for r in rows:
            d = dict(r)
            try:
                d["signals"] = json.loads(d.get("signals_json") or "[]")
            except Exception:
                d["signals"] = []
            events.append(d)

        # Basic stats across all events
        evaluated = [e for e in events if e.get("return_20d") is not None]
        r20 = [e["return_20d"] for e in evaluated if e["return_20d"] is not None]
        win_rate_20d = round(sum(1 for x in r20 if x > 0) / len(r20) * 100, 1) if r20 else None
        avg_return_20d = round(sum(r20) / len(r20), 2) if r20 else None

        name = events[0]["name"] if events else symbol
        return {
            "symbol": symbol,
            "name": name,
            "total_events": len(events),
            "evaluated_count": len(evaluated),
            "avg_return_20d": avg_return_20d,
            "win_rate_20d": win_rate_20d,
            "events": events,
        }
    finally:
        conn.close()
