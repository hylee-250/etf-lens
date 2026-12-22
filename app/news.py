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
    first_word = short_name(name).split()[0]
    return bool(
        re.search(rf"\b{re.escape(ticker)}\b", title)
        or re.search(rf"\b{re.escape(first_word)}\b", title, re.IGNORECASE)
    )


def yahoo_headlines(ticker: str, since: date, until: date) -> list[dict]:
    """Yahoo Finance의 최근 뉴스 중 기간 안의 것을 반환한다."""
    found = []
    for entry in yf.Ticker(ticker).news or []:
        content = entry.get("content") or {}
        title = (content.get("title") or "").strip()
        published = (content.get("pubDate") or "")[:10]
        if title and since.isoformat() <= published <= until.isoformat():
            found.append({"title": title, "date": published, "source": "Yahoo Finance"})
    return found[:PER_SOURCE]


def split_period(since: date, until: date) -> list[tuple[date, date]]:
    """긴 기간은 구간을 나눈다. 한 번에 검색하면 결과가 최근 기사에 몰린다."""
    days = (until - since).days + 1
    count = 1 if days <= 45 else 3 if days <= 120 else 4
    edges = [since + timedelta(days=days * i // count) for i in range(count + 1)]
    return [(edges[i], edges[i + 1] - timedelta(days=1)) for i in range(count)]


def google_headlines(ticker: str, name: str, since: date, until: date, limit: int) -> list[dict]:
    """Google 뉴스 RSS를 기간을 지정해 검색한다."""
    # after:/before:는 경계일을 빼는 경우가 있어 하루씩 넓히고 아래에서 다시 거른다.
    query = (
        f'"{short_name(name)}" OR {ticker} stock '
        f"after:{since - timedelta(days=1)} before:{until + timedelta(days=1)}"
    )
    response = requests.get(
        GOOGLE_URL, params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}, timeout=5
    )
    response.raise_for_status()
    found = []
    for item in ET.fromstring(response.content).iter("item"):
        title = (item.findtext("title") or "").strip()
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "").date()
        except (TypeError, ValueError):
            continue
        if since <= published <= until and mentions(title, ticker, name):
            found.append({"title": title, "date": published.isoformat(), "source": "Google 뉴스"})
        if len(found) == limit:
            break
    return found


def fetch_headlines(ticker: str, name: str, since: date, until: date) -> tuple[list[dict], bool]:
    """두 출처의 헤드라인을 합친다. 두 번째 값은 한 곳이라도 조회에 실패했는지다."""
    found: dict[str, dict] = {}
    failed = False
    windows = split_period(since, until)
    limit = PER_SOURCE // len(windows)
    fetchers = [lambda: yahoo_headlines(ticker, since, until)]
    fetchers += [
        lambda start=start, end=end: google_headlines(ticker, name, start, end, limit)
        for start, end in windows
    ]
    for fetch in fetchers:
        try:
            for headline in fetch():
                found.setdefault(headline["title"], headline)
        except Exception:
            failed = True
    return list(found.values()), failed
