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
    """Every saved day of card and sealed prices: pid, sub, low, mkt, day."""
    files = sorted(HISTORY.glob("*.parquet"))
    if not files:
        raise SystemExit("No price history yet. Run `python3 -m cardscout sync`.")
    return pd.concat(map(pd.read_parquet, files), ignore_index=True)


def save_history(new):
    """Save days of prices. A new day gets its own small file, so a daily commit stays small; older files hold whole months."""
    HISTORY.mkdir(parents=True, exist_ok=True)
    for day, g in new.groupby("day"):
        month = HISTORY / f"{day[:7]}.parquet"
        f = HISTORY / f"{day}.parquet"
        if month.exists():
            old = pd.read_parquet(month)
            if (old.day == day).any():
                f, g = month, pd.concat([old[old.day != day], g])
        g.sort_values(["pid", "sub", "day"]).to_parquet(f, index=False, compression="zstd")
