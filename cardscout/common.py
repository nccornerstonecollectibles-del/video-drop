"""Shared paths, config and money maths."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CFG = tomllib.loads((ROOT / "config.toml").read_text())
WATCH = CFG["watchlist"]["poll_or_composite"] + CFG["watchlist"]["market"]


def sale_net(price):
    """Cash left after marketplace fees and shipping when one card sells at `price` (number or Series)."""
    f = CFG["fees"]
    ship = f["ship_20_plus"] - (price < 20) * (f["ship_20_plus"] - f["ship_under_20"])
    return price * (1 - f["pct"]) - f["fixed"] - ship
