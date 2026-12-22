"""ETF별 보유종목 로더. 모든 로더는 ticker, name, weight(0~1), sector를 반환한다."""

from __future__ import annotations

import io
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from app.cache import DATA_DIR, read_holdings_cache, write_holdings_cache

SEOUL = ZoneInfo("Asia/Seoul")
MANUAL_DIR = DATA_DIR / "holdings"
REQUEST_TIMEOUT = 30
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# 티커를 추가할 때는 이 목록에 한 줄만 넣으면 된다.
ETF_REGISTRY = {
    "XLK": {
        "ticker": "XLK",
        "name": "Technology Select Sector SPDR Fund",
        "loader": "xlk",
        "price_ticker": "XLK",
        "currency": "USD",
        "sector_name": "기술·반도체",
        "sector_query": '"US tech stocks" OR "semiconductor stocks"',
    },
    "QQQM": {
        "ticker": "QQQM",
        "name": "Invesco NASDAQ 100 ETF",
        "loader": "qqqm",
        "price_ticker": "QQQM",
        "currency": "USD",
        "cusip": "46138G649",
        "sector_name": "나스닥 100 기술주",
        "sector_query": 'Nasdaq 100 tech stocks',
    },
    "360750": {
        "ticker": "360750",
        "name": "TIGER 미국S&P500",
        "loader": "tiger",
        "price_ticker": "360750.KS",
        "currency": "KRW",
        "ksd_fund": "KR7360750004",
        # 운용사 파일을 못 받으면 같은 지수(S&P 500)를 따르는 SPY의 비중으로 대신한다.
        "proxy": "SPY",
        "sector_name": "S&P 500·미국 증시",
        "sector_query": 'S&P 500 OR "US stock market"',
    },
}

OTHER_TICKER = "OTHER"
OTHER_NAME = "기타"
EQUITY_TYPES = {
    "Common Stock",
    "American Depository Receipt",
    "American Depository Receipt - NY",
}


class HoldingsError(Exception):
    """보유종목을 불러오지 못했을 때 쓰는 오류."""


def list_etfs() -> list[dict]:
    """화면에 보여 줄 지원 ETF 목록을 반환한다."""
    return [
        {
            "ticker": item["ticker"],
            "name": item["name"],
            "currency": item["currency"],
        }
        for item in ETF_REGISTRY.values()
    ]


def get_etf(ticker: str) -> dict:
    """지원 목록에서 ETF 설정을 찾는다. 없으면 HoldingsError를 낸다."""
    key = ticker.strip().upper()
    if key not in ETF_REGISTRY:
        supported = ", ".join(ETF_REGISTRY)
        raise HoldingsError(f"지원하지 않는 ETF입니다: {ticker}. 지원 목록: {supported}")
    return ETF_REGISTRY[key]


def normalize_ticker(raw: object) -> str | None:
    """보유종목 티커를 yfinance 형식으로 바꾼다. 가격을 못 구하는 항목은 None."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    text = str(raw).strip().upper()
    if not text or text in {"-", "NAN", "NONE", "CASH", "USD"}:
        return None
    text = text.replace(" US EQUITY", "").strip()
    text = text.replace("/", "-").replace(".", "-")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,14}", text):
        return None
    if text.endswith("-") or text.startswith("KR") and len(text) > 6:
        return None
    return text


def _session() -> requests.Session:
    """외부 다운로드에 쓸 HTTP 세션을 만든다."""
    session = requests.Session()
    session.headers.update({"User-Agent": BROWSER_UA, "Accept": "*/*"})
    return session


def _download(url: str, *, user_agent: str | None = None) -> requests.Response:
    """URL을 받아 응답을 반환한다. 실패하면 HoldingsError를 낸다."""
    headers = {"User-Agent": user_agent} if user_agent else None
    try:
        response = _session().get(
            url,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True,
            headers=headers,
        )
    except requests.RequestException as exc:
        raise HoldingsError(f"다운로드에 실패했습니다: {url} ({exc})") from exc
    if response.status_code != 200 or not response.content:
        raise HoldingsError(
            f"다운로드가 거부되었습니다: HTTP {response.status_code} ({url})"
        )
    return response


def _parse_weight(value: object, *, percent: bool = False) -> float | None:
    """비중 값을 0~1 실수로 바꾼다. percent=True이면 입력값을 퍼센트로 본다."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, str):
        text = value.strip().replace("%", "").replace(",", "")
        if not text or text == "-":
            return None
        value = float(text)
    number = float(value)
    if percent or abs(number) > 1.5:
        number = number / 100.0
    return number


