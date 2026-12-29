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

from .common import DATA, WATCH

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


def add_to_panel(day, prices, products):
    """Append one day of watched-card prices to the history file kept in git."""
    ids = set(products.loc[products.hp.notna() & products.name.map(species).notna(), "pid"])
    new = prices.loc[prices.pid.isin(ids) & prices.mkt.notna(), ["pid", "sub", "low", "mkt"]].assign(day=str(day))
    f = DATA / "panel.parquet"
    if f.exists():
        old = pd.read_parquet(f)
        new = pd.concat([old[old.day != str(day)], new])
    new.sort_values(["pid", "sub", "day"]).to_parquet(f, index=False, compression="zstd")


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
    add_to_panel(stamp[:10], X, P)
    mark.write_text(stamp)
    return f"Synced {len(P):,} products and {len(X):,} prices for {stamp}."


def backfill(days):
    """Fetch missing past days from the archive. Needs `7z`. ~4 MB per day; run rarely."""
    P = pd.read_parquet(DATA / "products.parquet")
    f = DATA / "panel.parquet"
    have = set(pd.read_parquet(f, columns=["day"]).day) if f.exists() else set()
    for d in sorted(set(map(str, days)) - have):
        with tempfile.TemporaryDirectory() as t:
            r = get(f"/archive/tcgplayer/prices-{d}.ppmd.7z", pause=3)
            open(f"{t}/a.7z", "wb").write(r.content)
            subprocess.run(["7z", "x", "-y", f"-o{t}", f"{t}/a.7z", f"{d}/3/*"], check=True, capture_output=True)
            rows = []
            for p in Path(t, d, "3").iterdir():
                rows += price_rows(int(p.name), json.loads((p / "prices").read_text())["results"])
        add_to_panel(d, pd.DataFrame(rows, columns=COLS), P)
        print("added", d, flush=True)
