"""FastAPI 앱. 보유종목 API와 정적 화면을 제공한다."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.holdings import HoldingsError, get_holdings, list_etfs
from app.prices import PriceError, latest_price_date, load_prices, normalize_period, returns_for_period

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"

app = FastAPI(title="ETF Lens", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(HoldingsError)
async def holdings_error_handler(_request, exc: HoldingsError):
    """보유종목 오류를 JSON 메시지와 함께 반환한다."""
    status = 404 if "지원하지 않는" in str(exc) else 502
    return JSONResponse(status_code=status, content={"error": str(exc)})


@app.exception_handler(PriceError)
async def price_error_handler(_request, exc: PriceError):
    """가격·기간 오류를 JSON 메시지와 함께 반환한다."""
    status = 400 if "지원하지 않는 기간" in str(exc) else 502
    return JSONResponse(status_code=status, content={"error": str(exc)})


@app.get("/")
def index():
    """보유종목 화면을 반환한다."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/etfs")
def api_etfs():
    """지원 ETF 목록을 반환한다."""
    return {"etfs": list_etfs()}


@app.get("/api/holdings/{ticker}")
def api_holdings(ticker: str):
    """선택한 ETF의 보유종목과 비중을 반환한다."""
    return get_holdings(ticker)


@app.get("/api/performance/{ticker}")
def api_performance(ticker: str, period: str = "1M"):
    """보유종목에 선택 기간의 수익률을 붙여 반환한다. 가격이 없으면 수익률은 null이다."""
    period_key = normalize_period(period)
    holdings_payload = get_holdings(ticker)
    tickers = [row["ticker"] for row in holdings_payload["holdings"]]
    price_error = None
    returns: dict = {}
    price_as_of = None
    from_price_cache = False
    try:
        prices, from_price_cache = load_prices(holdings_payload["ticker"], tickers)
        returns = returns_for_period(prices, period_key)
        price_as_of = latest_price_date(prices)
    except PriceError as exc:
        price_error = str(exc)

    rows = []
    missing = []
    for row in holdings_payload["holdings"]:
        item = dict(row)
        value = returns.get(row["ticker"])
        item["return"] = value
        item["return_pct"] = None if value is None else round(value * 100, 2)
        if row["ticker"] != "OTHER" and value is None:
            missing.append(row["ticker"])
        rows.append(item)

    return {
        "ticker": holdings_payload["ticker"],
        "name": holdings_payload["name"],
        "period": period_key,
        "as_of": holdings_payload.get("as_of"),
        "price_as_of": price_as_of,
        "source": holdings_payload.get("source"),
        "from_cache": holdings_payload.get("from_cache"),
        "from_price_cache": from_price_cache,
        "count": len(rows),
        "weight_sum": holdings_payload.get("weight_sum"),
        "weight_sum_pct": holdings_payload.get("weight_sum_pct"),
        "missing_prices": missing,
        "price_error": price_error,
        "holdings": rows,
    }
