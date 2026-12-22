"""모든 ETF·기간의 계산 결과를 site/data/에 JSON으로 만든다.

FastAPI 라우트와 같은 함수를 호출하므로 숫자가 로컬 API와 같다.
가격을 한 ETF도 받지 못하면 기존 파일을 그대로 두고 종료 코드 1로 끝난다.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.summarize  # noqa: E402
from app.attribution import build_comparison, build_performance  # noqa: E402
from app.holdings import get_holdings, list_etfs  # noqa: E402
from app.calc_data import etf_prices, holdings_with_sectors, usd_krw  # noqa: E402
from app.prices import PERIODS, price_cache_paths  # noqa: E402

OUTPUT_DIR = ROOT / "site" / "data"
CONFIG_PATH = ROOT / "build_config.json"
COMPARE_PAIRS = [("XLK", "QQQM")]
ATTEMPTS = 3
RETRY_WAIT_SECONDS = 20
NEWS_RETRY_WAIT_SECONDS = 5
# 가격이 없는 종목의 비중이 이보다 크면 요청이 일부 막힌 것으로 보고 다시 받는다.
MAX_MISSING_WEIGHT_PCT = 5.0


def log(message: str) -> None:
    """진행 상황과 오류 원인을 표준 오류로 남긴다. 결과 JSON에는 넣지 않는다."""
    print(message, file=sys.stderr, flush=True)


def write_json(folder: Path, name: str, payload: dict) -> None:
    """NaN이 섞이면 실패하도록 JSON 파일을 쓴다."""
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    (folder / name).write_text(text, encoding="utf-8")


def load_holdings_with_retry(ticker: str) -> bool:
    """보유종목을 최대 ATTEMPTS번 받아 본다."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            get_holdings(ticker)
            return True
        except Exception as exc:
            log(f"{ticker} 보유종목 실패 {attempt}/{ATTEMPTS}: {exc}")
            if attempt < ATTEMPTS:
                time.sleep(RETRY_WAIT_SECONDS)
    return False


def load_prices_with_retry(ticker: str) -> bool:
    """가격을 최대 ATTEMPTS번 받아 본다. 빠진 종목이 많으면 캐시를 지우고 다시 받는다."""
    for attempt in range(1, ATTEMPTS + 1):
        result = build_performance(ticker, "1M")
        complete = (
            result["summary"]["etf_return_pct"] is not None
            and result["missing_weight_pct"] <= MAX_MISSING_WEIGHT_PCT
        )
        if complete:
            return True
        log(
            f"{ticker} 가격 불완전 {attempt}/{ATTEMPTS}: "
            f"{result['price_error'] or f'빠진 비중 {result['missing_weight_pct']}%'}"
        )
        if attempt < ATTEMPTS:
            for path in price_cache_paths(result["ticker"]):
                path.unlink(missing_ok=True)
            time.sleep(RETRY_WAIT_SECONDS)
    return False


def reuse_news(fetch):
    """같은 뉴스 검색은 반복하지 않는다. 실패하면 잠시 뒤 한 번 더 받고, 실패한 결과는 저장하지 않는다."""
    found: dict = {}

    def cached(*args):
        if args in found:
            return found[args]
        headlines, failed = fetch(*args)
        if failed:
            # Google 뉴스의 429는 잠시 뒤 풀리는 경우가 많다.
            time.sleep(NEWS_RETRY_WAIT_SECONDS)
            headlines, failed = fetch(*args)
        if not failed:
            found[args] = (headlines, failed)
        return headlines, failed

    return cached


def build_summaries(folder: Path, available: set[str]) -> list[dict]:
    """설정한 ETF·기간의 최근 호재·악재를 만든다. 실패 목록을 반환한다."""
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    app.summarize.fetch_headlines = reuse_news(app.summarize.fetch_headlines)
    app.summarize.fetch_field_headlines = reuse_news(app.summarize.fetch_field_headlines)
    failures = []
    for ticker in config["summary_etfs"]:
        if ticker not in available:
            continue
        for period in config["summary_periods"]:
            try:
                result = app.summarize.summarize(ticker, period)
                write_json(folder, f"summary_{ticker}_{period}.json", result)
                log(f"{ticker} {period} 요약 완료")
            except Exception as exc:
                log(f"{ticker} {period} 요약 실패: {exc}")
                failures.append(
                    {"ticker": ticker, "period": period, "stage": "summary", "error": "요약을 만들지 못했습니다."}
                )
    return failures


