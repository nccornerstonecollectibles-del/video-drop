"""Bring in data from accounts you own: PriceCharting CSV, eBay sold exports, eBay's official API."""
import os
import re

import pandas as pd
import requests

from .common import DATA


def money(s):
    return pd.to_numeric(s.astype(str).str.replace(r"[^0-9.]", "", regex=True), errors="coerce")


def pricecharting(path):
    """Load the CSV from PriceCharting's paid plan. Adds yearly units sold and graded prices."""
    d = pd.read_csv(path, dtype=str)
    d.columns = [c.strip().lower() for c in d.columns]
    if "tcg-id" not in d or "sales-volume" not in d:
        raise ValueError(f"Expected 'tcg-id' and 'sales-volume' columns, found {list(d.columns)}")
    names = {"loose-price": "pc_raw", "graded-price": "pc_grade9", "manual-only-price": "pc_psa10"}
    out = pd.DataFrame({"pid": pd.to_numeric(d["tcg-id"], errors="coerce"), "yearly_sales": money(d["sales-volume"])})
    for k, v in names.items():
        if k in d:
            out[v] = money(d[k])
    out = out.dropna(subset=["pid"]).astype({"pid": int}).drop_duplicates("pid")
    out.to_parquet(DATA / "pricecharting.parquet", index=False)
    return len(out)


def sold_summary(path):
    """Median and count of sold prices from any CSV with title and price columns (for example Terapeak)."""
    d = pd.read_csv(path, dtype=str)
    col = lambda pat: next((c for c in d.columns if re.search(pat, c, re.I)), None)
    t, p = col("title|item"), col("sold.*price|price|total")
    if not t or not p:
        raise ValueError(f"Need a title column and a price column, found {list(d.columns)}")
    d = d.assign(price=money(d[p])).dropna(subset=["price"])
    bad = d[t].str.contains(r"\b(?:lot|proxy|custom|digital|choose|pick|repack|jumbo)\b", case=False, na=True)
    graded = d[t].str.contains(r"\b(?:psa|bgs|cgc|sgc|tag)\s*\d", case=False, na=False)
    d = d[~bad].assign(kind=graded[~bad].map({True: "graded", False: "raw"}))
    return d.groupby("kind").price.describe(percentiles=[.25, .5, .75])[["count", "25%", "50%", "75%"]]


def ebay_active(query, max_price):
    """Live eBay listings through the official Browse API. Needs free developer keys in the environment."""
    cid, sec = os.environ.get("EBAY_CLIENT_ID"), os.environ.get("EBAY_CLIENT_SECRET")
    if not cid or not sec:
        raise SystemExit("Set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET (free at developer.ebay.com).")
    tok = requests.post("https://api.ebay.com/identity/v1/oauth2/token", auth=(cid, sec), timeout=30,
                        data={"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"})
    tok.raise_for_status()
    r = requests.get("https://api.ebay.com/buy/browse/v1/item_summary/search", timeout=30,
                     headers={"Authorization": f"Bearer {tok.json()['access_token']}"},
                     params={"q": query, "limit": 50, "sort": "newlyListed",
                             "filter": f"price:[..{max_price}],priceCurrency:USD,buyingOptions:{{FIXED_PRICE|BEST_OFFER}}"})
    r.raise_for_status()
    return [dict(title=x["title"], price=float(x["price"]["value"]), url=x["itemWebUrl"])
            for x in r.json().get("itemSummaries", []) if "price" in x]
