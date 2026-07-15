"""Generate a fictional bond portfolio for the demo.

Produces two CSV snapshots of the same portfolio one week apart:
data/bonds_portfolio_prev_week.csv and data/bonds_portfolio.csv.

All issuers, tickers and figures are made up. The generator is seeded,
so the output is reproducible. Uses only the standard library.
"""

import csv
import random
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

FIELDS = [
    "ticker",
    "issuer",
    "coupon_rate",
    "maturity_date",
    "ytm",
    "duration",
    "price",
    "rating",
    "week_price_change_pct",
]

# ticker, issuer, coupon %, maturity, rating — fictional companies only
BONDS = [
    ("NWL-B03", "Nordwind Logistics", 11.2, "2027-09-14", "A"),
    ("KVE-B01", "Kvantum Energo", 9.8, "2028-03-22", "AA-"),
    ("SMT-B02", "Sibir Metall Trade", 13.5, "2026-12-05", "BBB"),
    ("ARK-B05", "Arktika Shipping", 14.1, "2027-05-30", "BB+"),
    ("BLT-B01", "Baltic Retail Group", 12.4, "2026-08-19", "BBB-"),
    ("VST-B04", "Vostok Telecom", 10.3, "2029-01-15", "A+"),
    ("URL-B02", "Uralsk Chemicals", 12.9, "2027-11-08", "BBB"),
    ("GRD-B01", "Gradstroy Development", 15.2, "2026-10-27", "BB"),
    ("PLM-B03", "Polymer Plastics", 11.7, "2028-06-11", "A-"),
    ("AGH-B02", "AgroHolding Yug", 13.0, "2027-04-03", "BBB-"),
    ("MDS-B01", "MedServis Group", 10.9, "2028-09-25", "A"),
    ("TRN-B06", "TransNeft Logistika", 9.2, "2029-07-18", "AA"),
    ("FIN-B02", "Finansovy Alliance", 12.1, "2026-11-30", "BBB+"),
    ("STK-B01", "StankoMash Zavod", 14.6, "2027-02-14", "BB+"),
    ("ECO-B03", "EcoPack Solutions", 11.4, "2028-12-09", "A-"),
    ("ZRN-B02", "Zerno Trade House", 13.8, "2027-07-21", "BB"),
    ("ITG-B01", "IT-Grad Soft", 10.6, "2029-04-06", "A"),
    ("DVR-B04", "Dalnevostok Rybprom", 14.9, "2026-09-12", "BB-"),
]


def main() -> None:
    rng = random.Random(42)
    prev_rows, cur_rows = [], []

    for ticker, issuer, coupon, maturity, rating in BONDS:
        # previous-week state
        prev_price = round(rng.uniform(87.0, 103.0), 2)
        prev_ytm = round(coupon + rng.uniform(-1.5, 2.5), 2)
        duration = round(rng.uniform(0.8, 4.8), 2)
        prev_change = round(rng.uniform(-0.9, 0.9), 2)

        # weekly move: mostly quiet, a few notable movers
        roll = rng.random()
        if roll < 0.2:
            change = round(rng.uniform(1.6, 3.4), 2)  # strong up
        elif roll < 0.4:
            change = round(rng.uniform(-3.8, -1.6), 2)  # strong down
        else:
            change = round(rng.uniform(-1.2, 1.2), 2)  # quiet week

        price = round(prev_price * (1 + change / 100), 2)
        # price and yield move in opposite directions
        ytm = round(prev_ytm - change * rng.uniform(0.3, 0.6), 2)

        common = dict(
            ticker=ticker,
            issuer=issuer,
            coupon_rate=coupon,
            maturity_date=maturity,
            rating=rating,
            duration=duration,
        )
        prev_rows.append(
            {**common, "ytm": prev_ytm, "price": prev_price,
             "week_price_change_pct": prev_change}
        )
        cur_rows.append(
            {**common, "ytm": ytm, "price": price,
             "week_price_change_pct": change}
        )

    DATA_DIR.mkdir(exist_ok=True)
    for name, rows in [
        ("bonds_portfolio_prev_week.csv", prev_rows),
        ("bonds_portfolio.csv", cur_rows),
    ]:
        with open(DATA_DIR / name, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"wrote {DATA_DIR / name} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