def build_calculator_data(folder: Path, available: set[str]) -> list[dict]:
    """적립 계산기가 읽는 보유종목(섹터 포함), ETF 종가, 환율 파일을 만든다."""
    failures = []
    for ticker in sorted(available):
        try:
            write_json(folder, f"holdings_{ticker}.json", holdings_with_sectors(ticker))
        except Exception as exc:
            log(f"{ticker} 계산기 데이터 실패: {exc}")
            failures.append({"ticker": ticker, "stage": "calc", "error": "계산기 데이터를 만들지 못했습니다."})
    try:
        prices = etf_prices()
        write_json(folder, "prices.json", prices)
        for ticker in sorted(available - set(prices)):
            failures.append({"ticker": ticker, "stage": "calc", "error": "최근 종가를 불러오지 못했습니다."})
    except Exception as exc:
        log(f"ETF 종가 실패: {exc}")
        failures.append({"ticker": "ETF", "stage": "calc", "error": "최근 종가를 불러오지 못했습니다."})
    try:
        write_json(folder, "fx.json", usd_krw())
    except Exception as exc:
        log(f"환율 실패: {exc}")
        failures.append({"ticker": "KRW=X", "stage": "calc", "error": "환율을 불러오지 못했습니다."})
    return failures


def build(folder: Path) -> tuple[dict, int]:
    """folder에 JSON을 쓰고 meta 내용과 가격까지 성공한 ETF 수를 반환한다."""
    failures: list[dict] = []
    etfs: list[dict] = []
    priced = 0
    available: set[str] = set()

    for etf in list_etfs():
        ticker = etf["ticker"]
        if not load_holdings_with_retry(ticker):
            failures.append({"ticker": ticker, "error": "보유종목을 불러오지 못했습니다."})
            continue
        if load_prices_with_retry(ticker):
            priced += 1
        else:
            failures.append({"ticker": ticker, "error": "가격을 모두 불러오지 못했습니다."})

        info = {**etf, "as_of": None, "price_as_of": None}
        for period in PERIODS:
            try:
                result = build_performance(ticker, period)
                write_json(folder, f"{ticker}_{period}.json", result)
            except Exception as exc:
                log(f"{ticker} {period} 실패: {exc}")
                failures.append({"ticker": ticker, "period": period, "error": "계산하지 못했습니다."})
                continue
            info["as_of"] = result["as_of"]
            info["price_as_of"] = result["price_as_of"] or info["price_as_of"]
            available.add(ticker)
        if ticker in available:
            etfs.append(info)
        log(f"{ticker} 완료")

    pairs = []
    for a, b in COMPARE_PAIRS:
        if not {a, b} <= available:
            failures.append({"ticker": f"{a}-{b}", "error": "비교 데이터를 만들지 못했습니다."})
            continue
        for period in PERIODS:
            try:
                write_json(folder, f"compare_{a}_{b}_{period}.json", build_comparison(a, b, period))
            except Exception as exc:
                log(f"{a}-{b} {period} 비교 실패: {exc}")
                failures.append({"ticker": f"{a}-{b}", "period": period, "error": "계산하지 못했습니다."})
        pairs.append([a, b])

    if priced:
        failures += build_summaries(folder, available)

    failures += build_calculator_data(folder, available)

    meta = {
        "generated_at_kst": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "data_date": max((e["price_as_of"] for e in etfs if e["price_as_of"]), default=None),
        "etfs": etfs,
        "periods": list(PERIODS),
        "compare_pairs": pairs,
        "failures": failures,
    }
    write_json(folder, "meta.json", meta)
    return meta, priced


def main() -> int:
    """임시 폴더에 만든 뒤 성공했을 때만 site/data/를 바꾼다."""
    staging = OUTPUT_DIR.with_name("data.tmp")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)

    meta, priced = build(staging)
    if not priced:
        shutil.rmtree(staging)
        log("가격을 받은 ETF가 없어 기존 site/data/를 그대로 둡니다.")
        return 1

    shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
    staging.rename(OUTPUT_DIR)
    log(f"site/data/ 생성 완료. 데이터 기준일 {meta['data_date']}, 실패 {len(meta['failures'])}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
