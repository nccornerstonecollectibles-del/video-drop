"""Daily trend report: what moved, what entered or left the buy list, how the market is doing."""
import datetime as dt
import subprocess

import pandas as pd

from .common import CFG, DATA, ROOT, load_history
from . import liquidity, mastersets, packs
from .sync import sealed, species

REPORTS = ROOT / "reports"


def change(px, days):
    """Change to the newest day from the closest saved day at or before `days` ago (within 7 days)."""
    target = px.index[-1] - pd.Timedelta(days=days)
    past = px.index[(px.index <= target) & (px.index >= target - pd.Timedelta(days=7))]
    if not len(past):
        return pd.Series(float("nan"), px.columns)
    c = px.iloc[-1] / px.loc[past[-1]] - 1
    return c.where(c < 3)  # a price quadrupling is nearly always a listing error, not a trend


def snapshot():
    P = pd.read_parquet(DATA / "products.parquet").set_index("pid")
    h = load_history()
    h = h.assign(day=pd.to_datetime(h.day))
    h = h[h.day >= h.day.max() - pd.Timedelta(days=100)]
    px = h.pivot(index="day", columns=["pid", "sub"], values="mkt").sort_index()
    d = pd.DataFrame({"price": px.iloc[-1], "d1": change(px, 1), "d7": change(px, 7), "d30": change(px, 30),
                      "d90": change(px, 90)}).dropna(subset=["price"]).reset_index()
    d = d.join(P[["name", "set", "url", "num", "pub"]], on="pid")
    boxes = d[sealed(d)]
    d["pokemon"] = d.name.map(species)
    return d[d.num.notna() & ~d.set.isin(CFG["screen"]["skip_sets"])], boxes, px.index[-1].date()


def band():
    """Watched cards worth enough to sell, with their changes."""
    d = snapshot()[0]
    return d[d.price >= CFG["screen"]["min_price"]]


def pct(v):
    return "n/a" if pd.isna(v) else f"{v:+.0%}"


def rows(d, col):
    return [f"| [{r['name']}]({r.url}) | {r.set} | ${r.price:.2f} | {pct(r[col])} |" for _, r in d.iterrows()]


