"""
kr-backtest scanner — daily scan + scheduler.
"""
from __future__ import annotations

import sys
import os
import time
import threading
from datetime import datetime, timezone, timedelta
from typing import Any, Callable

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from backend.db import (
    save_signal_events,
    save_price_history,
    save_scan_run,
    get_conn,
)
from backend.signals import evaluate_all_signals
from backend.collector import KISClient, fetch_stock_universe

# Global scan state
SCAN_STATE: dict[str, Any] = {
    "running": False,
    "last_scan_date": None,
    "progress": 0,
    "total": 0,
}

KST = timezone(timedelta(hours=9))


def run_daily_scan(app_key: str, app_secret: str, is_demo: bool = False) -> dict[str, Any]:
    """
    Run full scan:
    1. Fetch KRX universe (KOSPI + KOSDAQ)
    2. Fetch OHLCV per symbol (260 days)
    3. Evaluate signals
    4. Save signal events + price history for symbols with signals
    5. Update scan_runs
    Returns: {'total': int, 'signals_found': int, 'duration': float, 'status': str}
    """
    if SCAN_STATE["running"]:
        return {"total": 0, "signals_found": 0, "duration": 0, "status": "already_running"}

    SCAN_STATE["running"] = True
    SCAN_STATE["progress"] = 0
    start_time = time.time()
    scan_date = datetime.now(KST).strftime("%Y-%m-%d")
    SCAN_STATE["last_scan_date"] = scan_date

    signals_found = 0
    total_scanned = 0
    error_msg = None

    try:
        # 1. Fetch universe
        universe = fetch_stock_universe()
        SCAN_STATE["total"] = len(universe)

        if not universe:
            save_scan_run(scan_date, "ALL", 0, 0, 0.0, "error", "Empty universe")
            return {"total": 0, "signals_found": 0, "duration": 0, "status": "error"}

        # 2. Create KIS client
        client = KISClient(app_key, app_secret, is_demo)

        # 3. Scan each symbol
        for idx, stock in enumerate(universe):
            SCAN_STATE["progress"] = idx + 1
            symbol = stock["symbol"]
            name = stock.get("name", symbol)
            market = stock.get("market", "")

            try:
                daily = client.fetch_daily_ohlcv(symbol, count=260)
                if len(daily) < 20:
                    total_scanned += 1
                    continue

                # Evaluate signals
                result = evaluate_all_signals(daily)
                total_scanned += 1

                if not result.get("signals"):
                    continue

                # Fetch financial data (optional, best effort)
                financial = None
                try:
                    financial = client.fetch_financial(symbol)
                except Exception:
                    pass

                # Re-evaluate with financial data if available
                if financial:
                    result = evaluate_all_signals(daily, financial)

                if not result.get("signals"):
                    continue

                signals_found += 1

                # Save signal event
                last_bar = daily[-1] if daily else {}
                event = {
                    "scan_date": scan_date,
                    "symbol": symbol,
                    "name": name,
                    "market": market,
                    "signals": result["signals"],
                    "price_close": result.get("trade_value_eok") and (last_bar.get("close")),
                    "volume": last_bar.get("volume"),
                    "trade_value_eok": result.get("trade_value_eok"),
                    "rsi14": result.get("rsi14"),
                    "trend_score": result.get("trend_score"),
                    "momentum_score": result.get("momentum_score"),
                    "quality_score": result.get("quality_score"),
                }
                save_signal_events([event])

                # Save price history for this symbol
                save_price_history(symbol, daily)

            except Exception:
                continue

        duration = time.time() - start_time
        status = "completed"

        save_scan_run(scan_date, "ALL", total_scanned, signals_found, duration, status)

        return {
            "total": total_scanned,
            "signals_found": signals_found,
            "duration": round(duration, 2),
            "status": status,
        }

    except Exception as e:
        duration = time.time() - start_time
        error_msg = str(e)
        save_scan_run(scan_date, "ALL", total_scanned, signals_found, duration, "error", error_msg)
        return {
            "total": total_scanned,
            "signals_found": signals_found,
            "duration": round(duration, 2),
            "status": "error",
        }
    finally:
        SCAN_STATE["running"] = False


def start_scheduler(get_settings_fn: Callable[[], dict[str, str]]) -> None:
    """
    Start background thread that runs daily scan at 15:35 KST.
    Skips if scan already completed for today.
    """
    def scheduler_loop():
        while True:
            now = datetime.now(KST)
            target = now.replace(hour=15, minute=35, second=0, microsecond=0)
            if now >= target:
                target = target + timedelta(days=1)
            sleep_seconds = (target - now).total_seconds()
            time.sleep(sleep_seconds)

            # Check if already scanned today
            today_str = datetime.now(KST).strftime("%Y-%m-%d")
            if SCAN_STATE.get("last_scan_date") == today_str:
                continue

            # Also check DB
            try:
                conn = get_conn()
                row = conn.execute(
                    "SELECT id FROM scan_runs WHERE scan_date = ? AND status = 'completed' LIMIT 1",
                    (today_str,),
                ).fetchone()
                conn.close()
                if row:
                    SCAN_STATE["last_scan_date"] = today_str
                    continue
            except Exception:
                pass

            settings = get_settings_fn()
            if settings.get("app_key") and settings.get("app_secret"):
                run_daily_scan(
                    settings["app_key"],
                    settings["app_secret"],
                    settings.get("is_demo", "false") == "true",
                )

    t = threading.Thread(target=scheduler_loop, daemon=True)
    t.start()
