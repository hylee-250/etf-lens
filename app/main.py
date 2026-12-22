"""FastAPI 앱. 보유종목 API와 정적 화면을 제공한다."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.calc_data import FxError, etf_prices, holdings_with_sectors, usd_krw
from app.attribution import build_comparison, build_performance
from app.holdings import HoldingsError, list_etfs
from app.prices import PriceError
from app.summarize import SummaryError, summarize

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


@app.exception_handler(SummaryError)
def summary_error_handler(_request: Request, exc: SummaryError):
    """뉴스 정리 오류를 JSON으로 반환한다."""
    return JSONResponse({"error": str(exc)}, status_code=exc.status)


@app.get("/")
def index():
    """보유종목 화면을 반환한다."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/heatmap.js")
def heatmap_script():
    """휴대폰 화면과 함께 쓰는 히트맵 스크립트를 반환한다."""
    return FileResponse(ROOT / "site" / "heatmap.js")


@app.get("/heatmap.css")
def heatmap_style():
    """휴대폰 화면과 함께 쓰는 히트맵 스타일을 반환한다."""
    return FileResponse(ROOT / "site" / "heatmap.css")


@app.get("/api/etfs")
def api_etfs():
    """지원 ETF 목록을 반환한다."""
    return {"etfs": list_etfs()}


@app.get("/api/holdings/{ticker}")
def api_holdings(ticker: str):
    """선택한 ETF의 보유종목, 비중, 섹터를 반환한다."""
    return holdings_with_sectors(ticker)


# 적립 계산기는 휴대폰용 정적 파일을 그대로 쓰므로 같은 상대 경로를 제공한다.
CALC_FILES = ("calc.html", "calc.js", "calc.css", "style.css", "index.html")


@app.get("/{name}")
def calculator_file(name: str):
    """계산기 화면 파일을 반환한다."""
    if name not in CALC_FILES:
        return JSONResponse({"error": "없는 주소입니다."}, status_code=404)
    if name == "index.html":
        return FileResponse(STATIC_DIR / "index.html")
    return FileResponse(ROOT / "site" / name)


@app.get("/data/holdings_{ticker}.json")
def calculator_holdings(ticker: str):
    """계산기가 읽는 보유종목 파일과 같은 내용을 반환한다."""
    return holdings_with_sectors(ticker)


@app.get("/data/prices.json")
def calculator_prices():
    """ETF 최근 종가를 반환한다."""
    return etf_prices()


@app.get("/data/fx.json")
def calculator_fx():
    """원/달러 최근 종가를 반환한다."""
    try:
        return usd_krw()
    except FxError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)


@app.get("/api/performance/{ticker}")
def api_performance(ticker: str, period: str = "1M"):
    """종목별 수익률·기여도와 요약 카드 값을 반환한다."""
    return build_performance(ticker, period)


@app.get("/api/compare")
def api_compare(a: str, b: str, period: str = "1M"):
    """두 ETF의 같은 기간 기여도를 비교한다."""
    return build_comparison(a, b, period)


class SummaryRequest(BaseModel):
    """원인 요약 요청 본문."""

    ticker: str
    period: str = "1M"


@app.post("/api/summary")
def api_summary(body: SummaryRequest, request: Request):
    """기여도 상위·하위 종목과 ETF 분야의 최근 호재·악재를 반환한다."""
    # 다른 사이트가 사용자의 브라우저로 유료 API를 호출하지 못하게 막는다.
    if request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
        return JSONResponse({"error": "허용되지 않는 요청입니다."}, status_code=403)
    return summarize(body.ticker, body.period)
