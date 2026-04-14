"""
kr-backtest HTTP 서버 (port 19473) + REST API.
데이터 수집은 korea-stock-trading의 backtest_hook.py가 담당하므로
이 서버는 분석/조회만 제공한다. API 키 설정 불필요.
"""
from __future__ import annotations

import json
import os
import sys
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from typing import Any

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, BASE_DIR)

from backend.db import (
    get_signal_events,
    get_signal_stats,
    get_signal_scorecard,
    get_signal_price_path,
    get_stock_signal_history,
    get_price_history,
    get_conn,
)


class Handler(BaseHTTPRequestHandler):

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        routes = {
            "/api/scan-runs":               self.handle_scan_runs,
            "/api/scan/status":             self.handle_scan_status,
            "/api/signal-events":           self.handle_signal_events,
            "/api/signal-returns":          self.handle_signal_returns,
            "/api/analysis/signal-stats":   self.handle_signal_stats,
            "/api/analysis/signal-scorecard": self.handle_signal_scorecard,
            "/api/analysis/price-path":       self.handle_price_path,
            "/api/analysis/similar-now":    self.handle_similar_now,
            "/api/stock-history":           self.handle_stock_history,
            "/api/price-history":           self.handle_price_history,
        }

        if path in routes:
            try:
                routes[path](params)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
        elif path == "/" or path == "/index.html":
            self.serve_file(os.path.join(BASE_DIR, "index.html"), "text/html")
        elif path.startswith("/src/"):
            filename = path[1:]
            ext = filename.rsplit(".", 1)[-1]
            mime = {"js": "application/javascript", "css": "text/css"}.get(ext, "text/plain")
            self.serve_file(os.path.join(BASE_DIR, filename), mime)
        else:
            self.send_error(404)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def serve_file(self, filepath: str, mime: str) -> None:
        if not os.path.isfile(filepath):
            self.send_error(404)
            return
        with open(filepath, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", len(content))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(content)

    # ------------------------------------------------------------------
    # GET Handlers
    # ------------------------------------------------------------------

    def handle_scan_runs(self, params: dict) -> None:
        limit = int(params.get("limit", ["30"])[0])
        conn = get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM scan_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            self.send_json([dict(r) for r in rows])
        finally:
            conn.close()

    def handle_scan_status(self, params: dict) -> None:
        conn = get_conn()
        try:
            last_run = conn.execute(
                "SELECT scan_date, total_scanned, signals_found, duration_seconds, status FROM scan_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            total_events = conn.execute(
                "SELECT COUNT(*) AS cnt FROM signal_events"
            ).fetchone()["cnt"]
            total_history = conn.execute(
                "SELECT COUNT(*) AS cnt FROM price_history"
            ).fetchone()["cnt"]
            tracked_symbols = conn.execute(
                "SELECT COUNT(DISTINCT symbol) AS cnt FROM price_history"
            ).fetchone()["cnt"]
        finally:
            conn.close()

        self.send_json({
            "last_scan":       dict(last_run) if last_run else None,
            "total_events":    total_events,
            "total_history_rows": total_history,
            "tracked_symbols": tracked_symbols,
            "note": "데이터 수집은 korea-stock-trading 앱 스캔 시 자동으로 이루어집니다.",
        })

    def handle_signal_events(self, params: dict) -> None:
        date_from    = params.get("date_from", [None])[0]
        date_to      = params.get("date_to", [None])[0]
        symbol       = params.get("symbol", [None])[0]
        limit        = int(params.get("limit", ["500"])[0])
        signals_param = params.get("signals", [None])[0]
        signals      = signals_param.split(",") if signals_param else None

        events = get_signal_events(
            date_from=date_from,
            date_to=date_to,
            signals=signals,
            symbol=symbol,
            limit=limit,
        )
        self.send_json(events)

    def handle_signal_returns(self, params: dict) -> None:
        signal_name = params.get("signal", [None])[0]
        period      = params.get("period", ["20"])[0]
        col         = f"return_{period}d"

        conn = get_conn()
        try:
            if signal_name:
                rows = conn.execute(
                    f"""SELECT se.symbol, se.name, se.scan_date, sr.{col},
                               sr.max_gain_20d, sr.max_loss_20d
                        FROM signal_events se
                        JOIN signal_returns sr ON sr.signal_event_id = se.id
                        WHERE se.signals_json LIKE ?
                          AND sr.{col} IS NOT NULL
                        ORDER BY se.scan_date DESC LIMIT 200""",
                    (f"%{signal_name}%",),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""SELECT se.symbol, se.name, se.scan_date, sr.{col},
                               sr.max_gain_20d, sr.max_loss_20d
                        FROM signal_events se
                        JOIN signal_returns sr ON sr.signal_event_id = se.id
                        WHERE sr.{col} IS NOT NULL
                        ORDER BY se.scan_date DESC LIMIT 200"""
                ).fetchall()
            self.send_json([dict(r) for r in rows])
        finally:
            conn.close()

    def handle_signal_stats(self, params: dict) -> None:
        period = params.get("period", [None])[0]
        self.send_json(get_signal_stats(period=period))

    def handle_signal_scorecard(self, params: dict) -> None:
        signal_name = params.get("signal", [None])[0]
        period      = params.get("period", [None])[0]
        if not signal_name:
            self.send_json({"error": "signal parameter required"}, 400)
            return
        self.send_json(get_signal_scorecard(signal_name, period=period))

    def handle_price_path(self, params: dict) -> None:
        signal_name = params.get("signal", [None])[0]
        period      = params.get("period", [None])[0]
        if not signal_name:
            self.send_json({"error": "signal parameter required"}, 400)
            return
        self.send_json(get_signal_price_path(signal_name, period=period))

    def handle_stock_history(self, params: dict) -> None:
        symbol = params.get("symbol", [None])[0]
        if not symbol:
            self.send_json({"error": "symbol parameter required"}, 400)
            return
        self.send_json(get_stock_signal_history(symbol))

    def handle_price_history(self, params: dict) -> None:
        symbol    = params.get("symbol", [None])[0]
        date_from = params.get("date_from", [None])[0]
        date_to   = params.get("date_to", [None])[0]
        if not symbol:
            self.send_json({"error": "symbol parameter required"}, 400)
            return
        rows = get_price_history(symbol, date_from=date_from, date_to=date_to)
        self.send_json(rows)

    def handle_similar_now(self, params: dict) -> None:
        target_date = params.get("date", [None])[0]
        if not target_date:
            self.send_json({"error": "date parameter required"}, 400)
            return

        conn = get_conn()
        try:
            target_events = conn.execute(
                "SELECT signals_json FROM signal_events WHERE scan_date = ?",
                (target_date,),
            ).fetchall()

            if not target_events:
                self.send_json([])
                return

            target_signals: set[str] = set()
            for ev in target_events:
                try:
                    sigs = json.loads(ev["signals_json"] or "[]")
                    target_signals.update(sigs)
                except Exception:
                    pass

            if not target_signals:
                self.send_json([])
                return

            all_events = conn.execute(
                """SELECT se.*, sr.return_5d, sr.return_10d, sr.return_20d, sr.return_60d,
                          sr.max_gain_20d, sr.max_loss_20d
                   FROM signal_events se
                   LEFT JOIN signal_returns sr ON sr.signal_event_id = se.id
                   WHERE se.scan_date < ?
                   ORDER BY se.scan_date DESC LIMIT 2000""",
                (target_date,),
            ).fetchall()

            results = []
            for ev in all_events:
                try:
                    sigs = json.loads(ev["signals_json"] or "[]")
                except Exception:
                    sigs = []
                overlap = set(sigs) & target_signals
                if overlap:
                    d = dict(ev)
                    d["signals"] = sigs
                    d["overlap_signals"] = list(overlap)
                    d["overlap_count"] = len(overlap)
                    results.append(d)

            results.sort(key=lambda x: x["overlap_count"], reverse=True)
            self.send_json(results[:100])
        finally:
            conn.close()

    def log_message(self, format, *args):
        pass  # 로그 억제


def run_server(host: str = "0.0.0.0", port: int = 19471) -> None:
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"[KR-Backtest] 서버 시작: http://{host}:{port}")
    server.serve_forever()
