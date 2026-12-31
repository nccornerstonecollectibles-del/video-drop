"""Cost of a master set (one of every card in every version TCGplayer lists) for sets from the last ten years, over time.

The main history leaves out cheap cards, so this keeps one full snapshot of card prices a month in data/months.
"""
import pandas as pd

from .common import DATA
from .packs import era, parents

MONTHS = DATA / "months"
SETTLE = pd.Timedelta(days=60)  # prices in the first weeks after release are not a fair starting point
MIN_MATCH = .9                  # share of today's versions that must have a price on the older day


def versions(P, day):
    """pid -> set for cards that belong to a master set released in the ten years before `day`."""
    from .packs import LOG
    opened = set(pd.read_csv(LOG, usecols=["set"]).set)
    c = P[P.num.notna() & (P.rarity != "RGB Rare")]
    home = c.set.map(parents(c.set.unique(), opened))
    pub = home.map(P.groupby("set")["pub"].min())
    start = str((pd.Timestamp(day) - pd.DateOffset(years=10)).date())
    ok = home.isin(opened) & (pub >= start) & (pub <= day)
    return pd.Series(home[ok].values, c.pid[ok])


def save_month(X, P, day):
    """Keep the first run of each month."""
    MONTHS.mkdir(exist_ok=True)
    if any(f.stem[:7] == day[:7] for f in MONTHS.glob("*.parquet")):
        return
    x = X[X.mkt.notna() & X.pid.isin(versions(P, day).index)][["pid", "sub", "mkt"]]
    x.sort_values(["pid", "sub"]).to_parquet(MONTHS / f"{day}.parquet", index=False, compression="zstd")


def value(now, then):
    """Change between two days over the versions priced on both, or None if too few were."""
    m = pd.concat([now, then], axis=1, keys=["now", "then"]).dropna()
    return m.now.sum() / m.then.sum() - 1 if len(m) and len(m) >= MIN_MATCH * len(now) else None


def tables(P, X, months, day):
    """`months` maps day -> prices. Returns (one row per set, one row per set and month)."""
    home, pub = versions(P, day), P.groupby("set")["pub"].min()
    name = P.set_index("pid").name
    idx = lambda x: x[x.mkt.notna() & x.pid.isin(home.index)].drop_duplicates(["pid", "sub"]).set_index(["pid", "sub"]).mkt
    split = lambda s: dict(list(s.groupby(s.index.get_level_values(0).map(home))))
    today, past = split(idx(X)), {d: split(idx(m)) for d, m in sorted(months.items()) if d < day}
    rows, line = [], []
    for s, now in today.items():
        total, chg = now.sum(), {}
        for d, m in past.items():
            if s in m and pd.Timestamp(d) - pd.Timestamp(pub[s]) >= SETTLE and (c := value(now, m[s])) is not None:
                chg[d] = c
                line.append(dict(set=s, day=d, value=total / (1 + c)))
        line.append(dict(set=s, day=day, value=total))

        def near(back):
            want = pd.Timestamp(day) - pd.Timedelta(days=back)
            d = min(chg, key=lambda d: abs(pd.Timestamp(d) - want), default=None)
            return chg[d] if d and abs(pd.Timestamp(d) - want) <= pd.Timedelta(days=20) else None
        first = min(chg, default=None)
        rows.append(dict(set=s, released=pub[s], era=era(pub[s]), versions=len(now), value=total, chg_3m=near(91), chg_12m=near(364),
                         chg_all=chg.get(first), since=first, top_card=name[now.idxmax()[0]], top_price=now.max(), top_share=now.max() / total))
    return pd.DataFrame(rows).sort_values("value", ascending=False), pd.DataFrame(line)


def today():
    day = (DATA / "last-updated.txt").read_text()[:10]
    P, X = pd.read_parquet(DATA / "products.parquet"), pd.read_parquet(DATA / "prices.parquet")
    save_month(X, P, day)
    return tables(P, X, {f.stem: pd.read_parquet(f) for f in MONTHS.glob("*.parquet")}, day)


def lines(r):
    """Report section: how master sets moved."""
    p = lambda v: "n/a" if pd.isna(v) else f"{v:+.0%}"
    q = r.dropna(subset=["chg_3m"]).sort_values("chg_3m", ascending=False)
    o = ["", "## Master sets, last ten years", f"Typical change: {p(r.chg_3m.median())} in 3 months, {p(r.chg_12m.median())} in 12 months.", "",
         "| Set | Cost now | 3 months | 12 months |", "|---|---|---|---|"]
    return o + [f"| {x.set} | ${x.value:,.0f} | {p(x.chg_3m)} | {p(x.chg_12m)} |" for x in pd.concat([q.head(3), q.tail(3)]).drop_duplicates("set").itertuples()]