def _clean_sector(value: object) -> str | None:
    """섹터 값이 비어 있으면 None을 반환한다."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text == "-":
        return None
    return text


def _is_non_price_name(name: str) -> bool:
    """현금·선물·머니마켓처럼 개별 주가가 없는 항목인지 본다."""
    upper = name.upper()
    markers = (
        "CASH",
        "MONEY MARKET",
        "FUTURE",
        "COLLATERAL",
        "PENDING DIVIDEND",
        "원화현금",
        "예금",
        "설정현금",
    )
    return any(marker in upper for marker in markers)


def finalize_holdings(rows: list[dict]) -> list[dict]:
    """티커를 정규화하고, 가격 없는 항목은 기타로 묶은 뒤 비중 내림차순으로 정렬한다."""
    grouped: dict[str, dict] = {}
    other_weight = 0.0
    for row in rows:
        name = str(row.get("name") or "").strip()
        weight = row.get("weight")
        if weight is None:
            continue
        ticker = normalize_ticker(row.get("ticker"))
        if ticker is None or _is_non_price_name(name):
            other_weight += float(weight)
            continue
        sector = _clean_sector(row.get("sector"))
        if ticker in grouped:
            grouped[ticker]["weight"] += float(weight)
            if not grouped[ticker]["sector"] and sector:
                grouped[ticker]["sector"] = sector
        else:
            grouped[ticker] = {
                "ticker": ticker,
                "name": name or ticker,
                "weight": float(weight),
                "sector": sector,
            }
    holdings = list(grouped.values())
    if abs(other_weight) > 1e-12:
        holdings.append(
            {
                "ticker": OTHER_TICKER,
                "name": OTHER_NAME,
                "weight": other_weight,
                "sector": None,
            }
        )
    holdings.sort(key=lambda item: item["weight"], reverse=True)
    return holdings


def _manual_path(ticker: str) -> Path:
    """수동으로 넣어 둔 보유종목 엑셀 경로를 반환한다."""
    return MANUAL_DIR / f"{ticker}.xlsx"


def load_manual_holdings(ticker: str) -> tuple[list[dict], str | None]:
    """data/holdings/{TICKER}.xlsx를 읽어 보유종목 행과 기준일을 반환한다."""
    path = _manual_path(ticker)
    if not path.exists():
        raise HoldingsError(
            f"{ticker} 자동 다운로드가 막혔고, 수동 파일도 없습니다: {path}"
        )
    try:
        frame = pd.read_excel(path)
    except Exception as exc:
        raise HoldingsError(f"수동 파일을 읽지 못했습니다: {path} ({exc})") from exc
    columns = {str(col).strip().lower(): col for col in frame.columns}
    ticker_col = _pick_column(columns, ("ticker", "티커", "종목코드", "code", "symbol"))
    name_col = _pick_column(columns, ("name", "종목명", "holding", "company"))
    weight_col = _pick_column(columns, ("weight", "weight_pct", "비중", "비중(%)", "% tna"))
    sector_col = _pick_column(columns, ("sector", "섹터"))
    if not ticker_col or not name_col or not weight_col:
        raise HoldingsError(
            f"수동 파일에 ticker, name, weight 열이 필요합니다: {path}"
        )
    as_of = None
    if "as_of" in columns:
        values = frame[columns["as_of"]].dropna()
        if not values.empty:
            as_of = _format_as_of(values.iloc[0])
    raw_numbers = []
    for _, item in frame.iterrows():
        raw_numbers.append(_raw_number(item[weight_col]))
    present = [n for n in raw_numbers if n is not None]
    # 합이 1.5를 넘으면 퍼센트 열로 본다. 0.5% 같은 작은 비중도 이때 함께 나눈다.
    as_percent = bool(present) and sum(present) > 1.5
    rows = []
    for (_, item), number in zip(frame.iterrows(), raw_numbers):
        if number is None:
            continue
        weight = number / 100.0 if as_percent else number
        rows.append(
            {
                "ticker": item[ticker_col],
                "name": item[name_col],
                "weight": weight,
                "sector": item[sector_col] if sector_col else None,
            }
        )
    if not rows:
        raise HoldingsError(f"수동 파일에 보유종목이 없습니다: {path}")
    return rows, as_of


def _format_as_of(value: object) -> str | None:
    """기준일을 YYYY-MM-DD로 맞춘다. 20261221 같은 값도 받는다."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    digits = text.replace("-", "").replace(".", "").replace("/", "")
    if len(digits) >= 8 and digits[:8].isdigit():
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return text[:10] or None


