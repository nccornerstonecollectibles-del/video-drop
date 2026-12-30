"""Look for underpriced cards so the user does not have to. Leads only: a person checks and buys."""
import re

import pandas as pd

from . import deals, imports, liquidity
from .common import CFG, DATA, load_history, sale_net
from .sync import species

SKIP = re.compile(r"\b(lots?|bundle|proxy|custom|digital|choose|pick|repack|jumbo|japanese|jpn|korean|chinese|german|french|"
                  r"italian|spanish|portuguese|read|metal|sticker|code|playmat|sleeves?)\b", re.I)


def tcgplayer(day=None):
    """Cards whose cheapest TCGplayer listing just fell well below that card's own usual gap.

    A low price alone means little: old cards always have a worn copy for sale, so only cards whose cheapest copy normally
    sits at 70% of market or more count. The file does not say the condition.
    """
    h = load_history()
    if day:  # replay an earlier day with only what was known then
        h = h[h.day <= day].copy()
    days = sorted(h.day.unique())
    h["ratio"] = h.low / h.mkt
    now = h[h.day == days[-1]].set_index(["pid", "sub"])
    g = h[h.day.isin(days[-14:-1])].groupby(["pid", "sub"])
    recent = g.agg(usual=("ratio", "median"), was_low=("low", "median"), was_mkt=("mkt", "median"))
    P = pd.read_parquet(DATA / "products.parquet").set_index("pid")[["name", "set", "num", "url"]]
    d = now.join(recent).reset_index().join(P, on="pid")
    d["mkt"] = d[["mkt", "was_mkt"]].min(axis=1)  # one odd sale can double the market price overnight
    d["ratio"] = d.low / d.mkt
    c = CFG["deal"]
    d = d[d.mkt.ge(CFG["screen"]["min_price"]) & d.num.notna() & d.name.map(species).notna()
          & ~d.set.isin(CFG["screen"]["skip_sets"]) & d.ratio.le(c["max_pct"]) & d.ratio.le(d.usual * 0.88) & d.low.le(d.was_low * 0.88) & d.usual.ge(0.70)]
    d = liquidity.add(d, h)
    d = d[d.speed != "slow"]
    d = d.assign(profit=sale_net(d.mkt) - d.low - 1.5)  # about $1.50 postage on a small order
    return d[d.profit >= c["min_net_profit"]].sort_values("ratio"), days[-1]


def judge(x, cat):
    """Price one eBay listing. None unless it is a clear match to one raw English card."""
    if SKIP.search(x["title"]) or deals.GRADED.search(x["title"]) or x["shipping"] is None:
        return None
    rows, note = deals.match(x["title"], cat)
    if len(rows) != 1:
        return None
    ev = deals.evaluate(x["title"], cat=cat)
    if not ev["rows"] or ev["ceiling"] <= 0:
        return None
    landed = x["price"] + x["shipping"]
    out = dict(x, card=ev["rows"][0]["card"], value=ev["value"], landed=landed, share=landed / ev["value"],
               profit=ev["net_if_sold"] - landed)
    if landed <= ev["ceiling"]:
        return dict(out, action="BUY")
    offer = int(ev["target"] - x["shipping"])
    if x["best_offer"] and offer > 0 and landed <= ev["ceiling"] * 1.4:
        return dict(out, action=f"OFFER ${offer}", profit=ev["net_if_sold"] - offer - x["shipping"])
    return None


def ebay(top=60, search=None):
    """Search eBay's official API for the top ranked cards and keep the ones worth acting on."""
    search = search or imports.ebay_active
    cat, seen, found = deals.catalog(), set(), []
    for r in pd.read_csv(DATA / "picks.csv").head(top).itertuples():
        for x in search(f"{r.name.split(' - ')[0].split(' (')[0]} {r.num}", r.price * 1.1):
            if x["url"] not in seen:
                seen.add(x["url"])
                hit = judge(x, cat)
                found += [hit] if hit else []
    return sorted(found, key=lambda x: -x["profit"])


def tcg_lines(limit=10):
    from . import alerts
    d, day = tcgplayer()
    a = alerts.load()
    ids = {(r.pid, r.sub): r.id for r in a.itertuples()}
    o = [f"- [{r.name}]({r.url}), {r.set}, {r.sub}: lowest ${r.low:.2f} against ${r.mkt:.2f} market ({r.ratio:.0%}; usually {r.usual:.0%}). "
         f"About ${r.profit:.0f} profit if Near Mint, {liquidity.words(r.days_per_sale)}"
         + (f" (alert {ids[r.pid, r.sub]})" if (r.pid, r.sub) in ids else "") for r in d.head(limit).itertuples(index=False)]
    return o or ["- None today."], day
