"""로컬 파일 캐시. 보유종목은 날짜가 같으면 다시 받지 않는다."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache" / "holdings"
SEOUL = ZoneInfo("Asia/Seoul")


def today_seoul() -> str:
    """서울 기준 오늘 날짜(YYYY-MM-DD)를 반환한다."""
    return datetime.now(SEOUL).date().isoformat()


def holdings_cache_path(ticker: str) -> Path:
    """ETF 티커의 보유종목 캐시 파일 경로를 반환한다."""
    return CACHE_DIR / f"{ticker}.json"


def read_holdings_cache(ticker: str) -> dict | None:
    """오늘 받아 둔 보유종목 캐시가 있으면 반환하고, 없으면 None을 반환한다."""
    path = holdings_cache_path(ticker)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if payload.get("cached_on") != today_seoul():
        return None
    return payload


def write_holdings_cache(ticker: str, payload: dict) -> None:
    """보유종목 응답을 오늘 날짜와 함께 캐시 파일에 저장한다."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    to_store = dict(payload)
    to_store["cached_on"] = today_seoul()
    holdings_cache_path(ticker).write_text(
        json.dumps(to_store, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
