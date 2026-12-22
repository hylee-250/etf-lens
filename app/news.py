"""Yahoo Finance와 Google 뉴스 RSS에서 종목 헤드라인을 모은다."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

import requests
import yfinance as yf

PER_SOURCE = 8
GOOGLE_URL = "https://news.google.com/rss/search"
# 예측, 추천 의견, 실적 전 예상 기사는 호재·악재로 쓰지 않는다.
SPECULATIVE = re.compile(
    r"^(prediction|opinion)\b"
    r"|\b(predicts?|prediction|price forecast|preview|what to watch|ahead of earnings|could)\b"
    r"|\b(should you|is it (too late|time)|reason to buy|stock a buy|a better buy|a buy, a sell)\b"
    r"|\bis\b.+\ba buy\b"
    r"|\b(forecast|upside|fair value|(under|over)?valued|price target|buy the dip|room to run)\b"
    r"|\b(top\b.{0,20}\bpick|stock picks?)\b"
    # 소비자 합의금 청구 안내는 회사의 호재가 아닌데 호재로 분류되곤 한다.
    r"|\b(last chance|claim (your )?(cash|money|payment))\b",
    re.IGNORECASE,
)
# "TSX-V:NOW"처럼 다른 거래소 표기가 붙은 티커는 다른 회사다.
FOREIGN_LISTING = re.compile(r"\b(TSX-?V?|CVE|ASX|LSE|CSE)\s*:\s*[A-Z.]+")
FUTURE_YEAR = re.compile(r"\b(?:in|for|into|by) (20\d\d)\b", re.IGNORECASE)
LEGAL_SUFFIX = re.compile(
    r"[\s,]+(inc|corp|corporation|co|company|ltd|plc|holdings?|group|n\.?v|s\.?a|cl(ass)? ?[abc]|[abc])\.?$",
    re.IGNORECASE,
)


def short_name(name: str) -> str:
    """'BROADCOM INC' 같은 공시 종목명에서 법인 형태 표기를 뗀다."""
    name = name.strip()
    while True:
        trimmed = LEGAL_SUFFIX.sub("", name).strip(" ,.")
        if trimmed == name or not trimmed:
            return name
        name = trimmed


def mentions(title: str, ticker: str, name: str) -> bool:
    """제목에 티커나 회사 이름의 첫 단어가 단어 단위로 있는지 확인한다."""
    title = FOREIGN_LISTING.sub("", title)
    first_word = short_name(name).split()[0]
    return bool(
        re.search(rf"\b{re.escape(ticker)}\b", title)
        or re.search(rf"\b{re.escape(first_word)}\b", title, re.IGNORECASE)
    )


def is_factual(title: str, year: int) -> bool:
    """예측이나 매수 의견이 아닌 제목인지 확인한다."""
    if SPECULATIVE.search(title):
        return False
    return all(int(found) <= year for found in FUTURE_YEAR.findall(title))


def web_url(value: str | None) -> str:
    """화면에서 링크로 열어도 되는 http(s) 주소만 남긴다."""
    text = (value or "").strip()
    return text if text.startswith(("https://", "http://")) else ""


def yahoo_headlines(ticker: str, since: date, until: date, keep) -> list[dict]:
    """Yahoo Finance의 최근 뉴스 중 기간 안의 것을 반환한다."""
    found = []
    for entry in yf.Ticker(ticker).news or []:
        content = entry.get("content") or {}
        title = (content.get("title") or "").strip()
        published = (content.get("pubDate") or "")[:10]
        if title and since.isoformat() <= published <= until.isoformat() and keep(title):
            link = content.get("canonicalUrl") or content.get("clickThroughUrl") or {}
            found.append(
                {"title": title, "date": published, "source": "Yahoo Finance", "url": web_url(link.get("url"))}
            )
    return found[:PER_SOURCE]


def google_headlines(query: str, since: date, until: date, keep) -> list[dict]:
    """Google 뉴스 RSS를 기간을 지정해 검색한다."""
    # after:/before:는 경계일을 빼는 경우가 있어 하루씩 넓히고 아래에서 다시 거른다.
    dated = f"{query} after:{since - timedelta(days=1)} before:{until + timedelta(days=1)}"
    response = requests.get(
        GOOGLE_URL, params={"q": dated, "hl": "en-US", "gl": "US", "ceid": "US:en"}, timeout=5
    )
    response.raise_for_status()
    found = []
    for item in ET.fromstring(response.content).iter("item"):
        title = (item.findtext("title") or "").strip()
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "").date()
        except (TypeError, ValueError):
            continue
        if since <= published <= until and keep(title):
            found.append(
                {
                    "title": title,
                    "date": published.isoformat(),
                    "source": "Google 뉴스",
                    "url": web_url(item.findtext("link")),
                }
            )
        if len(found) == PER_SOURCE:
            break
    return found


def _collect(fetchers: list) -> tuple[list[dict], bool]:
    """여러 출처의 헤드라인을 합친다. 두 번째 값은 한 곳이라도 조회에 실패했는지다."""
    found: dict[str, dict] = {}
    failed = False
    for fetch in fetchers:
        try:
            for headline in fetch():
                found.setdefault(headline["title"], headline)
        except Exception:
            failed = True
    return list(found.values()), failed


def fetch_headlines(ticker: str, name: str, since: date, until: date) -> tuple[list[dict], bool]:
    """제목에 해당 종목이 나오는 헤드라인을 Yahoo Finance와 Google 뉴스에서 모은다."""

    def keep(title: str) -> bool:
        return mentions(title, ticker, name) and is_factual(title, until.year)

    query = f'"{short_name(name)}" OR {ticker} stock'
    return _collect(
        [
            lambda: yahoo_headlines(ticker, since, until, keep),
            lambda: google_headlines(query, since, until, keep),
        ]
    )


def fetch_field_headlines(query: str, since: date, until: date) -> tuple[list[dict], bool]:
    """ETF 분야의 헤드라인을 Google 뉴스에서 모은다."""

    def keep(title: str) -> bool:
        return is_factual(title, until.year)

    return _collect([lambda: google_headlines(query, since, until, keep)])
