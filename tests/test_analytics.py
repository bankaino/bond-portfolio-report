"""Tests for portfolio analytics (no AI calls involved)."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from analytics import (
    build_portfolio_analytics,
    compare_weeks,
    load_portfolio,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def make_frame(rows):
    columns = ["ticker", "issuer", "coupon_rate", "maturity_date",
               "ytm", "duration", "price", "rating"]
    return pd.DataFrame(rows, columns=columns)


@pytest.fixture
def current():
    return make_frame([
        ["AAA-01", "Alpha", 10.0, "2027-01-01", 11.0, 2.0, 102.0, "A"],
        ["BBB-02", "Beta", 12.0, "2028-01-01", 13.5, 3.0, 95.0, "BBB"],
        ["CCC-03", "Gamma", 14.0, "2026-06-01", 15.0, 1.0, 88.2, "BB"],
    ])


@pytest.fixture
def previous():
    return make_frame([
        ["AAA-01", "Alpha", 10.0, "2027-01-01", 11.5, 2.0, 100.0, "A"],
        ["BBB-02", "Beta", 12.0, "2028-01-01", 13.0, 3.0, 96.0, "BBB"],
        ["CCC-03", "Gamma", 14.0, "2026-06-01", 14.2, 1.0, 90.0, "BB"],
    ])


def test_price_change_pct(current, previous):
    bonds = compare_weeks(current, previous)
    by_ticker = bonds.set_index("ticker")
    assert by_ticker.loc["AAA-01", "price_change_pct"] == 2.0
    assert by_ticker.loc["CCC-03", "price_change_pct"] == -2.0


def test_ytm_change_pp(current, previous):
    bonds = compare_weeks(current, previous)
    by_ticker = bonds.set_index("ticker")
    assert by_ticker.loc["AAA-01", "ytm_change_pp"] == -0.5
    assert by_ticker.loc["BBB-02", "ytm_change_pp"] == 0.5


def test_significant_flag_uses_threshold(current, previous):
    bonds = compare_weeks(current, previous).set_index("ticker")
    # 2.0% and -2.0% exceed the 1.5% threshold, -1.04% does not
    assert bool(bonds.loc["AAA-01", "is_significant"]) is True
    assert bool(bonds.loc["CCC-03", "is_significant"]) is True
    assert bool(bonds.loc["BBB-02", "is_significant"]) is False


def test_aggregates(current, previous):
    result = build_portfolio_analytics(current, previous)
    assert result.avg_ytm == pytest.approx(13.17, abs=0.01)
    assert result.avg_duration == 2.0
    assert result.significant_count == 2
    assert result.avg_ytm_change_pp == pytest.approx(0.27, abs=0.01)


def test_top_movers_sorted_and_signed(current, previous):
    result = build_portfolio_analytics(current, previous)
    assert [m["ticker"] for m in result.top_gainers] == ["AAA-01"]
    assert [m["ticker"] for m in result.top_losers] == ["CCC-03", "BBB-02"]
    assert all(m["price_change_pct"] > 0 for m in result.top_gainers)
    assert all(m["price_change_pct"] < 0 for m in result.top_losers)


def test_prompt_dict_contains_only_aggregates(current, previous):
    payload = build_portfolio_analytics(current, previous).to_prompt_dict()
    assert payload["bonds_total"] == 3
    assert payload["bonds_with_significant_move"] == 2
    # raw per-bond frame must not leak into the LLM payload
    assert all(not isinstance(v, pd.DataFrame) for v in payload.values())


def test_load_portfolio_validates_columns(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("ticker,price\nX-01,100\n")
    with pytest.raises(ValueError, match="missing columns"):
        load_portfolio(bad)


def test_demo_data_loads_and_compares():
    current = load_portfolio(DATA_DIR / "bonds_portfolio.csv")
    previous = load_portfolio(DATA_DIR / "bonds_portfolio_prev_week.csv")
    result = build_portfolio_analytics(current, previous)
    assert len(result.bonds) == 18
    assert result.significant_count > 0
