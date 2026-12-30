"""Per set: what a pack costs, what the singles are worth, and what a pack returns on average."""
import datetime as dt
import tomllib

import numpy as np
import pandas as pd

from .common import CFG, DATA, HISTORY, ROOT, sale_net

RATES = tomllib.loads((ROOT / "pull_rates.toml").read_text())
LOG = HISTORY / "sets.csv"
SKIP = "Trick or Trade|McDonald|Miscellaneous|First Partner|Promo|Detective"
LOT = "Case|Code Card|Display|Half|Retail|Set of|Art Bundle|1st Edition"


def era(date):
    """vintage, mid or modern from the set's release date. The cut-off dates are in config.toml."""
    e = CFG["eras"]
    return "vintage" if date < e["mid_from"] else "mid" if date < e["modern_from"] else "modern"


def pack_prices(m):
    """Cheapest way to buy one pack of each set: loose, or a share of a bundle (6) or booster box (36)."""
    s = m[m.num.isna() & m.mkt.notna() & ~m.name.str.contains(LOT) & ~m.set.str.contains(SKIP)]
    out = []
    for word, n, how in (("Booster Pack", 1, "loose"), ("Booster Bundle", 6, "bundle"), ("Booster Box", 36, "box")):
        x = s[s.name.str.contains(word)]
        out.append(pd.DataFrame({"set": x.set, "pack": x.mkt / n, "how": how}))
    return pd.concat(out).sort_values("pack").drop_duplicates("set").set_index("set")


def parents(sets, with_packs):
    """Galleries and vaults come out of the main set's packs, so count them there."""
    by_length = sorted(with_packs, key=len, reverse=True)
    return {s: s if s in with_packs else next((p for p in by_length if s.startswith((p + ":", p + " Trainer Gallery", p + " Classic"))), s)
            for s in sets}


def summary(P, X, today=None):
    today = today or str(dt.date.today())
    m = P.merge(X[["pid", "sub", "low", "mkt"]], on="pid")
    m = m[m["pub"] <= today]
    packs = pack_prices(m)
    c = m[m.num.notna() & m.mkt.notna() & (m.rarity != "RGB Rare")].copy()  # RGB: none found in 3,000+ opened packs
    c["set"] = c.set.map(parents(c.set.unique(), set(packs.index)))
    c = c[c.set.isin(packs.index)].sort_values("mkt").drop_duplicates("pid")  # one of each card, cheapest printing
    pub = P.groupby("set")["pub"].min()
    rows = []
    for name, g in c.groupby("set"):
        top = g.iloc[-1]
        r = dict(set=name, era=era(pub[name]), released=pub[name], pack=packs.pack[name], how=packs.how[name],
                 singles=g.mkt.sum(), cards=len(g), top_card=top["name"], top_price=top.mkt, top_share=top.mkt / g.mkt.sum(), url=top.url)
        r["packs_to_buy_set"] = r["singles"] / r["pack"]
        rates = RATES.get(name)
        if rates:
            ev = net = 0.0
            for rarity, pct in rates.items():
                h = g[g.rarity == rarity].mkt
                if isinstance(pct, bool) or not len(h):
                    continue
                ev += pct / 100 * h.where(h >= 1, 0).mean()  # cards under $1 rarely sell on their own
                net += pct / 100 * sale_net(h).clip(lower=0).mean()
            odds = rates.get(top.rarity)
            r |= dict(ev=ev, ev_net=net, back=ev / r["pack"], back_net=net / r["pack"],
                      top_one_in=100 / odds * (g.rarity == top.rarity).sum() if odds else np.nan,
                      note="undercounts" if rates.get("undercounts") else "estimated odds" if rates.get("estimated") else "")
        rows.append(r)
    return pd.DataFrame(rows).reindex(columns=["set", "era", "released", "pack", "how", "singles", "cards", "packs_to_buy_set", "ev", "ev_net",
                                               "back", "back_net", "top_card", "top_price", "top_share", "top_one_in", "note", "url"])


def log(day, s):
    """Keep one line per set per day, so pack and singles prices can be followed over time."""
    new = s[["set", "pack", "singles", "ev"]].round(2).assign(day=day)[["day", "set", "pack", "singles", "ev"]]
    if LOG.exists():
        old = pd.read_csv(LOG)
        new = pd.concat([old[old.day != day], new])
    new.sort_values(["day", "set"]).to_csv(LOG, index=False)


def with_trend(s, day):
    """Add 90-day and one-year changes from the log."""
    h = pd.read_csv(LOG)
    for label, back in (("3m", 91), ("12m", 364)):
        want = pd.Timestamp(day) - pd.Timedelta(days=back)
        gap = (pd.to_datetime(h.day) - want).abs()
        old = h[gap == gap.min()].set_index("set") if gap.min() <= pd.Timedelta(days=7) else h.iloc[:0].set_index("set")
        for col in ("pack", "singles"):
            chg = s[col] / s.set.map(old[col]) - 1
            s[f"{col}_{label}"] = chg.where(chg < 3)
    return s


def lines(s):
    """Report section: modern packs by how much of the price comes back, then set value against pack price."""
    p = lambda v: "n/a" if pd.isna(v) else f"{v:+.0%}"
    o = ["", "## Packs: what comes back on average", ("Every pack here loses money on average. " if s.back_net.max() < 1 else "") + "Return is the average resale value of the hits, before and after "
         "selling costs, as a share of the pack price.", "", "| Set | Pack | Return | After costs | Top card | Odds of it |", "|---|---|---|---|---|---|"]
    for r in s[s.ev.notna()].sort_values("back_net", ascending=False).head(8).itertuples():
        odds = "not measured" if pd.isna(r.top_one_in) else f"1 in {r.top_one_in:,.0f}"
        o.append(f"| {r.set}{' (' + r.note + ')' if r.note else ''} | ${r.pack:.2f} {r.how} | {r.back:.0%} | {r.back_net:.0%} | "
                 f"{r.top_card} ${r.top_price:,.0f} | {odds} |")
    o += ["", "## Sets by era: singles value against pack price", "The ratio is how many packs you could buy for the price of one of every card. "
          "Low means packs are dear next to the cards.", "", "| Era | Sets | Typical ratio | Packs, 12 months | Singles, 12 months |", "|---|---|---|---|---|"]
    for e in ("vintage", "mid", "modern"):
        g = s[s.era == e]
        o.append(f"| {e} | {len(g)} | {g.packs_to_buy_set.median():.1f} | {p(g.pack_12m.median())} | {p(g.singles_12m.median())} |")
    return o


def today():
    day = (DATA / "last-updated.txt").read_text()[:10]
    s = summary(pd.read_parquet(DATA / "products.parquet"), pd.read_parquet(DATA / "prices.parquet"), day)
    log(day, s)
    return with_trend(s, day)
