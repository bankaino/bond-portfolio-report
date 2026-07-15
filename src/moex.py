"""MOEX ISS API client: bond search and portfolio snapshots.

ISS (iss.moex.com) is free and needs no API key. Prices are daily closes,
which is exactly what a week-over-week report needs. Agency credit ratings
are not available for free, so the `rating` column carries the MOEX listing
level instead ("Листинг 1..3").
"""

import datetime as dt
import threading
import time

import pandas as pd
import requests

ISS = "https://iss.moex.com/iss"
TIMEOUT = 20
# extra look-back so an illiquid bond still finds a traded day near the boundary
HISTORY_BUFFER_DAYS = 14
BOARD_CACHE_TTL_S = 3600

_board_cache: dict = {"ts": 0.0, "by_secid": {}}

# requests.Session is not thread-safe; the web server calls this module from
# several worker threads at once, so each thread gets its own session
_local = threading.local()


def _get(path: str, **params) -> dict:
    session = getattr(_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers["User-Agent"] = "bond-portfolio-report (pet project)"
        _local.session = session
    params["iss.meta"] = "off"
    response = session.get(f"{ISS}{path}.json", params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def _rows(block: dict) -> list[dict]:
    cols = [c.lower() for c in block["columns"]]
    return [dict(zip(cols, row)) for row in block["data"]]


def _board_snapshot() -> dict:
    """secid -> latest board row (maturity, coupon, price) for the whole bond
    market; one bulk request, cached for an hour. Lets search results show
    enough details to tell one issue of the same issuer from another."""
    if time.time() - _board_cache["ts"] > BOARD_CACHE_TTL_S:
        data = _get(
            "/engines/stock/markets/bonds/securities",
            **{"iss.only": "securities",
               "securities.columns": "SECID,BOARDID,MATDATE,COUPONPERCENT,"
                                     "PREVPRICE,LISTLEVEL"},
        )
        by_secid: dict = {}
        for r in _rows(data["securities"]):
            if r["secid"] not in by_secid or r["boardid"].startswith("TQ"):
                by_secid[r["secid"]] = r
        _board_cache.update(ts=time.time(), by_secid=by_secid)
    return _board_cache["by_secid"]


def search_bonds(query: str, limit: int = 10) -> list[dict]:
    """Search traded bonds by name/ISIN, with issue details for disambiguation."""
    data = _get("/securities", q=query,
                **{"securities.columns":
                   "secid,shortname,name,group,is_traded,emitent_title"})
    board = _board_snapshot()
    found = []
    for r in _rows(data["securities"]):
        if r["group"] != "stock_bonds" or not r["is_traded"]:
            continue
        snap = board.get(r["secid"], {})
        found.append({
            "secid": r["secid"],
            "shortname": r["shortname"],
            "name": r["name"],
            "issuer": r.get("emitent_title") or r["name"],
            "matdate": snap.get("matdate"),
            "coupon": snap.get("couponpercent"),
            "price": snap.get("prevprice"),
            "listlevel": snap.get("listlevel"),
        })
    return found[:limit]


def bond_details(secid: str) -> dict:
    """Static bond attributes (full name, listing level) from the description card."""
    data = _get(f"/securities/{secid}", **{"iss.only": "description"})
    desc = {r["name"]: r["value"] for r in _rows(data["description"])}
    return {
        "secid": secid,
        "name": desc.get("NAME", secid),
        "shortname": desc.get("SHORTNAME", secid),
        "listlevel": desc.get("LISTLEVEL"),
    }


def fetch_history(secid: str, date_from: dt.date, date_till: dt.date) -> list[dict]:
    """Daily trading history rows on main T+ boards, oldest first."""
    rows, start = [], 0
    while True:
        data = _get(
            f"/history/engines/stock/markets/bonds/securities/{secid}",
            **{"from": date_from.isoformat(), "till": date_till.isoformat(),
               "start": start,
               "history.columns": "BOARDID,TRADEDATE,SHORTNAME,CLOSE,"
                                  "YIELDCLOSE,DURATION,MATDATE,COUPONPERCENT"},
        )
        page = _rows(data["history"])
        rows += page
        if len(page) < 100:
            break
        start += 100
    return [r for r in rows
            if r["boardid"].startswith("TQ") and r["close"] is not None]


def snapshot_asof(history: list[dict], asof: dt.date) -> dict | None:
    """Last traded day on or before the date."""
    candidates = [r for r in history
                  if dt.date.fromisoformat(r["tradedate"]) <= asof]
    return max(candidates, key=lambda r: r["tradedate"]) if candidates else None


def _row_from_snapshot(snap: dict, details: dict) -> dict:
    level = details.get("listlevel")
    return {
        "ticker": snap["shortname"],
        "issuer": details["name"],
        "coupon_rate": snap["couponpercent"],
        "maturity_date": snap["matdate"],
        "ytm": snap["yieldclose"],
        "duration": round((snap["duration"] or 0) / 365, 2),
        "price": snap["close"],
        "rating": f"Листинг {level}" if level else "—",
        "trade_date": snap["tradedate"],
    }


def load_moex_portfolio(
    secids: list[str], date_from: dt.date, date_till: dt.date
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Two portfolio snapshots (at date_till and at date_from) in the same
    format as the demo CSV files, ready for analytics.compare_weeks().

    Returns (current, previous, skipped) where skipped lists bonds that had
    no trades or no yield data around the requested dates.
    """
    current_rows, previous_rows, skipped = [], [], []

    for secid in secids:
        details = bond_details(secid)
        history = fetch_history(
            secid,
            date_from - dt.timedelta(days=HISTORY_BUFFER_DAYS),
            date_till,
        )
        cur = snapshot_asof(history, date_till)
        prev = snapshot_asof(history, date_from)
        if not cur or not prev or cur["tradedate"] == prev["tradedate"]:
            skipped.append(details["shortname"])
            continue
        if cur["yieldclose"] is None or prev["yieldclose"] is None:
            skipped.append(details["shortname"])
            continue
        current_rows.append(_row_from_snapshot(cur, details))
        previous_rows.append(_row_from_snapshot(prev, details))

    return pd.DataFrame(current_rows), pd.DataFrame(previous_rows), skipped
