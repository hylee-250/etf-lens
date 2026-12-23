"""종목별 수정종가를 묶어서 받고, 기간 수익률을 계산한다."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from yfinance.data import YfData

from app.cache import DATA_DIR, today_seoul

PRICE_CACHE_DIR = DATA_DIR / "cache" / "prices"
PERIODS = ("1D", "1W", "1M", "3M", "YTD", "1Y")
OTHER_TICKER = "OTHER"
QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote"
QUOTE_BATCH = 200


class PriceError(Exception):
    """가격을 받지 못했을 때 쓰는 오류."""


def normalize_period(period: str) -> str:
    """기간 코드를 대문자로 맞추고, 지원하지 않으면 PriceError를 낸다."""
    key = (period or "").strip().upper()
    if key not in PERIODS:
        supported = ", ".join(PERIODS)
        raise PriceError(f"지원하지 않는 기간입니다: {period}. 지원 기간: {supported}")
    return key


def price_cache_paths(etf_ticker: str) -> tuple:
    """ETF별 가격 캐시 파일 경로를 반환한다."""
    folder = PRICE_CACHE_DIR
    return folder / f"{etf_ticker}.csv", folder / f"{etf_ticker}.json"


def read_price_cache(etf_ticker: str, tickers: list[str]) -> pd.DataFrame | None:
    """오늘 받아 둔 가격이 요청 종목을 모두 포함하면 반환한다."""
    csv_path, meta_path = price_cache_paths(etf_ticker)
    if not csv_path.exists() or not meta_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        frame = pd.read_csv(csv_path, index_col=0, parse_dates=True)
    except (OSError, json.JSONDecodeError, ValueError):
        return None
    if meta.get("cached_on") != today_seoul():
        return None
    cached = set(meta.get("tickers") or [])
    if not set(tickers).issubset(cached):
        return None
    frame.index = _naive_dates(frame.index)
    return frame


def write_price_cache(etf_ticker: str, tickers: list[str], frame: pd.DataFrame) -> None:
    """수정종가 표와 종목 목록을 오늘 날짜로 저장한다."""
    PRICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    csv_path, meta_path = price_cache_paths(etf_ticker)
    frame.to_csv(csv_path)
    meta_path.write_text(
        json.dumps({"cached_on": today_seoul(), "tickers": tickers}, ensure_ascii=False),
        encoding="utf-8",
    )


def _naive_dates(index) -> pd.DatetimeIndex:
    """가격 인덱스를 시간대 없는 날짜로 맞춘다."""
    parsed = pd.to_datetime(index)
    if getattr(parsed, "tz", None) is not None:
        parsed = parsed.tz_localize(None)
    return pd.DatetimeIndex(parsed).normalize()


def download_adj_close(tickers: list[str]) -> pd.DataFrame:
    """여러 티커의 수정종가를 한 번에 받는다. 실패한 종목 열은 비워 둔다."""
    if not tickers:
        return pd.DataFrame()
    try:
        raw = yf.download(
            tickers=tickers,
            period="2y",
            auto_adjust=True,
            group_by="column",
            threads=True,
            progress=False,
        )
    except Exception as exc:
        raise PriceError(f"가격 요청에 실패했습니다: {exc}") from exc
    if raw is None or raw.empty:
        raise PriceError("가격 응답이 비어 있습니다.")
    closes = _extract_close(raw, tickers)
    closes.index = _naive_dates(closes.index)
    closes = closes.sort_index()
    return fill_closing_quotes(closes)


def fetch_quotes(tickers: list[str]) -> list[dict]:
    """여러 종목의 현재 시세를 묶어서 받는다."""
    quotes = []
    for start in range(0, len(tickers), QUOTE_BATCH):
        symbols = ",".join(tickers[start : start + QUOTE_BATCH])
        payload = YfData().get_raw_json(QUOTE_URL, params={"symbols": symbols})
        quotes += payload["quoteResponse"]["result"]
    return quotes


def fill_closing_quotes(closes: pd.DataFrame) -> pd.DataFrame:
    """일별 종가가 아직 비어 있는 마지막 거래일은 장 마감 시세로 채운다."""
    # Yahoo는 장이 끝난 뒤에도 몇 시간 동안 일별 종가를 비워 둘 때가 있다.
    recent = closes.tail(2)
    waiting = [ticker for ticker in closes.columns if recent[ticker].isna().any()]
    if not waiting:
        return closes
    try:
        quotes = fetch_quotes(waiting)
    except Exception as exc:
        logging.warning("마감 시세 요청 실패: %s", exc)
        return closes
    for quote in quotes:
        ticker, price = quote.get("symbol"), quote.get("regularMarketPrice")
        traded_at, zone = quote.get("regularMarketTime"), quote.get("exchangeTimezoneName")
        if ticker not in closes.columns or not (price and traded_at and zone):
            continue
        if quote.get("marketState") == "REGULAR":
            continue
        day = pd.Timestamp(datetime.fromtimestamp(traded_at, ZoneInfo(zone)).date())
        last = closes[ticker].last_valid_index()
        if last is None or day > last:
            closes.loc[day, ticker] = price
    return closes.sort_index()


def _extract_close(raw: pd.DataFrame, tickers: list[str]) -> pd.DataFrame:
    """yfinance 결과에서 종목별 종가 열만 꺼낸다."""
    if isinstance(raw.columns, pd.MultiIndex):
        level0 = raw.columns.get_level_values(0)
        if "Close" in level0:
            closes = raw["Close"].copy()
        elif "Adj Close" in level0:
            closes = raw["Adj Close"].copy()
        else:
            raise PriceError("가격 응답에 종가 열이 없습니다.")
        if isinstance(closes, pd.Series):
            closes = closes.to_frame(name=tickers[0])
    else:
        column = "Close" if "Close" in raw.columns else "Adj Close"
        if column not in raw.columns:
            raise PriceError("가격 응답에 종가 열이 없습니다.")
        closes = raw[[column]].copy()
        closes.columns = [tickers[0]]
    closes.columns = [str(col) for col in closes.columns]
    for ticker in tickers:
        if ticker not in closes.columns:
            closes[ticker] = pd.NA
    return closes[tickers]


def load_prices(etf_ticker: str, tickers: list[str]) -> tuple[pd.DataFrame, bool]:
    """캐시가 있으면 읽고, 없으면 묶음으로 받아 저장한다."""
    unique = []
    for ticker in tickers:
        if ticker and ticker != OTHER_TICKER and ticker not in unique:
            unique.append(ticker)
    cached = read_price_cache(etf_ticker, unique)
    if cached is not None:
        return cached, True
    frame = download_adj_close(unique)
    write_price_cache(etf_ticker, unique, frame)
    return frame, False


def period_start_date(period: str, end: date) -> date:
    """기간의 시작 기준일을 반환한다. 1D는 직전 거래일을 쓰므로 여기서 다루지 않는다."""
    if period == "1W":
        return end - timedelta(days=7)
    if period == "1M":
        return (pd.Timestamp(end) - pd.DateOffset(months=1)).date()
    if period == "3M":
        return (pd.Timestamp(end) - pd.DateOffset(months=3)).date()
    if period == "YTD":
        return date(end.year - 1, 12, 31)
    if period == "1Y":
        return (pd.Timestamp(end) - pd.DateOffset(years=1)).date()
    raise PriceError(f"시작일을 계산할 수 없는 기간입니다: {period}")


def series_return(series: pd.Series, period: str) -> float | None:
    """한 종목의 기간 수익률을 계산한다. 가격이 부족하면 None."""
    clean = pd.to_numeric(series, errors="coerce").dropna()
    if clean.empty:
        return None
    end_price = float(clean.iloc[-1])
    if period == "1D":
        if len(clean) < 2:
            return None
        start_price = float(clean.iloc[-2])
    else:
        end_day = pd.Timestamp(clean.index[-1]).date()
        start_day = period_start_date(period, end_day)
        prior = clean[clean.index <= pd.Timestamp(start_day)]
        if prior.empty:
            return None
        start_price = float(prior.iloc[-1])
    if start_price == 0:
        return None
    return end_price / start_price - 1.0


def latest_price_date(prices: pd.DataFrame) -> str | None:
    """가격 표에서 가장 최근 날짜를 YYYY-MM-DD로 반환한다."""
    if prices.empty:
        return None
    stamp = pd.Timestamp(prices.index.max())
    if pd.isna(stamp):
        return None
    return stamp.date().isoformat()
