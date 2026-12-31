"""How fast a card sells, estimated from day-to-day prices.

TCGplayer does not publish when a copy was listed or sold. The market price is built from recent sales, so a day it moves
is counted as a day with a sale. Ranks from two separate weeks agree well (0.74). Timing how long the cheapest listing
stays up was tried too and dropped: two separate weeks did not agree at all (0.02).
"""
import numpy as np
import pandas as pd

from .common import CFG, load_history


def speed(h=None):
    """Per (pid, sub): days checked, days_per_sale and a fast/steady/slow label."""
    c = CFG["liquidity"]
    h = load_history() if h is None else h
    day = pd.to_datetime(h.day)
    h = h.assign(day=day)[day >= day.max() - pd.Timedelta(days=c["window_days"])]
    mk = h.pivot(index="day", columns=["pid", "sub"], values="mkt").sort_index()
    next_day = mk.index.to_series().diff() == pd.Timedelta(days=1)  # older history has gaps; compare neighbours only
    both = (mk.notna() & mk.shift().notna())[next_day]
    sold = (mk.diff().abs() > 0)[next_day].sum()
    n = both.sum()
    out = pd.DataFrame({"days_checked": n, "days_per_sale": (n + 1) / (sold + 0.5)})
    out = out[n >= c["min_days"]]
    out["speed"] = np.select([out.days_per_sale <= c["fast_days"], out.days_per_sale <= c["steady_days"]], ["fast", "steady"], "slow")
    return out


def words(days):
    return "sells about every day" if days < 1.5 else f"sells about every {days:.0f} days" if days == days else "selling speed unknown"


def add(d, h=None):
    """Join the speed columns onto rows that have pid and sub. Cards without enough days are labelled 'unknown'."""
    d = d.join(speed(h), on=["pid", "sub"])
    d["speed"] = d.speed.fillna("unknown")
    return d
