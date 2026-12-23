"""적립 계산기에서 쓰는 종목별 GICS 섹터, ETF 최근 종가, 원/달러 환율."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from app.cache import DATA_DIR, today_seoul
from app.holdings import ETF_REGISTRY, OTHER_TICKER, get_holdings, load_ssga, normalize_ticker
from app.prices import download_adj_close

SECTOR_CACHE = DATA_DIR / "cache" / "sectors.json"
FX_CACHE = DATA_DIR / "cache" / "fx.json"
SECTOR_CACHE_DAYS = 7
UNKNOWN = "미분류"
PRICE_CACHE = DATA_DIR / "cache" / "etf_prices.json"
PRICE_CACHE_SECONDS = 3600
# 통화별로 그날 종가가 확정됐다고 보는 현지 시각.
CLOSE_TIMES = {"KRW": time(16, 0), "USD": time(16, 30)}
MARKET_ZONES = {"KRW": ZoneInfo("Asia/Seoul"), "USD": ZoneInfo("America/New_York")}

# State Street의 업종별 ETF는 S&P 500을 GICS 섹터대로 나눈 것이다.
SECTOR_ETFS = {
    "XLK": "정보기술",
    "XLF": "금융",
    "XLV": "헬스케어",
    "XLY": "경기소비재",
    "XLP": "필수소비재",
    "XLE": "에너지",
    "XLI": "산업재",
    "XLB": "소재",
    "XLRE": "부동산",
    "XLU": "유틸리티",
    "XLC": "커뮤니케이션",
}
# S&P 500 밖의 종목은 Yahoo Finance 분류를 가까운 GICS 이름으로 바꾼다.
YAHOO_SECTORS = {
    "Technology": "정보기술",
    "Financial Services": "금융",
    "Healthcare": "헬스케어",
    "Consumer Cyclical": "경기소비재",
    "Consumer Defensive": "필수소비재",
    "Energy": "에너지",
    "Industrials": "산업재",
    "Basic Materials": "소재",
    "Real Estate": "부동산",
    "Utilities": "유틸리티",
    "Communication Services": "커뮤니케이션",
}


class FxError(Exception):
    """환율을 받지 못했을 때 쓰는 오류."""


def _read_cache(path) -> dict:
    """JSON 캐시를 읽는다. 없거나 깨졌으면 빈 값."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_cache(path, payload: dict) -> None:
    """JSON 캐시를 저장한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def sector_map(tickers: list[str]) -> dict[str, str]:
    """티커별 섹터를 반환한다. 받지 못한 종목은 결과에 넣지 않는다."""
    cache = _read_cache(SECTOR_CACHE)
    cutoff = (date.fromisoformat(today_seoul()) - timedelta(days=SECTOR_CACHE_DAYS)).isoformat()
    if cache.get("cached_on", "") <= cutoff:
        cache = {"cached_on": today_seoul(), "sectors": {}, "complete": []}
    sectors, complete = cache["sectors"], set(cache.get("complete", []))

    for symbol, label in SECTOR_ETFS.items():
        if symbol in complete:
            continue
        try:
            rows, _ = load_ssga(symbol)
        except Exception:
            continue
        for row in rows:
            sectors[normalize_ticker(str(row["ticker"]))] = label
        complete.add(symbol)

    for ticker in tickers:
        if ticker == OTHER_TICKER or ticker in sectors:
            continue
        try:
            label = YAHOO_SECTORS.get(yf.Ticker(ticker).info.get("sector"))
        except Exception:
            continue
        if label:
            sectors[ticker] = label

    cache["complete"] = sorted(complete)
    _write_cache(SECTOR_CACHE, cache)
    return sectors


def holdings_with_sectors(ticker: str) -> dict:
    """보유종목에 섹터를 채워 반환한다."""
    payload = get_holdings(ticker)
    sectors = sector_map([row["ticker"] for row in payload["holdings"]])
    payload["holdings"] = [
        {**row, "sector": None if row["ticker"] == OTHER_TICKER else sectors.get(row["ticker"], UNKNOWN)}
        for row in payload["holdings"]
    ]
    return payload


def usd_krw() -> dict:
    """원/달러 최근 종가를 하루 한 번 받는다."""
    cache = _read_cache(FX_CACHE)
    if cache.get("cached_on") == today_seoul():
        return cache["fx"]
    try:
        closes = yf.Ticker("KRW=X").history(period="10d")["Close"].dropna()
        # 오늘 값은 아직 장중이므로 마감된 마지막 날의 종가를 쓴다.
        closes = closes[closes.index.strftime("%Y-%m-%d") < today_seoul()]
        fx = {"usd_krw": round(float(closes.iloc[-1]), 2), "date": closes.index[-1].date().isoformat()}
    except Exception as exc:
        raise FxError("환율을 불러오지 못했습니다. 환율을 직접 입력해 주세요.") from exc
    _write_cache(FX_CACHE, {"cached_on": today_seoul(), "fx": fx})
    return fx


def _last_close(closes: pd.Series, currency: str) -> pd.Series:
    """장중이라 아직 확정되지 않은 오늘 값을 뺀다."""
    now = datetime.now(MARKET_ZONES[currency])
    if closes.index[-1].date() == now.date() and now.time() < CLOSE_TIMES[currency]:
        closes = closes.iloc[:-1]
    return closes


def etf_prices() -> dict:
    """등록된 ETF의 최근 종가를 반환한다. 받지 못한 ETF는 넣지 않는다."""
    cache = _read_cache(PRICE_CACHE)
    now = datetime.now().timestamp()
    if now - cache.get("fetched_at", 0) < PRICE_CACHE_SECONDS:
        return cache["prices"]
    prices = {}
    try:
        frame = download_adj_close([etf["price_ticker"] for etf in ETF_REGISTRY.values()])
    except Exception:
        return prices
    for key, etf in ETF_REGISTRY.items():
        try:
            closes = _last_close(frame[etf["price_ticker"]].dropna(), etf["currency"])
            prices[key] = {
                "price": round(float(closes.iloc[-1]), 2),
                "currency": etf["currency"],
                "date": closes.index[-1].date().isoformat(),
            }
        except Exception:
            continue
    if len(prices) == len(ETF_REGISTRY):
        _write_cache(PRICE_CACHE, {"fetched_at": now, "prices": prices})
    return prices
