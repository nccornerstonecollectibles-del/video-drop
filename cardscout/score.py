"""Rank today's cards using only signals that held up in the backtest."""
import json

import numpy as np
import pandas as pd

from . import backtest as bt, liquidity
from .common import CFG, DATA, load_history, sale_net
from .sync import species

# liq is a pass/fail screen, not a ranking signal: the busiest cards have tended to rise less.
SIGNALS = ["price", "mom4", "mom13", "mom26", "off_high", "vol", "floor", "age_days"]


def weights(ics):
    """Mean rank correlation, kept only where both halves agree in sign and it is not trivial."""
    h = len(ics) // 2
    a, b, m = ics.iloc[:h].mean(), ics.iloc[h:].mean(), ics.mean()
    return m.where((np.sign(a) == np.sign(b)) & (m.abs() >= 0.03), 0.0)


def combine(f, w):
    """Weighted signal ranks, turned into a 0 to 1 rank among cards of similar price."""
    g = pd.cut(f.price, CFG["screen"]["ranges"] + [np.inf], right=False, labels=False)
    raw = ((f[w.index].groupby(g).rank(pct=True) - 0.5) * w).sum(axis=1)
    return raw.groupby(g).rank(pct=True)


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
        top = g[combine(g, w) > 0.8]
        rows.append(dict(date=str(d.date()), cards=len(g), top_median=top.fwd.median(), all_median=g.fwd.median(),
                         top_rose=(top.fwd > 0).mean(), all_rose=(g.fwd > 0).mean(),
                         top_beat_fees=(top.net > 0).mean(), top_beat_fees_at_70=(top.net + 1 > CFG["deal"]["target_pct"]).mean(),
                         all_beat_fees=(g.net > 0).mean(),
                         top_net=top.net.median(), all_net=g.net.median()))
    return pd.DataFrame(rows)


def breakeven(price):
    """Rise needed for a card bought at full market price to pay back after selling costs."""
    lo, hi = price, price * 5 + 50
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sale_net(mid) < price else (lo, mid)
    return hi / price - 1


def rise_needed(price, paid):
    """Rise in market price before a card bought at `paid` clears the minimum profit."""
    p = price * np.linspace(1, 5, 4001)
    ok = sale_net(p) - paid >= CFG["deal"]["min_net_profit"]
    return p[ok.argmax()] / price - 1 if ok.any() else np.nan


def budget():
    """Most to put into one buy from the starting bankroll, after the reserve."""
    return CFG["bankroll"]["start"] * (1 - CFG["bankroll"]["reserve_pct"])


def flips(f):
    """Cards worth reselling at once: paying no more than `pay_up_to` clears the minimum profit at today's price."""
    c, d = CFG["flip"], CFG["deal"]
    f = f[(f.price >= CFG["screen"]["min_price"]) & (f.age_days >= CFG["screen"]["min_set_age_days"])
          & (f.mom4 >= np.log(1 - c["max_fall_4w"]))].copy()
    safe = f[["price", "usual"]].min(axis=1)  # a sudden jump is often one odd sale, so do not count on it
    f["pay_up_to"] = np.minimum(safe * d["max_pct"], sale_net(safe) - d["min_net_profit"])
    f["profit"] = sale_net(safe) - f.pay_up_to
    f = liquidity.add(f[f.pay_up_to >= f.price * c["min_buy_pct"]])
    f = f[f.speed.isin(["fast", "steady"])].copy()
    f["over"] = f.pay_up_to > budget()  # cards the cash cannot cover go last
    return f.sort_values(["over", "speed", "profit"], ascending=[True, True, False]).drop(columns="over")


def rank(save=True):
    P = pd.read_parquet(DATA / "products.parquet").set_index("pid")
    panel = load_history()
    mk, lo = bt.weekly(panel)
    s = bt.samples(mk, lo, P["pub"])
    watched = s.index.get_level_values(0).map(P.name.map(species).notna())
    table, ics = bt.ic_table(s[watched & s.price.between(*CFG["screen"]["learn_from"])], SIGNALS)
    w = weights(ics)
    mk, lo = bt.weekly(panel, latest=True)
    f = bt.features(mk, lo, len(mk) - 1, P["pub"])
    f["low"] = lo.iloc[-1]
    ok = liquidity.add(bt.screen(f))
    ok = ok[ok.speed != "slow"].copy()  # not part of the backtest: daily prices do not go back far enough
    ok["score"] = (combine(ok, w) * 100).round(1)
    ok = ok.reset_index().join(P[["name", "set", "num", "rarity", "url"]], on="pid")
    ok["pokemon"] = ok.name.map(species)
    ok["breakeven"] = ok.price.map(breakeven)
    ok["pay_up_to"] = ok[["price", "usual"]].min(axis=1).map(lambda x: max(0, min(x * CFG["deal"]["max_pct"], sale_net(x) - 1)))
    ok["profit"] = sale_net(ok.price) - ok.pay_up_to
    ok["rise_needed"] = [rise_needed(p, b) for p, b in zip(ok.price, ok.pay_up_to)]
    fl = flips(f).reset_index().join(P[["name", "set", "num", "rarity", "url"]], on="pid")
    fl["pokemon"], fl["list"] = fl.name.map(species), "flip"
    both = set(zip(fl.pid, fl["sub"]))
    ok["list"] = "hold"
    ok = ok[[k not in both for k in zip(ok.pid, ok["sub"])]].sort_values("score", ascending=False)
    ok = pd.concat([fl, ok], ignore_index=True)
    if save:
        ok.to_csv(DATA / "picks.csv", index=False)
        wf = walk_forward(s, ics)
        (DATA / "evidence.json").write_text(json.dumps(dict(
            as_of=str(mk.index[-1].date()), history_from=str(mk.index[0].date()), weights=w.round(4).to_dict(),
            signals=table.round(4).reset_index(names="signal").to_dict("records"),
            walk_forward=wf.round(4).to_dict("records")), indent=1))
    return ok


def table(r, top=25, per_pokemon=3, which="hold"):
    r = r[r["list"] == which]
    r = r[r.groupby("pokemon").cumcount() < per_pokemon].head(top)
    out = pd.DataFrame({
        "score": r.score if which == "hold" else r.profit.map("${:.2f} profit".format), "card": r.name.str.slice(0, 38), "set": r.set.str.slice(0, 28), "print": r["sub"].str.slice(0, 8),
        "market": r.price.map("${:.2f}".format), "3mo": (np.exp(r.mom13) - 1).map("{:+.0%}".format),
        "vs high": (np.exp(r.off_high) - 1).map("{:+.0%}".format), "days/sale": r.days_per_sale.map("{:.1f}".format),
        "pay up to": r.pay_up_to.map("${:.2f}".format)})
    return out.to_string(index=False)
