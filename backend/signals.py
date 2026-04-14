"""
kr-backtest signal calculation module.
Ported from korea-stock-trading/backend/server.py — pure stdlib, no external deps.
"""
from __future__ import annotations

from typing import Any


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        stripped = value.replace(",", "").strip()
        if not stripped:
            return None
        try:
            return float(stripped)
        except ValueError:
            return None
    return None


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# RSI
# ---------------------------------------------------------------------------

def calculate_rsi(closes: list[float], period: int = 14) -> float | None:
    if period <= 0 or len(closes) <= period:
        return None

    gains: list[float] = []
    losses: list[float] = []
    for idx in range(1, period + 1):
        delta = closes[idx] - closes[idx - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    for idx in range(period + 1, len(closes)):
        delta = closes[idx] - closes[idx - 1]
        avg_gain = ((avg_gain * (period - 1)) + max(delta, 0.0)) / period
        avg_loss = ((avg_loss * (period - 1)) + max(-delta, 0.0)) / period

    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


# ---------------------------------------------------------------------------
# Trend Score (0~100)
# ---------------------------------------------------------------------------

def calculate_trend_score(
    daily_closes: list[float],
    monthly_closes: list[float],
    rsi14: float | None,
) -> int:
    score = 0.0

    # 1) daily momentum (0~40)
    if len(daily_closes) >= 21 and daily_closes[-21] > 0:
        daily_return = ((daily_closes[-1] / daily_closes[-21]) - 1.0) * 100.0
        score += ((_clamp(daily_return, -12.0, 12.0) + 12.0) / 24.0) * 40.0
    else:
        score += 20.0

    # 2) monthly momentum (0~25)
    if len(monthly_closes) >= 4 and monthly_closes[-4] > 0:
        monthly_return = ((monthly_closes[-1] / monthly_closes[-4]) - 1.0) * 100.0
        score += ((_clamp(monthly_return, -20.0, 20.0) + 20.0) / 40.0) * 25.0
    else:
        score += 12.5

    # 3) MA alignment (0~25)
    if len(daily_closes) >= 60:
        close_now = daily_closes[-1]
        ma20 = sum(daily_closes[-20:]) / 20.0
        ma60 = sum(daily_closes[-60:]) / 60.0
        if close_now > ma20 > ma60:
            score += 25.0
        elif close_now > ma20:
            score += 18.0
        elif close_now > ma60:
            score += 12.0
        else:
            score += 5.0
    elif len(daily_closes) >= 20:
        close_now = daily_closes[-1]
        ma20 = sum(daily_closes[-20:]) / 20.0
        score += 18.0 if close_now > ma20 else 8.0
    else:
        score += 12.0

    # 4) RSI balance (0~10)
    if rsi14 is None:
        score += 5.0
    elif 50.0 <= rsi14 <= 68.0:
        score += 10.0
    elif (45.0 <= rsi14 < 50.0) or (68.0 < rsi14 <= 75.0):
        score += 7.0
    elif (40.0 <= rsi14 < 45.0) or (75.0 < rsi14 <= 80.0):
        score += 4.0
    else:
        score += 2.0

    return int(round(_clamp(score, 0.0, 100.0)))


# ---------------------------------------------------------------------------
# Short Momentum Score (0~100)
# ---------------------------------------------------------------------------

def calculate_short_momentum_score(
    daily_closes: list[float],
    rsi14: float | None,
) -> int:
    score = 0.0

    # 1) 5-day return (0~35)
    if len(daily_closes) >= 6 and daily_closes[-6] > 0:
        ret_5d = ((daily_closes[-1] / daily_closes[-6]) - 1.0) * 100.0
        score += ((_clamp(ret_5d, -8.0, 8.0) + 8.0) / 16.0) * 35.0
    else:
        score += 17.5

    # 2) 10-day return (0~25)
    if len(daily_closes) >= 11 and daily_closes[-11] > 0:
        ret_10d = ((daily_closes[-1] / daily_closes[-11]) - 1.0) * 100.0
        score += ((_clamp(ret_10d, -12.0, 12.0) + 12.0) / 24.0) * 25.0
    else:
        score += 12.5

    # 3) MA5 vs MA20 spread (0~20)
    if len(daily_closes) >= 20:
        ma5 = sum(daily_closes[-5:]) / 5.0
        ma20 = sum(daily_closes[-20:]) / 20.0
        spread = ((ma5 / ma20) - 1.0) * 100.0 if ma20 else 0.0
        score += ((_clamp(spread, -4.0, 4.0) + 4.0) / 8.0) * 20.0
    elif len(daily_closes) >= 5:
        close_now = daily_closes[-1]
        ma5 = sum(daily_closes[-5:]) / 5.0
        score += 14.0 if close_now >= ma5 else 8.0
    else:
        score += 10.0

    # 4) momentum acceleration (0~10)
    if len(daily_closes) >= 8 and daily_closes[-4] > 0 and daily_closes[-7] > 0:
        recent_3d = ((daily_closes[-1] / daily_closes[-4]) - 1.0) * 100.0
        prev_3d = ((daily_closes[-4] / daily_closes[-7]) - 1.0) * 100.0
        accel = recent_3d - prev_3d
        score += ((_clamp(accel, -6.0, 6.0) + 6.0) / 12.0) * 10.0
    else:
        score += 5.0

    # 5) RSI balance (0~10)
    if rsi14 is None:
        score += 5.0
    elif 52.0 <= rsi14 <= 72.0:
        score += 10.0
    elif (46.0 <= rsi14 < 52.0) or (72.0 < rsi14 <= 78.0):
        score += 7.0
    elif (40.0 <= rsi14 < 46.0) or (78.0 < rsi14 <= 84.0):
        score += 4.0
    else:
        score += 2.0

    return int(round(_clamp(score, 0.0, 100.0)))


# ---------------------------------------------------------------------------
# Trade Value Surge
# ---------------------------------------------------------------------------

def has_trade_value_surge_signal(
    daily_series: list[dict[str, Any]],
    lookback_bars: int = 20,
    min_trade_value_eok: float = 500.0,
    min_change_percent: float = 3.0,
    min_signal_count: int = 1,
) -> bool:
    if not daily_series:
        return False
    window = daily_series[-max(2, lookback_bars):]
    if len(window) < 2:
        return False

    prev_close: float | None = None
    count = 0
    for row in window:
        close_price = _parse_float(row.get("close"))
        volume = _parse_float(row.get("volume"))
        if close_price is None or close_price <= 0:
            continue
        if prev_close is None or prev_close <= 0:
            prev_close = close_price
            continue
        if volume is None or volume <= 0:
            prev_close = close_price
            continue
        change_rate = ((close_price / prev_close) - 1.0) * 100.0
        trade_value_eok = (close_price * volume) / 100_000_000.0
        if trade_value_eok >= min_trade_value_eok and change_rate >= min_change_percent:
            count += 1
        prev_close = close_price

    return count >= max(1, min_signal_count)


# ---------------------------------------------------------------------------
# Consecutive Rise Days
# ---------------------------------------------------------------------------

def count_consecutive_rise_days(closes: list[float]) -> int:
    if len(closes) < 2:
        return 0
    count = 0
    for idx in range(len(closes) - 1, 0, -1):
        if closes[idx] > closes[idx - 1]:
            count += 1
        else:
            break
    return count


def is_consecutive_up(closes: list[float], rise_count: int) -> bool:
    if len(closes) < rise_count + 1:
        return False
    for idx in range(len(closes) - rise_count, len(closes)):
        if closes[idx] <= closes[idx - 1]:
            return False
    return True


# ---------------------------------------------------------------------------
# Monthly MA10 Breakout
# ---------------------------------------------------------------------------

def is_monthly_ma10_breakout(closes: list[float]) -> bool:
    if len(closes) < 11:
        return False
    prev_close = closes[-2]
    current_close = closes[-1]
    prev_ma10 = sum(closes[-11:-1]) / 10
    current_ma10 = sum(closes[-10:]) / 10
    return prev_close <= prev_ma10 and current_close > current_ma10


# ---------------------------------------------------------------------------
# Pullback Breakout
# ---------------------------------------------------------------------------

def is_pullback_breakout(closes: list[float]) -> bool:
    if len(closes) < 25:
        return False

    current_close = closes[-1]
    recent_window = closes[-21:-1]
    if not recent_window:
        return False
    prev_high = max(recent_window)
    if prev_high <= 0:
        return False
    if current_close < prev_high * 1.003:
        return False

    pullback_window = closes[-8:-1]
    rally_window = closes[-20:-8]
    if not pullback_window or not rally_window:
        return False

    pullback_low = min(pullback_window)
    rally_high = max(rally_window)
    if rally_high <= 0:
        return False
    pullback_depth = (rally_high - pullback_low) / rally_high
    if pullback_depth < 0.025:
        return False

    ma20_prev = sum(closes[-21:-1]) / 20.0
    ma20_curr = sum(closes[-20:]) / 20.0
    if ma20_prev <= 0:
        return False
    if pullback_low > ma20_prev * 1.03:
        return False
    if pullback_low < ma20_prev * 0.92:
        return False
    if ma20_curr < ma20_prev * 0.995:
        return False

    return True


# ---------------------------------------------------------------------------
# Long Quality Score
# ---------------------------------------------------------------------------

def calculate_long_quality_score(
    *,
    roe: float | None,
    debt_ratio: float | None,
    growth_metric: float | None,
    peg_ratio: float | None,
    earnings_yield: float | None,
    growth_consistency: float | None = None,
) -> float | None:
    score = 0.0
    weight = 0.0
    if roe is not None:
        score += max(0.0, min(1.0, roe / 20.0)) * 30.0
        weight += 30.0
    if debt_ratio is not None:
        score += (1.0 - max(0.0, min(1.0, debt_ratio / 200.0))) * 20.0
        weight += 20.0
    if growth_metric is not None:
        score += max(0.0, min(1.0, growth_metric / 25.0)) * 25.0
        weight += 25.0
    if peg_ratio is not None and peg_ratio > 0:
        score += (1.0 - max(0.0, min(1.0, (peg_ratio - 0.5) / 1.5))) * 15.0
        weight += 15.0
    if earnings_yield is not None:
        score += max(0.0, min(1.0, earnings_yield / 12.0)) * 10.0
        weight += 10.0
    if growth_consistency is not None:
        score += max(0.0, min(1.0, growth_consistency)) * 10.0
        weight += 10.0
    if weight <= 0:
        return None
    return round((score / weight) * 100.0, 2)


# ---------------------------------------------------------------------------
# Moving Average helpers
# ---------------------------------------------------------------------------

def calculate_moving_average(closes: list[float], window: int) -> float | None:
    if window <= 0 or len(closes) < window:
        return None
    return sum(closes[-window:]) / float(window)


def calculate_recent_high_ratio(closes: list[float], window: int) -> float | None:
    if window <= 0 or len(closes) < window:
        return None
    recent_high = max(closes[-window:])
    current_close = closes[-1] if closes else None
    if current_close is None or recent_high <= 0:
        return None
    return current_close / recent_high


# ---------------------------------------------------------------------------
# Aggregate period closes
# ---------------------------------------------------------------------------

def aggregate_period_closes(daily_series: list[dict[str, Any]], period: str) -> list[float]:
    """Aggregate daily bars into weekly ('W') or monthly ('M') close series."""
    if not daily_series:
        return []
    norm = period.strip().upper()
    if norm not in ("W", "M"):
        return []

    grouped: list[tuple[str, float]] = []
    current_key: str | None = None
    current_close: float | None = None

    for bar in daily_series:
        if not isinstance(bar, dict):
            continue
        raw_date = str(bar.get("date") or "").strip().replace("-", "")
        close_val = _parse_float(bar.get("close"))
        if close_val is None or len(raw_date) != 8:
            continue
        if norm == "W":
            try:
                from datetime import datetime as _dt
                dt = _dt.strptime(raw_date, "%Y%m%d")
                iso_y, iso_w, _ = dt.isocalendar()
                bucket = f"{iso_y:04d}-{iso_w:02d}"
            except ValueError:
                continue
        else:
            bucket = raw_date[:6]

        if bucket != current_key:
            if current_key is not None and current_close is not None:
                grouped.append((current_key, round(float(current_close), 2)))
            current_key = bucket
        current_close = float(close_val)

    if current_key is not None and current_close is not None:
        grouped.append((current_key, round(float(current_close), 2)))

    return [c for _, c in grouped]


# ---------------------------------------------------------------------------
# Top-level evaluate_all_signals
# ---------------------------------------------------------------------------

def evaluate_all_signals(
    daily_series: list[dict[str, Any]],
    financial_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Evaluate all signal conditions on a stock's daily OHLCV series.

    daily_series: [{'date': 'YYYY-MM-DD' or 'YYYYMMDD', 'open', 'high', 'low', 'close', 'volume'}, ...]
    financial_data: {'roe': float, 'debt_ratio': float, 'pe_ratio': float, 'sales_growth': float, ...}

    Returns: {
        'signals': list[str],
        'rsi14': float | None,
        'trend_score': int,
        'momentum_score': int,
        'quality_score': float | None,
        'trade_value_eok': float,
    }
    """
    signals: list[str] = []

    # Extract closes
    daily_closes: list[float] = []
    for bar in daily_series:
        c = _parse_float(bar.get("close")) if isinstance(bar, dict) else None
        if c is not None:
            daily_closes.append(c)

    weekly_closes = aggregate_period_closes(daily_series, "W")
    monthly_closes = aggregate_period_closes(daily_series, "M")

    rsi14 = calculate_rsi(daily_closes, 14)
    trend = calculate_trend_score(daily_closes, monthly_closes, rsi14)
    momentum = calculate_short_momentum_score(daily_closes, rsi14)

    # Compute latest trade value (억원)
    trade_value_eok = 0.0
    if daily_series:
        last = daily_series[-1]
        lc = _parse_float(last.get("close"))
        lv = _parse_float(last.get("volume"))
        if lc and lv:
            trade_value_eok = (lc * lv) / 100_000_000.0

    # --- Signal: 3거래일 연속 상승 ---
    if count_consecutive_rise_days(daily_closes) >= 3:
        signals.append("3거래일 연속 상승")

    # --- Signal: 2주 연속 상승 ---
    if is_consecutive_up(weekly_closes, 2):
        signals.append("2주 연속 상승")

    # --- Signal: 2개월 연속 상승 ---
    if is_consecutive_up(monthly_closes, 2):
        signals.append("2개월 연속 상승")

    # --- Signal: 월봉 10선 돌파 ---
    if is_monthly_ma10_breakout(monthly_closes):
        signals.append("월봉 10선 돌파")

    # --- Signal: 눌림 돌파 ---
    if is_pullback_breakout(daily_closes):
        signals.append("눌림 돌파")

    # --- Signal: 대금급등 신호 ---
    if has_trade_value_surge_signal(daily_series):
        signals.append("대금급등 신호")

    # --- Financial signals ---
    fin = financial_data or {}
    roe = _parse_float(fin.get("roe"))
    debt_ratio = _parse_float(fin.get("debt_ratio"))
    sales_growth = _parse_float(fin.get("sales_growth"))
    op_growth = _parse_float(fin.get("operating_profit_growth"))
    net_growth = _parse_float(fin.get("net_income_growth"))
    eps = _parse_float(fin.get("eps"))
    bps = _parse_float(fin.get("bps"))

    growth_candidates = [v for v in (op_growth, net_growth, sales_growth) if v is not None]
    growth_metric = max(growth_candidates) if growth_candidates else None

    price_val = daily_closes[-1] if daily_closes else None
    per_ratio = None
    if price_val and price_val > 0 and eps and eps > 0:
        per_ratio = price_val / eps
    pbr_ratio = None
    if price_val and price_val > 0 and bps and bps > 0:
        pbr_ratio = price_val / bps
    peg_ratio = None
    earnings_yield = None

    # --- Signal: 퀄리티 우량주 ---
    if (roe is not None and roe >= 15.0
            and debt_ratio is not None and debt_ratio <= 120.0
            and eps is not None and eps > 0):
        signals.append("퀄리티 우량주")

    # --- Signal: 성장 저평가 ---
    if per_ratio is not None and growth_metric is not None and growth_metric > 0:
        peg_ratio = per_ratio / growth_metric
    if (per_ratio is not None and 0 < per_ratio <= 20.0
            and growth_metric is not None and growth_metric >= 12.0
            and peg_ratio is not None and peg_ratio <= 1.5):
        signals.append("성장 저평가")

    # --- Signal: 실적 모멘텀 ---
    ma20 = calculate_moving_average(daily_closes, 20)
    ma60 = calculate_moving_average(daily_closes, 60)
    high_ratio = calculate_recent_high_ratio(daily_closes, 252)
    if (price_val is not None
            and growth_metric is not None and growth_metric >= 15.0
            and ma20 is not None and ma60 is not None
            and price_val > ma20 and ma20 > ma60
            and high_ratio is not None and high_ratio >= 0.85):
        signals.append("실적 모멘텀")

    # --- Signal: 매직 포뮬러 ---
    if per_ratio is not None and per_ratio > 0:
        earnings_yield = 100.0 / per_ratio
    if (earnings_yield is not None and earnings_yield >= 6.5
            and roe is not None and roe >= 12.0
            and debt_ratio is not None and debt_ratio <= 150.0
            and pbr_ratio is not None and pbr_ratio > 0):
        signals.append("매직 포뮬러")

    # Quality score
    growth_consistency = _parse_float(fin.get("growth_consistency"))
    quality_score = calculate_long_quality_score(
        roe=roe,
        debt_ratio=debt_ratio,
        growth_metric=growth_metric,
        peg_ratio=peg_ratio,
        earnings_yield=earnings_yield,
        growth_consistency=growth_consistency,
    )

    return {
        "signals": signals,
        "rsi14": round(rsi14, 2) if rsi14 is not None else None,
        "trend_score": trend,
        "momentum_score": momentum,
        "quality_score": quality_score,
        "trade_value_eok": round(trade_value_eok, 2),
    }
