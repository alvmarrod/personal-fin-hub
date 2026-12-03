"""Asset analysis.

Reads the cached fundamentals payload and derives the fair value, the
Buffett-style checklist and the five-year trends. The service never writes.
"""

import json
import math
from datetime import UTC, datetime, timedelta

from db import queries
from db.analytics_queries import get_latest_prices
from db.connection import get_db
from models import (
    AnalysisCounts,
    AnalysisItem,
    AnalysisResponse,
    AssetType,
    BuffettCriterion,
    StockAnalysis,
    StockFundamentals,
    StockTrends,
    TrendSeries,
)

STALE_HOURS = 168.0


class AnalysisError(Exception):
    """Base class for analysis failures."""


class AnalysisNotFound(AnalysisError):
    pass


def _finite(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _pct(value) -> float | None:
    number = _finite(value)
    return number * 100 if number is not None else None


def _r(value: float | None) -> float | None:
    return round(value + 0.0, 2) if value is not None and math.isfinite(value) else None


def _parse_ts(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except (TypeError, ValueError):
        return None


def _is_stale(fetched_at: str | None) -> bool:
    dt = _parse_ts(fetched_at)
    if dt is None:
        return False
    return dt < datetime.now(UTC) - timedelta(hours=STALE_HOURS)


def _load_payload(row: dict | None) -> dict:
    if not row:
        return {}
    try:
        data = json.loads(row["payload"])
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _row(block, keys: tuple[str, ...]) -> dict:
    if not isinstance(block, dict):
        return {}
    for key in keys:
        row = block.get(key)
        if isinstance(row, dict) and row:
            return row
    return {}


def _series(block, keys: tuple[str, ...], years: list[str]) -> list[float | None]:
    row = _row(block, keys)
    return [_finite(row.get(year)) for year in years]


def _latest(row: dict) -> float | None:
    if not isinstance(row, dict) or not row:
        return None
    for key in sorted(row, reverse=True):
        value = _finite(row[key])
        if value is not None:
            return value
    return None


def _years(*blocks) -> list[str]:
    dates: set[str] = set()
    for block in blocks:
        if not isinstance(block, dict):
            continue
        for row in block.values():
            if isinstance(row, dict):
                dates.update(key for key in row if isinstance(key, str) and len(key) >= 10)
    return sorted(dates)[-5:]


def _fcf_series(cashflow, years: list[str]) -> list[float | None]:
    direct = _row(cashflow, ("Free Cash Flow",))
    operating = _row(cashflow, ("Operating Cash Flow",))
    capex_row = _row(cashflow, ("Capital Expenditure",))
    values = []
    for year in years:
        value = _finite(direct.get(year))
        if value is None:
            ocf = _finite(operating.get(year))
            capex = _finite(capex_row.get(year))
            if ocf is not None and capex is not None:
                value = ocf - abs(capex)
        values.append(value)
    return values


def _ratio(numerators: list[float | None], denominators: list[float | None]) -> list[float | None]:
    result: list[float | None] = []
    for numerator, denominator in zip(numerators, denominators, strict=False):
        if numerator is None or denominator in (None, 0):
            result.append(None)
        else:
            result.append(numerator / denominator * 100)
    return result


def _cagr(values: list[float | None]) -> float | None:
    clean = [value for value in values if value is not None and value > 0]
    if len(clean) < 3:
        return None
    first, last = clean[0], clean[-1]
    if first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / (len(clean) - 1)) - 1


def _fair_value(info: dict, price: float | None, financials, years: list[str], net_income: list[float | None]) -> dict:
    warnings: list[str] = []
    eps = _finite(info.get("trailingEps")) or _finite(info.get("epsTrailingTwelveMonths"))
    eps_source = "trailing_eps"
    pe = _finite(info.get("trailingPE"))
    implied_eps = price / pe if price and pe and pe > 0 else None
    if eps is not None and implied_eps is not None:
        if abs(eps - implied_eps) / abs(implied_eps) > 0.25:
            warnings.append("eps_pe_mismatch")
            eps = implied_eps
            eps_source = "pe_implied"
    elif eps is None and implied_eps is not None:
        eps = implied_eps
        eps_source = "pe_implied"

    if eps is None or eps <= 0:
        return {
            "eps": _r(eps),
            "eps_source": eps_source,
            "growth": None,
            "growth_raw": None,
            "growth_source": None,
            "fair_value": None,
            "margin": None,
            "margin_for_criteria": None,
            "warnings": [*warnings, "eps_unavailable"],
        }

    eps_series = _series(financials, ("Basic EPS", "Diluted EPS", "EPS"), years)
    candidates = [
        (_cagr(net_income), "5y_net_income_cagr"),
        (_cagr(eps_series), "5y_eps_cagr"),
        (_finite(info.get("earningsGrowth")), "earnings_growth"),
    ]
    usable = [(value, source) for value, source in candidates if value is not None and value > 0]
    growth_raw: float | None
    growth_source: str | None
    if usable:
        growth_raw, growth_source = usable[0]
    else:
        # Report the first available input so the detail can explain the rejection.
        available = [(value, source) for value, source in candidates if value is not None]
        growth_raw, growth_source = available[0] if available else (None, None)

    if growth_raw is None or growth_raw <= 0:
        return {
            "eps": _r(eps),
            "eps_source": eps_source,
            "growth": None,
            "growth_raw": growth_raw,
            "growth_source": growth_source,
            "fair_value": None,
            "margin": None,
            "margin_for_criteria": None,
            "warnings": [
                *warnings,
                "growth_unavailable" if growth_raw is None else "growth_non_positive",
            ],
        }

    growth = growth_raw
    if growth > 2.0:
        growth = growth / 100
        warnings.append("growth_normalized")

    fair_value = eps * (8.5 + 2 * growth * 100)
    margin = None
    if price is not None:
        margin = (fair_value - price) / fair_value * 100
        if fair_value / price > 3 or fair_value / price < 0.33:
            warnings.append("fair_value_outlier")

    return {
        "eps": _r(eps),
        "eps_source": eps_source,
        "growth": growth,
        "growth_raw": growth_raw,
        "growth_source": growth_source,
        "fair_value": _r(fair_value),
        "margin": _r(margin),
        "margin_for_criteria": None if "fair_value_outlier" in warnings else margin,
        "warnings": warnings,
    }


def _trend_amount(values: list[float | None]) -> TrendSeries:
    clean = [value for value in values if value is not None]
    rounded = [_r(value) for value in values]
    if len(clean) < 3:
        return TrendSeries(values=rounded, verdict="insufficient", unit="amount")

    sign_change = any(value > 0 for value in clean) and any(value < 0 for value in clean)
    changes = [right - left for left, right in zip(clean, clean[1:], strict=False)]
    rises = sum(1 for change in changes if change > 0)
    falls = sum(1 for change in changes if change < 0)
    if sign_change or (rises >= 2 and falls >= 2):
        return TrendSeries(values=rounded, verdict="volatile", unit="amount")

    first, last = clean[0], clean[-1]
    if first > 0 and last > 0:
        change = ((last / first) ** (1 / (len(clean) - 1)) - 1) * 100
    elif first != 0:
        change = (last - first) / abs(first) * 100
    else:
        change = None

    if change is None:
        verdict = "insufficient"
    elif change >= 5:
        verdict = "growing"
    elif change <= -5:
        verdict = "declining"
    else:
        verdict = "stable"
    return TrendSeries(values=rounded, change_pct=_r(change), verdict=verdict, unit="amount")


def _trend_pct(values: list[float | None]) -> TrendSeries:
    clean = [value for value in values if value is not None]
    rounded = [_r(value) for value in values]
    if len(clean) < 3:
        return TrendSeries(values=rounded, verdict="insufficient", unit="pct")

    changes = [right - left for left, right in zip(clean, clean[1:], strict=False)]
    rises = sum(1 for change in changes if change > 0)
    falls = sum(1 for change in changes if change < 0)
    if rises >= 2 and falls >= 2:
        return TrendSeries(values=rounded, verdict="volatile", unit="pct")

    change = clean[-1] - clean[0]
    if change >= 2:
        verdict = "improving"
    elif change <= -2:
        verdict = "deteriorating"
    else:
        verdict = "stable"
    return TrendSeries(values=rounded, change_pp=_r(change), verdict=verdict, unit="pct")


def _overall_trend(metrics: dict[str, TrendSeries]) -> str:
    revenue = metrics["revenue"]
    net_income = metrics["net_income"]
    free_cashflow = metrics["free_cashflow"]
    margin = metrics["net_margin"]
    roe = metrics["roe"]
    core = (revenue, net_income, free_cashflow)
    if any(item.verdict == "insufficient" for item in core):
        return "insufficient"

    if (
        all(item.verdict == "growing" for item in core)
        and margin.verdict in ("stable", "improving")
        and roe.verdict in ("stable", "improving")
    ):
        return "growing"

    if (
        any(item.verdict == "declining" for item in core)
        or margin.verdict == "deteriorating"
        or roe.verdict == "deteriorating"
    ):
        return "deteriorating"

    if (
        all(item.verdict in ("stable", "growing") for item in core)
        and margin.verdict in ("stable", "improving")
        and roe.verdict in ("stable", "improving")
    ):
        return "stable"

    return "mixed"


def _ttm_dividends(dividends) -> float | None:
    if not isinstance(dividends, dict) or not dividends:
        return None
    dates = sorted(key for key in dividends if isinstance(key, str))
    if not dates:
        return None
    try:
        latest = datetime.fromisoformat(dates[-1][:10])
    except ValueError:
        return None
    cutoff = latest - timedelta(days=365)
    total = 0.0
    found = False
    for key in dates:
        try:
            when = datetime.fromisoformat(key[:10])
        except ValueError:
            continue
        if when < cutoff:
            continue
        value = _finite(dividends[key])
        if value is not None:
            total += value
            found = True
    return total if found else None


def _debt_to_equity(info: dict, balance_sheet) -> float | None:
    direct = _finite(info.get("debtToEquity"))
    if direct is not None:
        return _r(direct)
    total_debt = _latest(_row(balance_sheet, ("Total Debt",)))
    equity = _latest(_row(balance_sheet, ("Stockholders Equity", "Total Stockholder Equity")))
    if total_debt is None or equity in (None, 0):
        return None
    return _r(total_debt / equity * 100)


def _roic(info: dict, financials, balance_sheet) -> float | None:
    operating_income = _latest(_row(financials, ("Operating Income",)))
    if operating_income is None:
        operating_income = _finite(info.get("operatingIncome"))
    if operating_income is None:
        return None

    tax_provision = _latest(_row(financials, ("Tax Provision",)))
    pretax = _latest(_row(financials, ("Pretax Income",)))
    tax_rate: float | None
    if tax_provision is not None and pretax not in (None, 0):
        tax_rate = tax_provision / pretax
    else:
        tax_rate = _finite(info.get("effectiveTaxRate"))
    tax_rate = 0.25 if tax_rate is None else max(0.0, min(1.0, tax_rate))
    nopat = operating_income * (1 - tax_rate)

    invested = _latest(_row(balance_sheet, ("Invested Capital",)))
    if invested is None:
        total_debt = _finite(info.get("totalDebt"))
        if total_debt is None:
            total_debt = _latest(_row(balance_sheet, ("Total Debt",)))
        equity = _latest(_row(balance_sheet, ("Stockholders Equity", "Total Stockholder Equity")))
        cash = _finite(info.get("totalCash"))
        if cash is None:
            cash = _latest(_row(balance_sheet, ("Cash And Cash Equivalents",)))
        if total_debt is not None and equity is not None and cash is not None:
            invested = total_debt + equity - cash
    if invested is None or invested <= 0:
        return None
    return _r(nopat / invested * 100)


def _fundamentals(
    info: dict,
    price: float | None,
    financials,
    balance_sheet,
    cashflow,
    dividends,
    years: list[str],
    trends: dict[str, TrendSeries],
) -> StockFundamentals:
    trailing_eps = _finite(info.get("trailingEps")) or _finite(info.get("epsTrailingTwelveMonths"))
    ttm_dividends = _ttm_dividends(dividends)
    dividend_yield = None
    if price:
        dividend_yield = _r((ttm_dividends or 0.0) / price * 100)

    payout = _pct(info.get("payoutRatio"))
    if payout is None and trailing_eps and trailing_eps > 0 and ttm_dividends is not None:
        payout = _r(ttm_dividends / trailing_eps * 100)

    fcf = _finite(info.get("freeCashflow"))
    if fcf is None:
        fcf = _latest(_row(cashflow, ("Free Cash Flow",)))

    roe = None
    if trends["roe"].values:
        roe = next((value for value in reversed(trends["roe"].values) if value is not None), None)
    if roe is None:
        roe = _pct(info.get("returnOnEquity"))

    pe = _finite(info.get("trailingPE"))
    if pe is None and price and trailing_eps and trailing_eps > 0:
        pe = price / trailing_eps

    target = _finite(info.get("targetMeanPrice"))
    target_upside = None
    if target is not None and price:
        target_upside = _r((target - price) / price * 100)

    revenue_latest = _latest(_row(financials, ("Total Revenue", "Operating Revenue")))
    operating_margin = _pct(info.get("operatingMargins"))
    if operating_margin is None and revenue_latest not in (None, 0):
        operating_income = _latest(_row(financials, ("Operating Income",)))
        if operating_income is not None:
            operating_margin = _r(operating_income / revenue_latest * 100)

    fcf_margin = None
    if fcf is not None and revenue_latest not in (None, 0):
        fcf_margin = _r(fcf / revenue_latest * 100)

    earnings_growth_pct = _pct(info.get("earningsGrowth"))
    peg = _r(_finite(info.get("pegRatio")))
    if peg is not None and peg <= 0:
        peg = None
    if peg is None and pe is not None and pe > 0 and earnings_growth_pct is not None and earnings_growth_pct > 0:
        peg = _r(pe / earnings_growth_pct)

    risk = _finite(info.get("overallRisk"))
    overall_risk = int(risk) if risk is not None and 1 <= risk <= 10 else None

    return StockFundamentals(
        market_cap=_finite(info.get("marketCap")),
        pe=_r(pe),
        forward_pe=_r(_finite(info.get("forwardPE"))),
        peg=peg,
        pb=_r(_finite(info.get("priceToBook"))),
        roe_pct=_r(roe),
        roic_pct=_roic(info, financials, balance_sheet),
        debt_to_equity_pct=_debt_to_equity(info, balance_sheet),
        operating_margin_pct=_r(operating_margin),
        profit_margin_pct=_pct(info.get("profitMargins")),
        fcf_margin_pct=fcf_margin,
        revenue_growth_pct=_pct(info.get("revenueGrowth")),
        earnings_growth_pct=earnings_growth_pct,
        free_cashflow=_r(fcf),
        dividend_yield_pct=dividend_yield,
        payout_ratio_pct=payout,
        beta=_r(_finite(info.get("beta"))),
        overall_risk=overall_risk,
        week52_low=_r(_finite(info.get("fiftyTwoWeekLow"))),
        week52_high=_r(_finite(info.get("fiftyTwoWeekHigh"))),
        analyst_target=_r(target),
        target_upside_pct=target_upside,
        recommendation=info.get("recommendationKey"),
    )


def _criteria(
    fundamentals: StockFundamentals,
    margin_of_safety_pct: float | None,
) -> list[BuffettCriterion]:
    roe = fundamentals.roe_pct
    roic = fundamentals.roic_pct
    debt = fundamentals.debt_to_equity_pct
    margin = fundamentals.profit_margin_pct
    fcf = fundamentals.free_cashflow
    revenue_growth = fundamentals.revenue_growth_pct
    earnings_growth = fundamentals.earnings_growth_pct
    forward_pe = fundamentals.forward_pe

    growth_available = revenue_growth is not None and earnings_growth is not None
    growth_passed = None
    if revenue_growth is not None and earnings_growth is not None:
        growth_passed = revenue_growth > 0 and earnings_growth > 0

    return [
        BuffettCriterion(
            key="roe",
            value=roe,
            threshold=15,
            unit="pct",
            available=roe is not None,
            passed=roe >= 15 if roe is not None else None,
        ),
        BuffettCriterion(
            key="roic",
            value=roic,
            threshold=12,
            unit="pct",
            available=roic is not None,
            passed=roic >= 12 if roic is not None else None,
        ),
        BuffettCriterion(
            key="debt_to_equity",
            value=debt,
            threshold=50,
            unit="pct",
            available=debt is not None,
            passed=debt <= 50 if debt is not None else None,
        ),
        BuffettCriterion(
            key="profit_margin",
            value=margin,
            threshold=10,
            unit="pct",
            available=margin is not None,
            passed=margin >= 10 if margin is not None else None,
        ),
        BuffettCriterion(
            key="free_cashflow",
            value=fcf,
            threshold=0,
            unit="amount",
            available=fcf is not None,
            passed=fcf > 0 if fcf is not None else None,
        ),
        BuffettCriterion(
            key="growth",
            value=revenue_growth,
            secondary=earnings_growth if growth_available else None,
            threshold=0,
            unit="pct",
            available=growth_available,
            passed=growth_passed,
        ),
        BuffettCriterion(
            key="margin_of_safety",
            value=margin_of_safety_pct,
            threshold=25,
            unit="pct",
            available=margin_of_safety_pct is not None,
            passed=margin_of_safety_pct >= 25 if margin_of_safety_pct is not None else None,
        ),
        BuffettCriterion(
            key="forward_pe",
            value=forward_pe,
            threshold=20,
            unit="ratio",
            available=forward_pe is not None,
            passed=forward_pe <= 20 if forward_pe is not None else None,
        ),
    ]


def _score(criteria: list[BuffettCriterion]) -> tuple[int | None, int | None, str]:
    available = [criterion for criterion in criteria if criterion.available]
    max_score = len(available) or None
    passed = sum(1 for criterion in available if criterion.passed)
    score = passed if max_score else None
    if max_score is None or max_score < 4:
        return score, max_score, "insufficient"
    ratio = passed / max_score
    if ratio >= 0.75:
        verdict = "strong"
    elif ratio >= 0.60:
        verdict = "good"
    elif ratio >= 0.40:
        verdict = "fair"
    else:
        verdict = "weak"
    return score, max_score, verdict


def analyse(payload: dict, price: float | None) -> dict:
    raw_info = payload.get("info")
    info = raw_info if isinstance(raw_info, dict) else {}
    raw_financials = payload.get("financials")
    financials = raw_financials if isinstance(raw_financials, dict) else {}
    raw_balance_sheet = payload.get("balance_sheet")
    balance_sheet = raw_balance_sheet if isinstance(raw_balance_sheet, dict) else {}
    raw_cashflow = payload.get("cashflow")
    cashflow = raw_cashflow if isinstance(raw_cashflow, dict) else {}
    raw_dividends = payload.get("dividends")
    dividends = raw_dividends if isinstance(raw_dividends, dict) else {}

    years = _years(financials, balance_sheet, cashflow)
    revenue = _series(financials, ("Total Revenue", "Operating Revenue"), years)
    net_income = _series(
        financials,
        (
            "Net Income",
            "Net Income Common Stockholders",
            "Net Income Applicable To Common Shares",
        ),
        years,
    )
    equity = _series(
        balance_sheet,
        ("Total Stockholder Equity", "Stockholders Equity"),
        years,
    )
    free_cashflow = _fcf_series(cashflow, years)
    net_margin = _ratio(net_income, revenue)
    roe = _ratio(net_income, equity)

    metrics = {
        "revenue": _trend_amount(revenue),
        "net_income": _trend_amount(net_income),
        "free_cashflow": _trend_amount(free_cashflow),
        "net_margin": _trend_pct(net_margin),
        "roe": _trend_pct(roe),
    }
    trends = StockTrends(years=years, metrics=metrics, overall=_overall_trend(metrics))

    fair = _fair_value(info, price, financials, years, net_income)

    fundamentals = _fundamentals(info, price, financials, balance_sheet, cashflow, dividends, years, metrics)
    criteria = _criteria(fundamentals, fair["margin_for_criteria"])
    score, max_score, verdict = _score(criteria)

    return {
        "info": info,
        "fair_value": fair["fair_value"],
        "margin_of_safety_pct": fair["margin"],
        "fair_value_eps": fair["eps"],
        "trailing_eps": fair["eps"],
        "earnings_growth": fair["growth"],
        "fair_value_eps_source": fair["eps_source"],
        "fair_value_growth_source": fair["growth_source"],
        "fair_value_growth_raw": fair["growth_raw"],
        "fair_value_warnings": fair["warnings"],
        "fair_value_flagged": bool(fair["warnings"]),
        "fundamentals": fundamentals,
        "criteria": criteria,
        "trends": trends,
        "checklist_score": score,
        "checklist_max": max_score,
        "checklist_verdict": verdict,
    }


def _held_codes(conn) -> set[str]:
    from services.analytics_svc import get_holdings

    return {holding.market_code for holding in get_holdings(conn) if holding.net_quantity > 0}


def _item(asset: dict, price_row: dict | None, fundamentals_row: dict | None, held: bool) -> AnalysisItem:
    payload = _load_payload(fundamentals_row) if fundamentals_row else {}
    raw_info = payload.get("info")
    info = raw_info if isinstance(raw_info, dict) else {}

    price = _finite(price_row["price"]) if price_row else None
    price_as_of = price_row["timestamp"] if price_row else None
    price_source = "market-api" if price_row else "none"
    if price is None:
        price = _finite(info.get("currentPrice"))
        if price is not None:
            price_source = "fundamentals"
            price_as_of = fundamentals_row["fetched_at"] if fundamentals_row else None

    asset_type = asset["asset_type"]
    has_fundamentals = bool(fundamentals_row) and asset_type == "STOCK"
    common = {
        "market_code": asset["market_code"],
        "ticker": asset.get("ticker"),
        "name": asset.get("name") or info.get("longName") or asset["market_code"],
        "asset_type": asset_type,
        "asset_class": asset.get("asset_class"),
        "currency": asset.get("currency_code") or info.get("currency"),
        "held": held,
        "price": _r(price),
        "price_as_of": price_as_of,
        "price_source": price_source,
        "has_fundamentals": has_fundamentals,
        "fetched_at": fundamentals_row["fetched_at"] if fundamentals_row else None,
        "stale": _is_stale(fundamentals_row["fetched_at"]) if fundamentals_row and has_fundamentals else False,
    }
    if not has_fundamentals:
        return AnalysisItem(**common)

    analysis = analyse(payload, price)
    return AnalysisItem(
        **common,
        fair_value=analysis["fair_value"],
        margin_of_safety_pct=analysis["margin_of_safety_pct"],
        fair_value_flagged=analysis["fair_value_flagged"],
        pe=analysis["fundamentals"].pe,
        roe_pct=analysis["fundamentals"].roe_pct,
        checklist_score=analysis["checklist_score"],
        checklist_max=analysis["checklist_max"],
        checklist_verdict=analysis["checklist_verdict"],
        trend=analysis["trends"].overall,
    )


def list_analysis() -> AnalysisResponse:
    conn = get_db()
    assets = [asset for asset in queries.get_all_market_assets(conn) if asset["asset_type"] == "STOCK"]
    prices = {row["market_code"]: row for row in get_latest_prices(conn)}
    fundamentals = {row["market_code"]: row for row in queries.list_market_fundamentals(conn)}
    held = _held_codes(conn)

    items = [
        _item(
            asset,
            prices.get(asset["market_code"]),
            fundamentals.get(asset["market_code"]),
            asset["market_code"] in held,
        )
        for asset in assets
    ]
    items.sort(
        key=lambda item: (
            item.checklist_score is None,
            -(item.checklist_score or 0),
            -(item.margin_of_safety_pct or 0),
            item.market_code,
        )
    )

    counts = AnalysisCounts(
        total=len(assets),
        stocks=sum(1 for asset in assets if asset["asset_type"] == "STOCK"),
        analysed=sum(1 for item in items if item.has_fundamentals),
        stale=sum(1 for item in items if item.stale),
    )
    as_of = max((row["fetched_at"] for row in fundamentals.values()), default=None)
    return AnalysisResponse(as_of=as_of, counts=counts, items=items)


def get_analysis(market_code: str) -> StockAnalysis:
    conn = get_db()
    asset = queries.get_market_asset(conn, market_code)
    if asset is None:
        raise AnalysisNotFound(f"Market asset '{market_code}' not found")

    price_row = next(
        (row for row in get_latest_prices(conn) if row["market_code"] == market_code),
        None,
    )
    fundamentals_row = queries.get_market_fundamentals(conn, market_code)
    held = market_code in _held_codes(conn)
    item = _item(asset, price_row, fundamentals_row, held)

    if not item.has_fundamentals:
        return StockAnalysis(**item.model_dump())

    payload = _load_payload(fundamentals_row)
    analysis = analyse(payload, item.price)
    info = analysis["info"]
    return StockAnalysis(
        **item.model_dump(),
        sector=info.get("sector"),
        industry=info.get("industry"),
        long_name=info.get("longName"),
        description=info.get("longBusinessSummary"),
        fair_value_eps=_r(analysis["trailing_eps"]),
        fair_value_growth_pct=_pct(analysis["earnings_growth"]),
        fair_value_eps_source=analysis["fair_value_eps_source"],
        fair_value_growth_source=analysis["fair_value_growth_source"],
        fair_value_growth_raw_pct=_pct(analysis["fair_value_growth_raw"]),
        fair_value_warnings=analysis["fair_value_warnings"],
        fundamentals=analysis["fundamentals"],
        criteria=analysis["criteria"],
        trends=analysis["trends"],
    )


def price_growth_1y(history) -> float | None:
    """Split-adjusted one-year close-to-close price return, in percent."""
    if not isinstance(history, dict) or len(history) < 2:
        return None
    points: list[tuple[datetime, float]] = []
    for key, row in history.items():
        if not isinstance(key, str) or not isinstance(row, dict):
            continue
        close = _finite(row.get("Close"))
        when = _parse_ts(key)
        if close is None or close <= 0 or when is None:
            continue
        points.append((when, close))
    if len(points) < 2:
        return None
    points.sort(key=lambda point: point[0])
    last_when, last_close = points[-1]
    target = last_when - timedelta(days=365)
    base = min(points, key=lambda point: abs((point[0] - target).total_seconds()))
    if base[1] <= 0:
        return None
    return _r((last_close / base[1] - 1) * 100)


def analyse_symbol(
    symbol: str,
    payload: dict,
    price: float | None = None,
    price_growth_1y_pct: float | None = None,
    fetched_at: str | None = None,
) -> StockAnalysis:
    """Build the stored analysis for an imported screener symbol."""
    raw_info = payload.get("info")
    info = raw_info if isinstance(raw_info, dict) else {}
    current_price = price if price is not None else _finite(info.get("currentPrice"))
    analysis = analyse(payload, current_price)
    fundamentals = analysis["fundamentals"]
    return StockAnalysis(
        market_code=symbol,
        ticker=symbol,
        name=info.get("shortName") or info.get("longName") or symbol,
        asset_type=AssetType.STOCK,
        currency=info.get("currency"),
        held=False,
        price=_r(current_price),
        price_as_of=fetched_at,
        price_source="fundamentals",
        has_fundamentals=True,
        fetched_at=fetched_at,
        stale=False,
        fair_value=analysis["fair_value"],
        margin_of_safety_pct=analysis["margin_of_safety_pct"],
        fair_value_flagged=analysis["fair_value_flagged"],
        pe=fundamentals.pe,
        roe_pct=fundamentals.roe_pct,
        checklist_score=analysis["checklist_score"],
        checklist_max=analysis["checklist_max"],
        checklist_verdict=analysis["checklist_verdict"],
        trend=analysis["trends"].overall,
        sector=info.get("sector"),
        industry=info.get("industry"),
        long_name=info.get("longName") or info.get("shortName"),
        description=info.get("longBusinessSummary"),
        price_growth_1y_pct=price_growth_1y_pct,
        fair_value_eps=_r(analysis["trailing_eps"]),
        fair_value_growth_pct=_pct(analysis["earnings_growth"]),
        fair_value_eps_source=analysis["fair_value_eps_source"],
        fair_value_growth_source=analysis["fair_value_growth_source"],
        fair_value_growth_raw_pct=_pct(analysis["fair_value_growth_raw"]),
        fair_value_warnings=analysis["fair_value_warnings"],
        fundamentals=fundamentals,
        criteria=analysis["criteria"],
        trends=analysis["trends"],
    )
