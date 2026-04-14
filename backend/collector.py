"""
kr-backtest data collector — KIS API client & KRX universe fetcher.
Pure stdlib only (urllib, json, re, time, threading).
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from html import unescape
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

KIS_REAL_URL = "https://openapi.koreainvestment.com:9443"
KIS_DEMO_URL = "https://openapivts.koreainvestment.com:29443"

# Throttle: minimum ms between KIS API calls
_API_THROTTLE_MS = 80
_last_call_lock = threading.Lock()
_last_call_ts: float = 0.0


def _throttle() -> None:
    global _last_call_ts
    with _last_call_lock:
        now = time.time()
        elapsed_ms = (now - _last_call_ts) * 1000.0
        if elapsed_ms < _API_THROTTLE_MS:
            time.sleep((_API_THROTTLE_MS - elapsed_ms) / 1000.0)
        _last_call_ts = time.time()


def _parse_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        s = value.replace(",", "").strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _parse_int(value: Any) -> int | None:
    f = _parse_float(value)
    return int(f) if f is not None else None


def _pick(row: dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def _http_request(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 15,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Make an HTTP request and return (body_dict, response_headers)."""
    data = json.dumps(payload).encode("utf-8") if payload else None
    req = Request(url=url, method=method, headers=headers or {}, data=data)
    with urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
    try:
        body = json.loads(raw)
    except Exception:
        body = {}
    return body, resp_headers


# ---------------------------------------------------------------------------
# HTML table parsing helpers (for KRX)
# ---------------------------------------------------------------------------

