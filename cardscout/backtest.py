"""Which signals actually came before price rises? Measured on TCGplayer history, no peeking ahead."""
import numpy as np
import pandas as pd

from .common import CFG, DATA

HOLD = 26  # weeks held


def weekly(panel=None):
    """Weekly market and low prices: dates down, (pid, sub) across. Anchored to the newest weekly grid."""
    p = pd.read_parquet(DATA / "panel.parquet") if panel is None else panel
    p = p.assign(day=pd.to_datetime(p.day))
    grid = pd.date_range(end=p.day.max(), start=p.day.min(), freq="7D")
    p = p[p.day.isin(grid)]
    mk = p.pivot(index="day", columns=["pid", "sub"], values="mkt").sort_index()
    return mk, p.pivot(index="day", columns=["pid", "sub"], values="low").sort_index()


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
    return f[f.price.between(s["min_price"], s["max_price"]) & (f.liq >= s["min_liquidity"])
             & (f.age_days >= s["min_set_age_days"])].dropna(subset=["mom26"])


def samples(mk, lo, pub, step=4):
    out = []
    for i in range(26, len(mk) - HOLD, step):
        f = screen(features(mk, lo, i, pub))
        f["fwd"] = mk.iloc[i + HOLD] / mk.iloc[i] - 1
        f["date"] = mk.index[i]
        out.append(f.dropna(subset=["fwd"]))
    return pd.concat(out)


def ic_table(s, cols):
    """Rank correlation of each signal with the next 26 weeks, per start date."""
    r = pd.DataFrame({c: s.groupby("date").apply(lambda g: g[c].corr(g.fwd, method="spearman"), include_groups=False)
                      for c in cols})
    half = len(r) // 2
    return pd.DataFrame({"mean": r.mean(), "first_half": r.iloc[:half].mean(), "second_half": r.iloc[half:].mean(),
                         "share_positive": (r > 0).mean()}), r
