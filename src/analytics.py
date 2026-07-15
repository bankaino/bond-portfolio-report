"""Portfolio analytics: week-over-week changes and aggregate metrics.

The output of build_portfolio_analytics() is a plain dict of pre-computed
numbers. It is what gets passed to the LLM later — the model summarizes
ready-made figures and never computes (or invents) them itself.
"""

from dataclasses import dataclass, field

import pandas as pd

from config import SIGNIFICANT_MOVE_PCT

TOP_MOVERS_COUNT = 3


@dataclass
class PortfolioAnalytics:
    """Aggregated weekly metrics plus the per-bond comparison table."""

    avg_ytm: float
    avg_ytm_prev: float
    avg_duration: float
    significant_count: int
    top_gainers: list[dict] = field(default_factory=list)
    top_losers: list[dict] = field(default_factory=list)
    bonds: pd.DataFrame | None = None

    @property
    def avg_ytm_change_pp(self) -> float:
        return round(self.avg_ytm - self.avg_ytm_prev, 2)

    def to_prompt_dict(self) -> dict:
        """Compact dict with aggregates only — this is the LLM input."""
        return {
            "portfolio_avg_ytm_pct": self.avg_ytm,
            "portfolio_avg_ytm_prev_week_pct": self.avg_ytm_prev,
            "portfolio_avg_ytm_change_pp": self.avg_ytm_change_pp,
            "portfolio_avg_duration_years": self.avg_duration,
            "bonds_total": 0 if self.bonds is None else len(self.bonds),
            "bonds_with_significant_move": self.significant_count,
            "significant_move_threshold_pct": SIGNIFICANT_MOVE_PCT,
            "top_gainers": self.top_gainers,
            "top_losers": self.top_losers,
        }


def load_portfolio(path) -> pd.DataFrame:
    df = pd.read_csv(path)
    required = {"ticker", "issuer", "ytm", "duration", "price", "rating"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)}")
    return df


def compare_weeks(current: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    """Per-bond week-over-week table: price change %, YTM change, significance flag."""
    merged = current.merge(
        previous[["ticker", "price", "ytm"]],
        on="ticker",
        suffixes=("", "_prev"),
        validate="one_to_one",
    )
    merged["price_change_pct"] = (
        (merged["price"] - merged["price_prev"]) / merged["price_prev"] * 100
    ).round(2)
    merged["ytm_change_pp"] = (merged["ytm"] - merged["ytm_prev"]).round(2)
    merged["is_significant"] = merged["price_change_pct"].abs() > SIGNIFICANT_MOVE_PCT
    return merged


def _movers_to_records(df: pd.DataFrame) -> list[dict]:
    cols = ["ticker", "issuer", "price_change_pct", "ytm_change_pp", "rating"]
    return df[cols].to_dict(orient="records")


def build_portfolio_analytics(
    current: pd.DataFrame, previous: pd.DataFrame
) -> PortfolioAnalytics:
    bonds = compare_weeks(current, previous)

    gainers = bonds[bonds["price_change_pct"] > 0].nlargest(
        TOP_MOVERS_COUNT, "price_change_pct"
    )
    losers = bonds[bonds["price_change_pct"] < 0].nsmallest(
        TOP_MOVERS_COUNT, "price_change_pct"
    )

    return PortfolioAnalytics(
        avg_ytm=round(bonds["ytm"].mean(), 2),
        avg_ytm_prev=round(bonds["ytm_prev"].mean(), 2),
        avg_duration=round(bonds["duration"].mean(), 2),
        significant_count=int(bonds["is_significant"].sum()),
        top_gainers=_movers_to_records(gainers),
        top_losers=_movers_to_records(losers),
        bonds=bonds,
    )