def report(picks, previous):
    """Write reports/<date>.md. `previous` is yesterday's top list of card keys, or None."""
    d, boxes, day = snapshot()
    s = CFG["screen"]
    band = d[d.price >= s["min_price"]]
    flips, picks = picks[picks["list"] == "flip"], picks[picks["list"] == "hold"].copy()
    keys = picks.pid.astype(str) + "-" + picks["sub"]
    top = picks.assign(key=keys).head(50)
    o = [f"# Card market, {day}", "", f"{len(flips)} cards to flip now, {len(picks)} to buy and hold. Typical change of cards worth "
         f"${s['min_price']:.0f} or more: {pct(band.d7.median())} in 7 days, {pct(band.d30.median())} in 30, "
         f"{pct(band.d90.median())} in 90."]
    band = band.assign(era=band["pub"].map(packs.era))
    o += ["", "## By era", "", "| Era | Cards | 7 days | 30 days | 90 days | Flip | Hold |", "|---|---|---|---|---|---|---|"]
    for e in ("vintage", "mid", "modern"):
        g = band[band.era == e]
        o.append(f"| {e} | {len(g)} | {pct(g.d7.median())} | {pct(g.d30.median())} | {pct(g.d90.median())} | {(flips.era == e).sum()} | {(picks.era == e).sum()} |")
    o += ["", "## Flip now", "Fast sellers first. At or under the pay-up-to price, each clears the minimum profit at today's market price.", ""]
    o += [f"- [{r['name']}]({r.url}), {r.set}, {r['sub']}: market ${r.price:.2f}, pay up to ${r.pay_up_to:.2f} for about ${r.profit:.2f} profit, "
          f"{liquidity.words(r.days_per_sale)}" for _, r in flips.head(15).iterrows()]
    seen, fkeys = REPORTS / "flips.txt", flips.pid.astype(str) + "-" + flips["sub"]
    if seen.exists():
        new = flips[~fkeys.isin(seen.read_text().split("\n"))]
        o += ["", f"## New to flip now ({len(new)})", ""]
        o += [f"- [{r['name']}]({r.url}), {r.set}, {r['sub']}: market ${r.price:.2f}, pay up to ${r.pay_up_to:.2f} for about ${r.profit:.2f} profit" for _, r in new.head(10).iterrows()]
    for e in ("vintage", "mid", "modern"):
        o += ["", f"## Top {e} cards to hold", ""] + [f"- [{r['name']}]({r.url}), {r.set}, {r['sub']}: market ${r.price:.2f}, pay up to ${r.pay_up_to:.2f}, {liquidity.words(r.days_per_sale)}"
                                              for _, r in picks[picks.era == e].head(5).iterrows()]
    if previous is not None:
        new, gone = top[~top.key.isin(previous)], len(set(previous) - set(top.key))
        o += ["", f"## New in the top 50 to hold ({len(new)} in, {gone} out)", ""]
        o += [f"- [{r['name']}]({r.url}), {r.set}, {r['sub']}: market ${r.price:.2f}, pay up to ${r.pay_up_to:.2f}" for _, r in new.head(15).iterrows()]
    from . import alerts
    from .hunt import tcg_lines
    past = alerts.daily()
    o += ["", "## Possible bargains on TCGplayer", "Cheapest listing just fell well below that card's usual level. Check the condition first.", ""]
    o += tcg_lines()[0] + alerts.lines(past)
    head = ["", "| Card | Set | Market | Change |", "|---|---|---|---|"]
    live = liquidity.add(band)
    live = live[live.speed.isin(["fast", "steady"])]  # one odd sale can triple the price of a card that rarely trades
    o += ["", "## Biggest 7-day rises"] + head + rows(live.nlargest(10, "d7"), "d7")
    o += ["", "## Biggest 7-day falls"] + head + rows(live.nsmallest(10, "d7"), "d7")
    g = band.groupby("pokemon")[["d7", "d30", "d90"]].median().sort_values("d30", ascending=False)
    o += ["", "## By Pokemon (typical change)", "", "| Pokemon | 7 days | 30 days | 90 days |", "|---|---|---|---|"]
    o += [f"| {k} | {pct(r.d7)} | {pct(r.d30)} | {pct(r.d90)} |" for k, r in g.iterrows()]
    boxes = boxes[boxes.price.between(30, 300) & boxes.d90.notna()]
    o += ["", f"## Sealed boxes, $30 to $300 (typical change {pct(boxes.d30.median())} in 30 days, {pct(boxes.d90.median())} in 90)"]
    o += ["", "| Product | Set | Market | 90 days |", "|---|---|---|---|"]
    o += rows(boxes.nlargest(5, "d90"), "d90") + rows(boxes.nsmallest(5, "d90"), "d90")
    o += packs.lines(pd.read_csv(DATA / "dash" / "sets.csv", keep_default_na=True).fillna({"note": ""}))
    o += mastersets.lines(pd.read_csv(DATA / "dash" / "masters.csv"))
    o += ["", f"Source: TCGplayer market prices via tcgcsv.com. Written {dt.date.today()}. Past moves do not predict future ones."]
    REPORTS.mkdir(exist_ok=True)
    f = REPORTS / f"{day}.md"
    f.write_text("\n".join(o) + "\n")
    seen.write_text("\n".join(fkeys) + "\n")
    (REPORTS / "top50.txt").write_text("\n".join(top.key) + "\n")
    return f


def daily():
    from . import export, sync
    print(sync.daily())
    try:  # fill in older history a little each day, within the site's limits
        sync.backfill((sync.missing_recent() + sync.missing_mondays())[:8])
    except (SystemExit, OSError, subprocess.SubprocessError) as e:
        print("Backfill paused:", e)
    last = REPORTS / "top50.txt"
    previous = last.read_text().split() if last.exists() else None
    picks = export.export()
    f = report(picks, previous)
    print(f"Report: {f.relative_to(ROOT)}")
