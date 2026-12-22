"""기여도 계산. 기간 시작 비중은 현재 비중과 기간 수익률로 거꾸로 추정한다."""

from __future__ import annotations

import pandas as pd

from app.holdings import OTHER_TICKER, get_etf, get_holdings
from app.prices import (
    PriceError,
    latest_price_date,
    load_prices,
    normalize_period,
    series_return,
)

TOP_N = 5
DIFF_N = 10


def _pp(value: float | None) -> float | None:
    """비율을 화면용 퍼센트 값(소수 셋째 자리)으로 바꾼다."""
    return None if value is None else round(value * 100, 3)


def estimate_start_weights(weights: dict[str, float], returns: dict[str, float]) -> dict[str, float]:
    """현재 비중을 (1+수익률)로 나눠 기간 시작 비중을 추정한다. 비중 합계는 유지한다."""
    raw = {ticker: weights[ticker] / (1 + value) for ticker, value in returns.items()}
    raw_total = sum(raw.values())
    if not raw_total:
        return {}
    scale = sum(weights[ticker] for ticker in returns) / raw_total
    return {ticker: value * scale for ticker, value in raw.items()}


def build_performance(ticker: str, period: str) -> dict:
    """ETF 한 개의 종목별 수익률·기여도와 요약 카드 값을 만든다."""
    period_key = normalize_period(period)
    etf = get_etf(ticker)
    holdings = get_holdings(ticker)
    stocks = [r["ticker"] for r in holdings["holdings"] if r["ticker"] != OTHER_TICKER]
    price_ticker = etf["price_ticker"]

    prices = pd.DataFrame()
    price_error = None
    from_price_cache = False
    try:
        prices, from_price_cache = load_prices(holdings["ticker"], stocks + [price_ticker])
    except PriceError as exc:
        price_error = str(exc)

    price_as_of = None
    etf_return = None
    if not prices.empty:
        stock_prices = prices.reindex(columns=stocks).dropna(how="all")
        price_as_of = latest_price_date(stock_prices)
        if price_as_of and price_ticker in prices.columns:
            # 국내 ETF는 미국보다 하루 먼저 새 가격이 생기므로 종목 기준일에서 자른다.
            etf_series = prices.loc[prices.index <= pd.Timestamp(price_as_of), price_ticker]
            etf_return = series_return(etf_series, period_key)

    returns = {}
    for symbol in stocks:
        if symbol in prices.columns:
            value = series_return(prices[symbol], period_key)
            if value is not None:
                returns[symbol] = value
    weights = {r["ticker"]: r["weight"] for r in holdings["holdings"]}
    start_weights = estimate_start_weights(weights, returns)

    rows = []
    missing = []
    missing_weight = 0.0
    total = 0.0
    priced = 0
    for row in holdings["holdings"]:
        symbol = row["ticker"]
        value = returns.get(symbol)
        start_weight = start_weights.get(symbol)
        contribution = None if start_weight is None else start_weight * value
        if contribution is None:
            missing_weight += row["weight"]
            if symbol != OTHER_TICKER:
                missing.append(symbol)
        else:
            total += contribution
            priced += 1
        rows.append(
            {
                **row,
                "start_weight": start_weight,
                "return": value,
                "return_pct": None if value is None else round(value * 100, 2),
                "contribution": contribution,
                "contribution_pp": _pp(contribution),
            }
        )
    rows.sort(
        key=lambda r: (r["contribution"] is not None, r["contribution"] or 0.0, r["weight"]),
        reverse=True,
    )

    contribution_sum = total if priced else None
    unexplained = None
    if etf_return is not None and contribution_sum is not None:
        unexplained = etf_return - contribution_sum
    ranked = [r for r in rows if r["contribution"] is not None]

    return {
        "ticker": holdings["ticker"],
        "name": holdings["name"],
        "currency": etf["currency"],
        "period": period_key,
        "as_of": holdings.get("as_of"),
        "price_as_of": price_as_of,
        "source": holdings.get("source"),
        "proxy_ticker": holdings.get("proxy_ticker"),
        "from_cache": holdings.get("from_cache"),
        "from_price_cache": from_price_cache,
        "count": len(rows),
        "weight_sum": holdings.get("weight_sum"),
        "weight_sum_pct": holdings.get("weight_sum_pct"),
        "missing_prices": missing,
        "missing_weight_pct": round(missing_weight * 100, 2),
        "price_error": price_error,
        "summary": {
            "etf_return_pct": _pp(etf_return),
            "contribution_sum_pp": _pp(contribution_sum),
            "unexplained_pp": _pp(unexplained),
            "top": [r for r in ranked if r["contribution"] > 0][:TOP_N],
            "bottom": [r for r in reversed(ranked) if r["contribution"] < 0][:TOP_N],
        },
        "holdings": rows,
    }


