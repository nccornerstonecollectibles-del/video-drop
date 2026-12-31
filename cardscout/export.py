"""Write the small CSV files the dashboard reads."""
import json

import numpy as np
import pandas as pd

from . import backtest as bt, mastersets, packs, products
from .common import DATA
from .score import breakeven, budget, rank
from .sync import species


def export():
    r = rank()
    ev = json.loads((DATA / "evidence.json").read_text())
    mk, lows = bt.weekly(latest=True)
    old = mk.iloc[-53]
    r["chg_12m"] = [px / old.get((p, s), np.nan) - 1 for p, s, px in zip(r.pid, r["sub"], r.price)]
    r["chg_3m"] = np.exp(r.mom13) - 1
    P = pd.read_parquet(DATA / "products.parquet").set_index("pid")
    r["era"] = r.pid.map(P["pub"]).map(packs.era)
    out = r.assign(key=r.pid.astype(str) + "-" + r["sub"], card=r.name, print=r["sub"], market=r.price)
    cols = ["key", "list", "era", "pokemon", "card", "set", "num", "print", "rarity", "market", "low", "pay_up_to", "profit", "rise_needed", "speed", "days_per_sale",
            "chg_3m", "chg_12m", "score", "url"]
    d = DATA / "dash"
    d.mkdir(exist_ok=True)
    out[cols].round(4).to_csv(d / "picks.csv", index=False)
    wf = pd.DataFrame(ev["walk_forward"])
    wf.to_csv(d / "backtest.csv", index=False)
    # Cards chosen by how they looked a year ago; choosing by today's price would favour past winners.
    then = bt.screen(bt.features(mk, lows, len(mk) - 53, P["pub"]))
    then["chg_12m"] = mk.iloc[-1] / then.price - 1
    then["pokemon"] = then.index.get_level_values(0).map(P.name).map(species)
    g = then.dropna(subset=["chg_12m"]).groupby("pokemon").agg(
        chg_12m=("chg_12m", "median"), cards=("chg_12m", "size"), median_price=("price", "median")).reset_index()
    g[g.cards >= 5].round(4).to_csv(d / "pokemon.csv", index=False)
    from .trends import band
    b = band()
    chg = b.d30.median(), b.d90.median()
    pd.DataFrame([dict(as_of=ev["as_of"], flips=(r["list"] == "flip").sum(), holds=(r["list"] == "hold").sum(), chg_30d=chg[0], chg_90d=chg[1],
                       budget=budget(), first_start=wf.date.iloc[0], first_all=wf.all_median.iloc[0], last_start=wf.date.iloc[-1], last_all=wf.all_median.iloc[-1],
                       last_top=wf.top_median.iloc[-1], last_top_net=wf.top_net.iloc[-1], top_median=wf.top_median.mean(), all_median=wf.all_median.mean(),
                       top_beat_fees=wf.top_beat_fees.mean(),
                       top_beat_fees_at_70=wf.top_beat_fees_at_70.mean(), worst_top_median=wf.top_median.min(),
                       breakeven_20=breakeven(20))]).round(4).to_csv(d / "summary.csv", index=False)
    sets = packs.today()
    sets.round(4).to_csv(d / "sets.csv", index=False)
    masters, months = mastersets.today()
    masters.round(4).to_csv(d / "masters.csv", index=False)
    months.round(2).to_csv(d / "master_months.csv", index=False)
    products.today(sets).round(4).to_csv(d / "products.csv", index=False)
    return r