def _raw_number(value: object) -> float | None:
    """비중 칸의 원래 숫자를 반환한다. 퍼센트 기호와 쉼표는 제거한다."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, str):
        text = value.strip().replace("%", "").replace(",", "")
        if not text or text == "-":
            return None
        return float(text)
    return float(value)


def _pick_column(columns: dict[str, object], names: tuple[str, ...]) -> object | None:
    """후보 이름 중 실제 열 이름을 찾는다."""
    for name in names:
        if name in columns:
            return columns[name]
    return None


def _load_with_manual_fallback(ticker: str, loader) -> tuple[list[dict], str | None, str]:
    """자동 로더를 먼저 시도하고, 실패하면 수동 엑셀을 읽는다."""
    auto_error = None
    try:
        rows, as_of = loader()
        return rows, as_of, "issuer"
    except HoldingsError as exc:
        auto_error = str(exc)
    try:
        rows, as_of = load_manual_holdings(ticker)
        return rows, as_of, "manual"
    except HoldingsError as manual_error:
        proxy = ETF_REGISTRY[ticker].get("proxy")
        if not proxy:
            raise HoldingsError(f"{auto_error} / {manual_error}") from manual_error
    try:
        rows, as_of = load_ssga(proxy)
        return rows, as_of, "proxy"
    except HoldingsError as proxy_error:
        raise HoldingsError(f"{auto_error} / {proxy_error}") from proxy_error


def load_xlk() -> tuple[list[dict], str | None]:
    """XLK 보유종목을 받는다."""
    return load_ssga("XLK")


def load_ssga(symbol: str) -> tuple[list[dict], str | None]:
    """State Street ETF의 일일 보유종목 엑셀을 받아 파싱한다."""
    url = (
        "https://www.ssga.com/library-content/products/fund-data/etfs/us/"
        f"holdings-daily-us-en-{symbol.lower()}.xlsx"
    )
    response = _download(url)
    if not response.content.startswith(b"PK"):
        raise HoldingsError(f"{symbol} 보유종목 응답이 엑셀 파일이 아닙니다.")
    raw = pd.read_excel(io.BytesIO(response.content), header=None)
    as_of = None
    header_idx = None
    for idx, row in raw.iterrows():
        first = str(row.iloc[0]) if pd.notna(row.iloc[0]) else ""
        second = str(row.iloc[1]) if len(row) > 1 and pd.notna(row.iloc[1]) else ""
        if first.startswith("Holdings:") and second:
            as_of = _parse_ssga_date(second)
        values = [str(v).strip() if pd.notna(v) else "" for v in row.tolist()]
        if "Name" in values and "Ticker" in values and "Weight" in values:
            header_idx = idx
            break
    if header_idx is None:
        raise HoldingsError(f"{symbol} 엑셀에서 보유종목 헤더를 찾지 못했습니다.")
    frame = pd.read_excel(io.BytesIO(response.content), header=header_idx)
    rows = []
    for _, item in frame.iterrows():
        name = item.get("Name")
        if pd.isna(name):
            break
        name_text = str(name).strip()
        if not name_text or name_text.endswith(":") or "Distributor" in name_text:
            break
        weight = _parse_weight(item.get("Weight"), percent=True)
        if weight is None:
            break
        rows.append(
            {
                "ticker": item.get("Ticker"),
                "name": name_text,
                "weight": weight,
                "sector": item.get("Sector"),
            }
        )
    if len(rows) < 10:
        raise HoldingsError(f"{symbol} 보유종목 행이 너무 적습니다. 파일 형식을 확인하세요.")
    return rows, as_of


def _parse_ssga_date(text: str) -> str | None:
    """'As of 18-Dec-2026' 같은 SSGA 날짜를 YYYY-MM-DD로 바꾼다."""
    cleaned = text.replace("As of", "").strip()
    for fmt in ("%d-%b-%Y", "%d-%b-%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return cleaned or None


def load_qqqm() -> tuple[list[dict], str | None]:
    """Invesco QQQM 일일 보유종목 JSON을 받아 파싱한다."""
    etf = ETF_REGISTRY["QQQM"]
    urls = [
        (
            "https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/"
            f"{etf['ticker']}/holdings/fund?idType=ticker&interval=daily&productType=ETF"
        ),
        (
            "https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/"
            f"{etf['cusip']}/holdings/fund?idType=cusip&interval=daily&productType=ETF"
        ),
    ]
    last_error = "QQQM 보유종목 주소를 호출하지 못했습니다."
    payload = None
    for url in urls:
        try:
            # Invesco는 브라우저 User-Agent에 406을 주는 경우가 있어 짧은 이름을 쓴다.
            response = _download(url, user_agent="etf-lens/1.0")
            payload = response.json()
            break
        except (HoldingsError, ValueError) as exc:
            last_error = str(exc)
    if payload is None:
        raise HoldingsError(last_error)
    holdings = payload.get("holdings")
    if not isinstance(holdings, list) or not holdings:
        raise HoldingsError("QQQM 응답에 holdings 목록이 없습니다.")
    as_of = payload.get("effectiveBusinessDate") or payload.get("effectiveDate")
    rows = []
    for item in holdings:
        weight_pct = item.get("percentageOfTotalNetAssets")
        if weight_pct is None:
            continue
        security_type = str(item.get("securityTypeName") or "")
        ticker = item.get("ticker")
        name = str(item.get("issuerName") or ticker or "")
        if security_type not in EQUITY_TYPES:
            ticker = None
        rows.append(
            {
                "ticker": ticker,
                "name": name,
                "weight": float(weight_pct) / 100.0,
                "sector": None,
            }
        )
    if len(rows) < 10:
        raise HoldingsError("QQQM 보유종목 행이 너무 적습니다.")
    return rows, str(as_of) if as_of else None


def load_tiger() -> tuple[list[dict], str | None]:
    """미래에셋 TIGER 구성종목 목록을 최근 영업일부터 찾아 파싱한다."""
    etf = ETF_REGISTRY["360750"]
    last_error = "TIGER 구성종목을 받지 못했습니다."
    today = datetime.now(SEOUL).date()
    for offset in range(0, 10):
        day = today - timedelta(days=offset)
        fix_date = day.strftime("%Y.%m.%d")
        url = (
            "https://investments.miraeasset.com/tigeretf/ko/product/search/detail/"
            "pdfListAjax.ajax"
            f"?firstIndex=0&fixDate={fix_date}&ksdFund={etf['ksd_fund']}"
            "&listCnt=10000&order=&pageIndex=1&prfPrd=1"
        )
        try:
            response = _download(url)
        except HoldingsError as exc:
            last_error = str(exc)
            # 사이트 자체가 막히면 날짜를 바꿔도 같으므로 바로 중단한다.
            if "HTTP 403" in last_error or "HTTP 401" in last_error:
                break
            continue
        rows = _parse_tiger_payload(response)
        if len(rows) >= 10:
            return rows, day.isoformat()
        last_error = f"TIGER 구성종목이 비어 있습니다 (기준일 {fix_date})."
    raise HoldingsError(last_error)


def _parse_tiger_payload(response: requests.Response) -> list[dict]:
    """TIGER 응답이 엑셀·HTML·텍스트 중 무엇이든 보유종목 행으로 바꾼다."""
    content = response.content
    if content.startswith(b"PK"):
        return _parse_tiger_excel(content)
    text = response.text
    if "<table" in text.lower() or "<tr" in text.lower():
        return _parse_tiger_html(text)
    return _parse_tiger_text(text)


def _parse_tiger_excel(content: bytes) -> list[dict]:
    """TIGER 구성종목 엑셀을 파싱한다."""
    frame = pd.read_excel(io.BytesIO(content))
    columns = {str(col).strip(): col for col in frame.columns}
    code_col = _first_present(columns, ("종목코드", "코드", "ticker", "Ticker"))
    name_col = _first_present(columns, ("종목명", "이름", "name", "Name"))
    weight_col = _first_present(columns, ("비중", "비중(%)", "weight", "Weight"))
    value_col = _first_present(columns, ("평가금액", "금액", "평가금액(원)"))
    if not name_col or (not weight_col and not value_col):
        raise HoldingsError("TIGER 엑셀에서 종목명·비중 열을 찾지 못했습니다.")
    rows = []
    values = []
    for _, item in frame.iterrows():
        name = item.get(name_col)
        if pd.isna(name):
            continue
        weight = _parse_weight(item.get(weight_col), percent=True) if weight_col else None
        value = None
        if value_col and pd.notna(item.get(value_col)):
            value = float(str(item.get(value_col)).replace(",", ""))
        rows.append(
            {
                "ticker": item.get(code_col) if code_col else None,
                "name": str(name).strip(),
                "weight": weight,
                "sector": None,
                "_value": value,
            }
        )
        values.append(value or 0.0)
    return _fill_weights_from_values(rows, values)


def _first_present(columns: dict, names: tuple[str, ...]):
    """엑셀 열 후보 중 처음 있는 이름을 반환한다."""
    lowered = {str(key).strip().lower(): value for key, value in columns.items()}
    for name in names:
        if name in columns:
            return columns[name]
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def _parse_tiger_html(text: str) -> list[dict]:
    """TIGER HTML 표에서 종목코드, 종목명, 비중을 읽는다."""
    try:
        tables = pd.read_html(io.StringIO(text))
    except ValueError:
        return _parse_tiger_text(text)
    for frame in tables:
        parsed = _rows_from_tiger_frame(frame)
        if len(parsed) >= 10:
            return parsed
    return _parse_tiger_text(text)


def _rows_from_tiger_frame(frame: pd.DataFrame) -> list[dict]:
    """표 한 장에서 TIGER 보유종목 행을 뽑는다."""
    if frame.shape[1] < 3:
        return []
    rows = []
    values = []
    for _, item in frame.iterrows():
        cells = [item.iloc[i] for i in range(len(item))]
        code = cells[0]
        name = cells[1] if len(cells) > 1 else None
        weight = None
        value = None
        for cell in cells[2:]:
            number = _parse_weight(cell) if not isinstance(cell, str) or "%" in str(cell) or _looks_number(cell) else None
            raw = str(cell).replace(",", "").strip()
            if _looks_number(raw):
                numeric = float(raw)
                if weight is None and 0 <= numeric <= 100 and "." in raw:
                    weight = numeric / 100.0 if numeric > 1.5 or numeric <= 1 else numeric / 100.0
                elif value is None and numeric >= 100:
                    value = numeric
        if weight is None:
            # 마지막 숫자 칸을 비중으로 본다.
            for cell in reversed(cells):
                raw = str(cell).replace(",", "").replace("%", "").strip()
                if _looks_number(raw):
                    weight = _parse_weight(raw, percent=True)
                    break
        if name is None or (isinstance(name, float) and pd.isna(name)):
            continue
        rows.append(
            {
                "ticker": code,
                "name": str(name).strip(),
                "weight": weight,
                "sector": None,
                "_value": value,
            }
        )
        values.append(value or 0.0)
    rows = [row for row in rows if row["name"] and row["name"] not in {"종목명", "nan"}]
    return _fill_weights_from_values(rows, values)


def _looks_number(value: object) -> bool:
    """쉼표와 퍼센트를 뺀 문자열이 숫자인지 본다."""
    text = str(value).replace(",", "").replace("%", "").strip()
    if not text or text == "-":
        return False
    try:
        float(text)
    except ValueError:
        return False
    return True


def _parse_tiger_text(text: str) -> list[dict]:
    """'AAPL US EQUITY Apple Inc 209.1 91,977,572 7.70' 형태의 줄을 파싱한다."""
    rows = []
    values = []
    pattern = re.compile(
        r"^\s*(\S+(?:\s+US EQUITY)?)\s+(.+?)\s+([0-9,.]+)\s+(-?[0-9,]+)\s+(-?[0-9.]+)\s*$"
    )
    for line in text.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        code, name, _qty, value, weight = match.groups()
        rows.append(
            {
                "ticker": code,
                "name": name.strip(),
                "weight": _parse_weight(weight, percent=True),
                "sector": None,
                "_value": float(value.replace(",", "")),
            }
        )
        values.append(float(value.replace(",", "")))
    return _fill_weights_from_values(rows, values)


def _fill_weights_from_values(rows: list[dict], values: list[float]) -> list[dict]:
    """비중 열이 없으면 평가금액 합계로 비중을 계산한다."""
    if rows and all(row.get("weight") is None for row in rows):
        total = sum(values)
        if total <= 0:
            raise HoldingsError("TIGER 구성종목의 평가금액 합계가 0입니다.")
        for row, value in zip(rows, values):
            row["weight"] = value / total
    cleaned = []
    for row in rows:
        if row.get("weight") is None:
            continue
        cleaned.append(
            {
                "ticker": row.get("ticker"),
                "name": row.get("name"),
                "weight": row.get("weight"),
                "sector": row.get("sector"),
            }
        )
    return cleaned


LOADERS = {
    "xlk": load_xlk,
    "qqqm": load_qqqm,
    "tiger": load_tiger,
}


def get_holdings(ticker: str) -> dict:
    """ETF 보유종목을 캐시 또는 로더에서 읽어 API 응답 형태로 반환한다."""
    etf = get_etf(ticker)
    cached = read_holdings_cache(etf["ticker"])
    if cached:
        cached["from_cache"] = True
        return cached
    loader = LOADERS[etf["loader"]]
    rows, as_of, source = _load_with_manual_fallback(etf["ticker"], loader)
    holdings = finalize_holdings(rows)
    if not holdings:
        raise HoldingsError(f"{etf['ticker']} 보유종목을 해석하지 못했습니다.")
    weight_sum = sum(item["weight"] for item in holdings)
    payload = {
        "ticker": etf["ticker"],
        "name": etf["name"],
        "as_of": as_of,
        "source": source,
        "proxy_ticker": etf.get("proxy") if source == "proxy" else None,
        "from_cache": False,
        "count": len(holdings),
        "weight_sum": weight_sum,
        "weight_sum_pct": round(weight_sum * 100, 2),
        "holdings": holdings,
    }
    write_holdings_cache(etf["ticker"], payload)
    payload["from_cache"] = False
    return payload
