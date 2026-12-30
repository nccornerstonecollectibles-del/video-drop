"""Download TCGplayer prices from tcgcsv.com (free daily mirror, updated ~20:00 UTC).

House rules of that site, followed here: one sync a day, a named User-Agent, a pause between
requests, archives downloaded once, and stop at once on HTTP 429.
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path
import time

import pandas as pd
import requests

from . import products as unopened
from .common import CFG, DATA, HISTORY, WATCH, load_history, save_history

BASE = "https://tcgcsv.com"
S = requests.Session()
S.headers["User-Agent"] = "CardScout/0.1.0"
COLS = ["gid", "pid", "sub", "low", "mid", "mkt"]


def get(path, pause=0.25):
    r = S.get(BASE + path, timeout=120)
    time.sleep(pause)
    if r.status_code == 429:
        raise SystemExit("tcgcsv.com throttled us (HTTP 429). Wait at least 10 minutes, then rerun.")
    r.raise_for_status()
    return r


def species(name):
    """First watched Pokemon named on the card, or None. 'Mew' does not match 'Mewtwo'."""
    name = re.split(r" - |\(|\[", name)[0]  # drop notes such as '(Detective Pikachu Stamp)'
    hits = [(m.start(), w) for w in WATCH if (m := re.search(rf"\b{re.escape(w)}\b", name, re.I))]
    return min(hits)[1] if hits else None


def sealed(products):
    """Rows that are unopened boxes and bundles, without cases or code cards."""
    n = products.name
    return (products.num.isna() & n.str.contains("Booster Box|Elite Trainer Box|Booster Bundle|Premium Collection")
            & ~n.str.contains("Case|Code Card"))


def is_card(products):
    """Rows that are single cards of a normal size, any Pokemon or trainer."""
    return products.num.notna() & ~products["set"].isin(CFG["screen"]["skip_sets"])


def price_rows(gid, results):
    return [(gid, q["productId"], q["subTypeName"], q["lowPrice"], q["midPrice"], q["marketPrice"]) for q in results]


def product_rows(group, results):
    out = []
    for p in results:
        e = {x["name"]: x["value"] for x in p["extendedData"]}
        out.append(dict(pid=p["productId"], name=p["name"], gid=group["groupId"], set=group["name"],
                        pub=group["publishedOn"][:10], num=e.get("Number"), rarity=e.get("Rarity"),
                        hp=e.get("HP"), url=p["url"], img=p["imageUrl"]))
    return out


def add_to_history(day, prices, products):
    """Add one day of prices to the history kept in git: sealed products, and cards that are or once were worth selling."""
    x = prices[prices.mkt.notna()]
    known = pd.MultiIndex.from_arrays([[], []])
    if any(HISTORY.glob("*.parquet")):
        known = pd.MultiIndex.from_frame(load_history()[["pid", "sub"]].drop_duplicates())
    card = x.pid.isin(products.loc[is_card(products), "pid"])
    keep = card & (x.mkt.ge(CFG["screen"]["min_price"]) | pd.MultiIndex.from_frame(x[["pid", "sub"]]).isin(known))
    new = x.loc[keep | x.pid.isin(products.loc[sealed(products) | unopened.kind(products).notna(), "pid"]), ["pid", "sub", "low", "mkt"]].assign(day=str(day))
    save_history(new)


def daily():
    DATA.mkdir(exist_ok=True)
    stamp = get("/last-updated.txt").text.strip()
    mark = DATA / "last-updated.txt"
    if mark.exists() and mark.read_text() == stamp:
        return f"Already current ({stamp})."
    groups = get("/tcgplayer/3/groups").json()["results"]
    prods, prices = [], []
    for g in groups:
        try:
            prods += product_rows(g, get(f"/tcgplayer/3/{g['groupId']}/products").json()["results"])
            prices += price_rows(g["groupId"], get(f"/tcgplayer/3/{g['groupId']}/prices").json()["results"])
        except requests.HTTPError as e:
            if e.response.status_code not in (403, 404):  # empty groups have no file
                raise
    P = pd.DataFrame(prods).drop_duplicates("pid")
    X = pd.DataFrame(prices, columns=COLS)
    P.to_parquet(DATA / "products.parquet", index=False)
    X.to_parquet(DATA / "prices.parquet", index=False)
    add_to_history(stamp[:10], X, P)
    mark.write_text(stamp)
    return f"Synced {len(P):,} products and {len(X):,} prices for {stamp}."


def missing_mondays():
    """Mondays not saved yet, newest first, back to the start of the archive."""
    have = {d for f in HISTORY.glob("*.parquet") for d in pd.read_parquet(f, columns=["day"]).day.unique()}
    days = pd.date_range("2024-02-12", pd.Timestamp.today().normalize() - pd.Timedelta(days=2), freq="W-MON")
    return [d for d in reversed(days.strftime("%Y-%m-%d").tolist()) if d not in have]


def missing_recent():
    """Days missing from the liquidity window, newest first. These matter more than older Mondays."""
    have = {d for f in HISTORY.glob("*.parquet") for d in pd.read_parquet(f, columns=["day"]).day.unique()}
    end = pd.Timestamp(max(have))
    days = pd.date_range(end - pd.Timedelta(days=CFG["liquidity"]["window_days"]), end).strftime("%Y-%m-%d")
    return [d for d in reversed(days) if d not in have]


def backfill(days):
    """Fetch missing past days from the archive. Needs `7z`. ~4 MB each, and the site throttles bulk pulls."""
    P = pd.read_parquet(DATA / "products.parquet")
    have = {d for f in HISTORY.glob("*.parquet") for d in pd.read_parquet(f, columns=["day"]).day.unique()}
    for d in sorted(set(map(str, days)) - have, reverse=True):
        with tempfile.TemporaryDirectory() as t:
            r = get(f"/archive/tcgplayer/prices-{d}.ppmd.7z", pause=10)
            open(f"{t}/a.7z", "wb").write(r.content)
            subprocess.run(["7z", "x", "-y", f"-o{t}", f"{t}/a.7z", f"{d}/3/*"], check=True, capture_output=True)
            rows = []
            for p in Path(t, d, "3").iterdir():
                rows += price_rows(int(p.name), json.loads((p / "prices").read_text())["results"])
        add_to_history(d, pd.DataFrame(rows, columns=COLS), P)
        print("added", d, flush=True)
