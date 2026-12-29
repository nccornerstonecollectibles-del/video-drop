"""Rank today's cards using only signals that held up in the backtest."""
import json

import numpy as np
import pandas as pd

from . import backtest as bt
from .common import CFG, DATA, sale_net
from .sync import species

# liq is a pass/fail screen, not a ranking signal: the busiest cards have tended to rise less.
SIGNALS = ["price", "mom4", "mom13", "mom26", "off_high", "vol", "floor", "age_days"]


def weights(ics):
    """Mean rank correlation, kept only where both halves agree in sign and it is not trivial."""
    h = len(ics) // 2
    a, b, m = ics.iloc[:h].mean(), ics.iloc[h:].mean(), ics.mean()
    return m.where((np.sign(a) == np.sign(b)) & (m.abs() >= 0.03), 0.0)


def combine(f, w):
    return ((f[w.index].rank(pct=True) - 0.5) * w).sum(axis=1)


def walk_forward(s, ics):
    """At each date, weight signals using only outcomes already known by then, then test on that date."""
    rows = []
    for d in ics.index:
        known = ics[ics.index <= d - pd.Timedelta(weeks=bt.HOLD)]
        if len(known) < 3:
            continue
        w = weights(known)
        if not w.any():
            continue
        g = s[s.date == d]
        top = g[combine(g, w).rank(pct=True) > 0.8]
        rows.append(dict(date=str(d.date()), cards=len(g), top_median=top.fwd.median(), all_median=g.fwd.median(),
                         top_rose=(top.fwd > 0).mean(), all_rose=(g.fwd > 0).mean(),
                         top_beat_fees=(top.net > 0).mean(), top_beat_fees_at_70=(top.net + 1 > CFG["deal"]["target_pct"]).mean(),
                         all_beat_fees=(g.net > 0).mean(),
                         top_net=top.net.median(), all_net=g.net.median()))
    return pd.DataFrame(rows)


def daily_liquidity(panel):
    """Share of the last ~90 days on which market price moved. It only moves when copies sell."""
    p = panel.assign(day=pd.to_datetime(panel.day))
    p = p[p.day >= p.day.max() - pd.Timedelta(days=90)].sort_values(["pid", "sub", "day"])
    ch = p.groupby(["pid", "sub"]).mkt.diff()
    p = p.assign(moved=(ch.abs() > 0).where(ch.notna()))
    return p.groupby(["pid", "sub"]).moved.agg(lambda x: x.astype(float).mean())


def breakeven(price):
    """Rise needed for a card bought at full market price to pay back after selling costs."""
    lo, hi = price, price * 5 + 50
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sale_net(mid) < price else (lo, mid)
    return hi / price - 1


def rank(save=True):
    P = pd.read_parquet(DATA / "products.parquet").set_index("pid")
    panel = pd.read_parquet(DATA / "panel.parquet")
    mk, lo = bt.weekly(panel)
    s = bt.samples(mk, lo, P["pub"])
    table, ics = bt.ic_table(s, SIGNALS)
    w = weights(ics)
    f = bt.features(mk, lo, len(mk) - 1, P["pub"])
    f["liq_daily"] = daily_liquidity(panel).reindex(f.index)
    f["low"] = lo.iloc[-1]
    ok = bt.screen(f)
    ok = ok[ok.liq_daily >= CFG["screen"]["min_days_traded"]].copy()
    pc = DATA / "pricecharting.parquet"
    if pc.exists():
        ok = ok.join(pd.read_parquet(pc).set_index("pid"), on="pid")
    ok["score"] = (combine(ok, w).rank(pct=True) * 100).round(1)
    ok = ok.reset_index().join(P[["name", "set", "num", "rarity", "url"]], on="pid")
    ok["pokemon"] = ok.name.map(species)
    ok["breakeven"] = ok.price.map(breakeven)
    ok["pay_up_to"] = ok.price.map(lambda x: max(0, min(x * CFG["deal"]["max_pct"], sale_net(x) - 1)))
    ok = ok.sort_values("score", ascending=False)
    if save:
        ok.to_csv(DATA / "picks.csv", index=False)
        wf = walk_forward(s, ics)
        (DATA / "evidence.json").write_text(json.dumps(dict(
            as_of=str(mk.index[-1].date()), history_from=str(mk.index[0].date()), weights=w.round(4).to_dict(),
            signals=table.round(4).reset_index(names="signal").to_dict("records"),
            walk_forward=wf.round(4).to_dict("records")), indent=1))
    return ok


def table(r, top=25, per_pokemon=3):
    r = r[r.groupby("pokemon").cumcount() < per_pokemon].head(top)
    out = pd.DataFrame({
        "score": r.score, "card": r.name.str.slice(0, 38), "set": r.set.str.slice(0, 28), "print": r["sub"].str.slice(0, 8),
        "market": r.price.map("${:.2f}".format), "3mo": (np.exp(r.mom13) - 1).map("{:+.0%}".format),
        "vs high": (np.exp(r.off_high) - 1).map("{:+.0%}".format), "sales signal": r.liq_daily.map("{:.0%}".format),
        "pay up to": r.pay_up_to.map("${:.2f}".format)})
    if "yearly_sales" in r:
        out["sold/yr"] = r.yearly_sales
    return out.to_string(index=False)
