"""Tests for MOEX data mapping (no network calls)."""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from moex import _row_from_snapshot, snapshot_asof


def hist_row(tradedate, close=100.0, boardid="TQCB"):
    return {
        "boardid": boardid, "tradedate": tradedate, "shortname": "Тест-01",
        "close": close, "yieldclose": 12.5, "duration": 730,
        "matdate": "2028-01-01", "couponpercent": 11.0,
    }


def test_snapshot_asof_picks_last_trading_day_before_date():
    history = [hist_row("2026-07-01"), hist_row("2026-07-03"),
               hist_row("2026-07-08")]
    snap = snapshot_asof(history, dt.date(2026, 7, 7))
    assert snap["tradedate"] == "2026-07-03"


def test_snapshot_asof_exact_date_and_missing():
    history = [hist_row("2026-07-01")]
    assert snapshot_asof(history, dt.date(2026, 7, 1))["tradedate"] == "2026-07-01"
    assert snapshot_asof(history, dt.date(2026, 6, 30)) is None


def test_row_mapping_duration_in_years_and_listing_level():
    row = _row_from_snapshot(hist_row("2026-07-08"),
                             {"name": "Тестовый выпуск 01", "listlevel": 2})
    assert row["duration"] == 2.0
    assert row["rating"] == "Листинг 2"
    assert row["ticker"] == "Тест-01"
    assert row["issuer"] == "Тестовый выпуск 01"
    assert row["price"] == 100.0


def test_row_mapping_without_listing_level():
    row = _row_from_snapshot(hist_row("2026-07-08"),
                             {"name": "X", "listlevel": None})
    assert row["rating"] == "—"
