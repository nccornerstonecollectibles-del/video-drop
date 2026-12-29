"""Shared paths, config and money maths."""
import tomllib
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HISTORY = DATA / "history"  # one file per month, kept in git
CFG = tomllib.loads((ROOT / "config.toml").read_text())
WATCH = CFG["watchlist"]["poll_or_composite"] + CFG["watchlist"]["market"]


def sale_net(price):
    """Cash left after marketplace fees and shipping when one card sells at `price` (number or Series)."""
    f = CFG["fees"]
    ship = f["ship_20_plus"] - (price < 20) * (f["ship_20_plus"] - f["ship_under_20"])
    return price * (1 - f["pct"]) - f["fixed"] - ship


def load_history():
    """Every saved day of watched-card prices: pid, sub, low, mkt, day."""
    files = sorted(HISTORY.glob("*.parquet"))
    if not files:
        raise SystemExit("No price history yet. Run `python3 -m cardscout sync`.")
    return pd.concat(map(pd.read_parquet, files), ignore_index=True)


def save_history(new):
    """Merge rows into the monthly files. Only months present in `new` are rewritten."""
    HISTORY.mkdir(parents=True, exist_ok=True)
    for month, g in new.groupby(new.day.str[:7]):
        f = HISTORY / f"{month}.parquet"
        if f.exists():
            old = pd.read_parquet(f)
            g = pd.concat([old[~old.day.isin(set(g.day))], g])
        g.sort_values(["pid", "sub", "day"]).to_parquet(f, index=False, compression="zstd")
