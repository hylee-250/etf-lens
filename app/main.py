"""FastAPI 앱. 보유종목 API와 정적 화면을 제공한다."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.attribution import build_comparison, build_performance
from app.holdings import HoldingsError, get_holdings, list_etfs
from app.prices import PriceError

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
    """종목별 수익률·기여도와 요약 카드 값을 반환한다."""
    return build_performance(ticker, period)


@app.get("/api/compare")
def api_compare(a: str, b: str, period: str = "1M"):
    """두 ETF의 같은 기간 기여도를 비교한다."""
    return build_comparison(a, b, period)
