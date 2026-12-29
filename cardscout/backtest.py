"""Which signals actually came before price rises? Measured on TCGplayer history, no peeking ahead."""
import numpy as np
import pandas as pd

from .common import CFG, DATA, load_history, sale_net
from .sync import species

HOLD = 26  # weeks held


def weekly(panel=None, latest=False):
    """Monday market and low prices: dates down, (pid, sub) across. Older history only has Mondays.

    With latest=True the last row is the newest day, for ranking today's cards.
    """
    p = load_history() if panel is None else panel
    P = pd.read_parquet(DATA / "products.parquet", columns=["pid", "name", "set", "num"])
    P = P[P.num.notna() & ~P.set.isin(CFG["screen"]["skip_sets"]) & P.name.map(species).notna()]
    p = p[p.pid.isin(P.pid)]
    p = p.assign(day=pd.to_datetime(p.day))
    first, last = p.day.min(), p.day.max()
    grid = pd.date_range(first, last, freq="W-MON")
    out = []
    for col in ("mkt", "low"):
        w = p.pivot(index="day", columns=["pid", "sub"], values=col).sort_index()
        m = w.reindex(grid, method="ffill", tolerance=pd.Timedelta(days=3))  # a missed Monday uses the days before it
        if latest and last != grid[-1]:
            keep = m if (last - grid[-1]).days >= 4 else m.iloc[:-1]
            m = pd.concat([keep, w.iloc[[-1]]])
        out.append(m)
    return tuple(out)


def features(mk, lo, i, pub):
    """Signals knowable on row i. `pub` maps pid to release date."""
    px, t = mk.iloc[i], mk.index[i]
    past = mk.iloc[max(0, i - 52):i + 1]
    f = pd.DataFrame({"price": px})
    for w in (4, 13, 26):
        f[f"mom{w}"] = np.log(px / mk.iloc[i - w])
    f["off_high"] = np.log(px / past.max())
    f["liq"] = (mk.iloc[i - 13:i + 1].diff().iloc[1:].abs() > 0).mean()
    f["vol"] = np.log(mk.iloc[i - 26:i + 1]).diff().std()
    f["floor"] = (lo.iloc[i] / px).clip(upper=1.5)  # cheapest listing vs market
    f["age_days"] = (t - pd.to_datetime(f.index.get_level_values(0).map(pub))).days
    return f


def screen(f):
    s = CFG["screen"]
    return f[f.price.between(s["min_price"], s["max_price"]) & (f.liq >= s["min_weeks_traded"])
             & (f.age_days >= s["min_set_age_days"])].dropna(subset=["mom26"])


def samples(mk, lo, pub, step=4):
    out = []
    for i in range(26, len(mk) - HOLD, step):
        f = screen(features(mk, lo, i, pub))
        f["fwd"] = mk.iloc[i + HOLD] / mk.iloc[i] - 1
        f["net"] = sale_net(f.price * (1 + f.fwd)) / f.price - 1  # bought at market, sold after fees and postage
        f["date"] = mk.index[i]
        out.append(f.dropna(subset=["fwd"]))
    return pd.concat(out)


def ic_table(s, cols):
    """Rank correlation of each signal with the after-cost return over the next 26 weeks, per start date."""
    r = pd.DataFrame({c: s.groupby("date").apply(lambda g: g[c].corr(g.net, method="spearman"), include_groups=False)
                      for c in cols})
    half = len(r) // 2
    return pd.DataFrame({"mean": r.mean(), "first_half": r.iloc[:half].mean(), "second_half": r.iloc[half:].mean(),
                         "share_positive": (r > 0).mean()}), r
