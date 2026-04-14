"""
kr-backtest performance — forward return calculation for signal events.
"""
from __future__ import annotations

from typing import Any

from backend.db import get_pending_return_events, get_price_history, update_signal_returns


def calculate_forward_return(
    price_history: list[dict[str, Any]],
    entry_date: str,
    n_trading_days: int,
) -> float | None:
    """
    Calculate return after n_trading_days from entry_date.
    price_history: [{'date': 'YYYY-MM-DD', 'close': float}, ...] sorted by date asc.
    """
    # Find entry index
    entry_idx = None
    for i, row in enumerate(price_history):
        if row.get("date", "") >= entry_date:
            entry_idx = i
            break

    if entry_idx is None:
        return None

    entry_close = price_history[entry_idx].get("close")
    if entry_close is None or entry_close <= 0:
        return None

    target_idx = entry_idx + n_trading_days
    if target_idx >= len(price_history):
        return None

    target_close = price_history[target_idx].get("close")
    if target_close is None:
        return None

    return round(((target_close / entry_close) - 1.0) * 100.0, 4)


def calculate_max_gain_loss_20d(
    price_history: list[dict[str, Any]],
    entry_date: str,
) -> tuple[float | None, float | None]:
    """
    Calculate max gain and max loss within 20 trading days from entry_date.
    """
    entry_idx = None
    for i, row in enumerate(price_history):
        if row.get("date", "") >= entry_date:
            entry_idx = i
            break

    if entry_idx is None:
        return None, None

    entry_close = price_history[entry_idx].get("close")
    if entry_close is None or entry_close <= 0:
        return None, None

    end_idx = min(entry_idx + 20, len(price_history) - 1)
    if end_idx <= entry_idx:
        return None, None

    max_gain = None
    max_loss = None

    for i in range(entry_idx + 1, end_idx + 1):
        close = price_history[i].get("close")
        if close is None:
            continue
        ret = ((close / entry_close) - 1.0) * 100.0
        if max_gain is None or ret > max_gain:
            max_gain = ret
        if max_loss is None or ret < max_loss:
            max_loss = ret

    if max_gain is not None:
        max_gain = round(max_gain, 4)
    if max_loss is not None:
        max_loss = round(max_loss, 4)

    return max_gain, max_loss


def update_all_returns() -> int:
    """
    Calculate and save forward returns for all signal_events missing signal_returns.
    Returns: number of events updated.
    """
    events = get_pending_return_events()
    updated = 0

    for event in events:
        symbol = event["symbol"]
        scan_date = event["scan_date"]
        history = get_price_history(symbol, date_from=scan_date)

        if len(history) < 5:
            continue

        returns: dict[str, Any] = {
            "return_5d": calculate_forward_return(history, scan_date, 5),
            "return_10d": calculate_forward_return(history, scan_date, 10),
            "return_20d": calculate_forward_return(history, scan_date, 20),
            "return_60d": calculate_forward_return(history, scan_date, 60),
        }

        max_gain, max_loss = calculate_max_gain_loss_20d(history, scan_date)
        returns["max_gain_20d"] = max_gain
        returns["max_loss_20d"] = max_loss

        update_signal_returns(event["id"], returns)
        updated += 1

    return updated
