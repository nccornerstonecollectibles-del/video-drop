"""Unopened products, one row each: what it is, what it costs, and what each pack inside costs."""
import pandas as pd

from .common import DATA, HISTORY
from .packs import era

# First match wins. Packs inside is given only where every product of that type holds the same number.
TYPES = [("Store bundle", r"Costco|Sam's Club|Walmart|Target", None),
         ("Mini or fun pack", r"Trick or Trade|Mini (?:Booster )?Pack|Sampling|3-Card|Fun Pack|POP Series|Prize Pack|McDonald|Half Booster Pack", None),
         ("Half booster box", r"Half Booster Box", 18), ("Booster box", r"Booster Box", 36), ("Booster bundle", r"Booster Bundle", 6),
         ("Pokémon Center Elite Trainer Box", r"Pok[eé]mon Center.*Elite Trainer Box", None), ("Elite Trainer Box", r"Elite Trainer Box", None),
         ("Three-pack blister", r"\b(?:3|Three)[- ]Pack.*Blister", 3), ("Two-pack blister", r"\b(?:2|Two)[- ]Pack.*Blister", 2),
         ("Single-pack blister", r"Checklane|\b(?:Single|1)[- ]?(?:Booster )?(?:Pack )?Blister", 1), ("Other blister", r"Blister", None),
         ("Sleeved booster pack", r"Sleeved Booster Pack\b", 1), ("Loose booster pack", r"Booster Pack\b", 1), ("Build & Battle", r"Build (?:&|and) Battle|Prerelease Kit", None),
         ("Ultra-Premium Collection", r"Ultra[- ]Premium", None), ("Tin", r"\bTins?\b", None),
         ("Deck", r"\bDecks?\b|Trainer Kit|Battle Academy|My First Battle|Starter Set", None),
         ("Collection or gift box", r"Collection|\bBox\b|Chest|Showcase|Calendar|Collector", None)]
ORDER = ["Booster box", "Half booster box", "Booster bundle", "Elite Trainer Box", "Pokémon Center Elite Trainer Box", "Loose booster pack",
         "Sleeved booster pack", "Three-pack blister", "Two-pack blister", "Single-pack blister", "Other blister", "Build & Battle",
         "Ultra-Premium Collection", "Collection or gift box", "Tin", "Deck", "Mini or fun pack", "Store bundle", "Other"]
MULTI = r"\bCases?$|\bCase [\[(]|Carton|Display|Art Bundle|Set of|Code Card|Bundle of|Boxes$|Collection Set"  # several units sold together
PACKS = {t: n for t, _, n in TYPES if n}
ONLY_PACKS = ["Booster box", "Half booster box", "Booster bundle", "Loose booster pack", "Sleeved booster pack"]
WHOLE = "Miscellaneous Cards & Products"


def kind(P):
    """Product type for each row, or missing for single cards, code cards and multi-unit lots."""
    out = pd.Series(None, P.index, dtype=object)
    ok = P.num.isna() & P.rarity.isna() & ~P.name.str.contains(MULTI, case=False)
    out[ok] = "Other"
    for t, pat, _ in reversed(TYPES):
        out[ok & P.name.str.contains(pat, case=False)] = t
    return out


def table(P, X, sets, day):
    """`sets` is the output of packs.summary: it supplies the average return of one pack where odds are known."""
    P = P.assign(type=kind(P))
    m = P[P.type.notna() & (P["pub"] <= day)].merge(X[["pid", "low", "mkt"]], on="pid").dropna(subset=["mkt"]).drop_duplicates("pid")
    s = sets.set_index("set")
    r = pd.DataFrame(dict(pid=m.pid, set=m.set, released=m.set.map(P.groupby("set")["pub"].min()), type=m.type, era=m["set"].map(P.groupby("set")["pub"].min()).map(era), product=m.name,
                          price=m.mkt, low=m.low, packs=m.type.map(PACKS), url=m.url))
    r["per_pack"] = r.price / r.packs
    r["back_net"] = (m.set.map(s.ev_net) / r.per_pack).where(r.type.isin(ONLY_PACKS))
    r["rank"] = r.type.map(ORDER.index)
    r.loc[r.set == WHOLE, "set"] = "Not from one set"
    return r.sort_values(["released", "set", "rank", "price"], ascending=[False, True, True, False]).reset_index(drop=True)


def with_trend(r, day):
    """Three-month and one-year price change of each product, from the saved history."""
    now = pd.Timestamp(day)
    h = pd.concat([pd.read_parquet(f, filters=[("pid", "in", r.pid.tolist())], columns=["pid", "mkt", "day"]) for f in sorted(HISTORY.glob("*.parquet"))])
    h["day"] = pd.to_datetime(h.day)
    for label, back in (("3m", 91), ("12m", 364)):
        want = now - pd.Timedelta(days=back)
        w = h[(h.day - want).abs() <= pd.Timedelta(days=7)]
        w = w.assign(gap=(w.day - want).abs()).sort_values("gap").drop_duplicates("pid").set_index("pid").mkt
        chg = r.price / r.pid.map(w) - 1
        r[f"chg_{label}"] = chg.where(chg < 3)
    return r


def today(sets):
    day = (DATA / "last-updated.txt").read_text()[:10]
    return with_trend(table(pd.read_parquet(DATA / "products.parquet"), pd.read_parquet(DATA / "prices.parquet"), sets, day), day)