def _decode_http_bytes(raw: bytes) -> str:
    for enc in ("utf-8", "cp949", "euc-kr"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def _strip_html_tags(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_html_table_rows(html_text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    tr_blocks = re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, flags=re.IGNORECASE | re.DOTALL)
    for block in tr_blocks:
        cells_raw = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", block, flags=re.IGNORECASE | re.DOTALL)
        if not cells_raw:
            continue
        cells = [_strip_html_tags(c) for c in cells_raw]
        if any(c for c in cells):
            rows.append(cells)
    return rows


# ---------------------------------------------------------------------------
# KRX Stock Universe
# ---------------------------------------------------------------------------

def _fetch_krx_stock_master_market(market: str) -> list[dict[str, str]]:
    market_key = str(market or "").upper()
    market_type_map = {"KOSPI": "stockMkt", "KOSDAQ": "kosdaqMkt"}
    market_type = market_type_map.get(market_key)
    if not market_type:
        return []

    url = f"https://kind.krx.co.kr/corpgeneral/corpList.do?method=download&marketType={market_type}"
    req = Request(
        url=url,
        method="GET",
        headers={
            "accept": "text/html,application/xhtml+xml",
            "user-agent": "Mozilla/5.0",
            "referer": "https://kind.krx.co.kr/corpgeneral/corpList.do",
        },
    )
    try:
        with urlopen(req, timeout=15) as resp:
            html_text = _decode_http_bytes(resp.read())
    except Exception:
        return []

    rows = _parse_html_table_rows(html_text)
    if not rows:
        return []

    header_index = -1
    name_col = -1
    symbol_col = -1
    for idx, row in enumerate(rows):
        normalized = [re.sub(r"\s+", "", str(cell or "")) for cell in row]
        if "회사명" in normalized and "종목코드" in normalized:
            header_index = idx
            name_col = normalized.index("회사명")
            symbol_col = normalized.index("종목코드")
            break
    if header_index < 0 or name_col < 0 or symbol_col < 0:
        return []

    items: list[dict[str, str]] = []
    for row in rows[header_index + 1:]:
        if len(row) <= max(name_col, symbol_col):
            continue
        name = str(row[name_col] or "").strip()
        symbol = re.sub(r"\D", "", str(row[symbol_col] or "").strip())
        if not name or not re.fullmatch(r"\d{6}", symbol):
            continue
        items.append({"symbol": symbol, "name": name, "market": market_key})
    return items


def fetch_stock_universe() -> list[dict[str, str]]:
    """Fetch KOSPI + KOSDAQ full stock list from KRX."""
    merged: list[dict[str, str]] = []
    seen: set[str] = set()
    for market in ("KOSPI", "KOSDAQ"):
        for item in _fetch_krx_stock_master_market(market):
            symbol = item.get("symbol", "").strip()
            if not symbol or symbol in seen:
                continue
            seen.add(symbol)
            merged.append({
                "symbol": symbol,
                "name": item.get("name", "").strip() or symbol,
                "market": market,
            })
    return merged


# ---------------------------------------------------------------------------
# KIS API Client
# ---------------------------------------------------------------------------

class KISClient:
    def __init__(self, app_key: str, app_secret: str, is_demo: bool = False) -> None:
        self.app_key = app_key
        self.app_secret = app_secret
        self.base_url = KIS_DEMO_URL if is_demo else KIS_REAL_URL
        self._token: str | None = None
        self._token_expires: float = 0.0
        self._token_lock = threading.Lock()

    # -----------------------------------------------------------------------
    # Token
    # -----------------------------------------------------------------------

    def get_token(self) -> str:
        with self._token_lock:
            if self._token and self._token_expires > time.time() + 60:
                return self._token

        url = f"{self.base_url}/oauth2/tokenP"
        try:
            body, _ = _http_request(
                method="POST",
                url=url,
                headers={
                    "content-type": "application/json",
                    "accept": "text/plain",
                    "charset": "UTF-8",
                },
                payload={
                    "grant_type": "client_credentials",
                    "appkey": self.app_key,
                    "appsecret": self.app_secret,
                },
            )
        except Exception:
            return self._token or ""

        token = body.get("access_token")
        if not token:
            return self._token or ""

        expires_at = time.time() + 6 * 3600
        expired_text = body.get("access_token_token_expired")
        if isinstance(expired_text, str):
            try:
                parsed_dt = datetime.strptime(expired_text, "%Y-%m-%d %H:%M:%S")
                parsed_ts = parsed_dt.timestamp()
                if parsed_ts > time.time() + 300:
                    expires_at = parsed_ts
            except ValueError:
                pass

        with self._token_lock:
            self._token = str(token)
            self._token_expires = expires_at

        return str(token)

    # -----------------------------------------------------------------------
    # Internal GET
    # -----------------------------------------------------------------------

    def _kis_get(
        self,
        path: str,
        tr_id: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        _throttle()
        token = self.get_token()
        if not token:
            return {}

        query = urlencode({k: "" if v is None else str(v) for k, v in params.items()})
        url = f"{self.base_url}{path}?{query}"

        try:
            body, _ = _http_request(
                method="GET",
                url=url,
                headers={
                    "content-type": "application/json",
                    "accept": "text/plain",
                    "charset": "UTF-8",
                    "authorization": f"Bearer {token}",
                    "appkey": self.app_key,
                    "appsecret": self.app_secret,
                    "tr_id": tr_id,
                    "custtype": "P",
                },
            )
        except Exception:
            return {}

        if body.get("rt_cd") != "0":
            return {}
        return body

    # -----------------------------------------------------------------------
    # Public API: Daily OHLCV
    # -----------------------------------------------------------------------

    def fetch_daily_ohlcv(self, symbol: str, market: str = "J", count: int = 260) -> list[dict[str, Any]]:
        """
        Fetch daily OHLCV bars for a symbol.
        Returns: [{'date': 'YYYYMMDD', 'open', 'high', 'low', 'close', 'volume'}, ...] sorted asc.
        """
        end_date = datetime.now()
        start_date = end_date - timedelta(days=int(count * 1.8))

        body = self._kis_get(
            path="/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
            tr_id="FHKST03010100",
            params={
                "FID_COND_MRKT_DIV_CODE": "J",
                "FID_INPUT_ISCD": symbol,
                "FID_INPUT_DATE_1": start_date.strftime("%Y%m%d"),
                "FID_INPUT_DATE_2": end_date.strftime("%Y%m%d"),
                "FID_PERIOD_DIV_CODE": "D",
                "FID_ORG_ADJ_PRC": "1",
            },
        )
        if not body:
            return []

        rows = body.get("output2") or []
        parsed: list[dict[str, Any]] = []
        if isinstance(rows, list):
            for row in rows:
                close_val = _parse_float(_pick(row, "stck_clpr", "stck_prpr"))
                date_val = str(_pick(row, "stck_bsop_date", "date", "bsop_date") or "")
                if close_val is None or not date_val:
                    continue
                parsed.append({
                    "date": date_val,
                    "open": _parse_float(_pick(row, "stck_oprc")) or close_val,
                    "high": _parse_float(_pick(row, "stck_hgpr")) or close_val,
                    "low": _parse_float(_pick(row, "stck_lwpr")) or close_val,
                    "close": close_val,
                    "volume": _parse_int(_pick(row, "acml_vol")) or 0,
                })

        parsed.sort(key=lambda x: str(x.get("date") or ""))
        return parsed[-count:]

    # -----------------------------------------------------------------------
    # Public API: Financial Ratio
    # -----------------------------------------------------------------------

    def fetch_financial(self, symbol: str) -> dict[str, Any] | None:
        """
        Fetch financial ratios for a symbol.
        Returns: {'roe': float, 'debt_ratio': float, 'pe_ratio': float, 'pbr': float, ...} or None.
        """
        for div_code in ("1", "0"):
            body = self._kis_get(
                path="/uapi/domestic-stock/v1/finance/financial-ratio",
                tr_id="FHKST66430300",
                params={
                    "fid_input_iscd": symbol,
                    "fid_div_cls_code": div_code,
                    "fid_cond_mrkt_div_code": "J",
                },
            )
            rows = body.get("output") if body else None
            if not isinstance(rows, list) or not rows:
                continue

            # Pick most recent row that has useful data
            rows.sort(key=lambda r: str(r.get("stac_yymm") or ""), reverse=True)
            for row in rows:
                if not isinstance(row, dict):
                    continue
                roe_val = _parse_float(row.get("roe_val"))
                if roe_val is None:
                    continue

                eps = _parse_float(row.get("eps"))
                bps = _parse_float(row.get("bps"))
                return {
                    "roe": roe_val,
                    "debt_ratio": _parse_float(row.get("lblt_rate")),
                    "sales_growth": _parse_float(row.get("grs")),
                    "operating_profit_growth": _parse_float(row.get("bsop_prfi_inrt")),
                    "net_income_growth": _parse_float(row.get("ntin_inrt")),
                    "eps": eps,
                    "bps": bps,
                    "pe_ratio": None,  # computed by caller if needed
                    "pbr": None,       # computed by caller if needed
                    "period": str(row.get("stac_yymm") or ""),
                }

            _throttle()

        return None