def _side(result: dict, other_tickers: set[str]) -> dict:
    """비교 화면의 한쪽 열에 필요한 값을 만든다."""
    def mark(items: list[dict]) -> list[dict]:
        return [{**item, "only_here": item["ticker"] not in other_tickers} for item in items]

    keys = ("ticker", "name", "as_of", "price_as_of", "currency", "price_error", "missing_weight_pct")
    summary = result["summary"]
    return {
        **{key: result[key] for key in keys},
        "etf_return_pct": summary["etf_return_pct"],
        "contribution_sum_pp": summary["contribution_sum_pp"],
        "unexplained_pp": summary["unexplained_pp"],
        "top": mark(summary["top"]),
        "bottom": mark(summary["bottom"]),
    }


def contribution_gaps(a: dict, b: dict, limit: int = DIFF_N) -> list[dict]:
    """두 ETF의 종목별 기여도 차이(A-B)를 절댓값이 큰 순으로 반환한다."""
    def by_ticker(result: dict) -> dict:
        return {r["ticker"]: r for r in result["holdings"] if r["ticker"] != OTHER_TICKER}

    left, right = by_ticker(a), by_ticker(b)
    gaps = []
    for ticker in left.keys() | right.keys():
        row_a, row_b = left.get(ticker), right.get(ticker)
        # 보유하지만 가격이 없는 종목은 차이를 알 수 없으므로 뺀다.
        if any(r is not None and r["contribution"] is None for r in (row_a, row_b)):
            continue
        value_a = row_a["contribution"] if row_a else 0.0
        value_b = row_b["contribution"] if row_b else 0.0
        base = row_a or row_b
        gaps.append(
            {
                "ticker": ticker,
                "name": base["name"],
                "return_pct": base["return_pct"],
                "weight_a": row_a["start_weight"] if row_a else None,
                "weight_b": row_b["start_weight"] if row_b else None,
                "contribution_a_pp": _pp(value_a) if row_a else None,
                "contribution_b_pp": _pp(value_b) if row_b else None,
                "gap_pp": _pp(value_a - value_b),
            }
        )
    gaps.sort(key=lambda g: (-abs(g["gap_pp"]), g["ticker"]))
    return gaps[:limit]


def build_comparison(a: str, b: str, period: str) -> dict:
    """같은 기간의 두 ETF를 나란히 비교한다."""
    first = build_performance(a, period)
    second = build_performance(b, period)
    tickers_a = {r["ticker"] for r in first["holdings"]}
    tickers_b = {r["ticker"] for r in second["holdings"]}
    return_a = first["summary"]["etf_return_pct"]
    return_b = second["summary"]["etf_return_pct"]
    gap = None if return_a is None or return_b is None else round(return_a - return_b, 3)
    return {
        "period": first["period"],
        "return_gap_pp": gap,
        "a": _side(first, tickers_b),
        "b": _side(second, tickers_a),
        "gaps": contribution_gaps(first, second),
    }
