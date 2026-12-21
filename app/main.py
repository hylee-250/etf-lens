"""FastAPI 앱. 보유종목 API와 정적 화면을 제공한다."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.holdings import HoldingsError, get_holdings, list_etfs

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"

app = FastAPI(title="ETF Lens", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(HoldingsError)
async def holdings_error_handler(_request, exc: HoldingsError):
    """보유종목 오류를 JSON 메시지와 함께 반환한다."""
    status = 404 if "지원하지 않는" in str(exc) else 502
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
