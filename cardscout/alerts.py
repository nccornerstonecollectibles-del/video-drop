"""Keep every bargain alert and follow up on it, so we learn whether alerts are worth acting on."""
import datetime as dt

import pandas as pd

from .common import DATA, HISTORY, load_history, sale_net

LOG = HISTORY / "alerts.csv"
COLS = ["id", "day", "pid", "sub", "name", "low", "mkt", "gone_after", "mkt_30d", "profit_30d", "result", "note"]
RESULTS = ["bought", "worn", "gone", "passed"]
TEXT = ["name", "sub", "result", "note"]


def load():
    if not LOG.exists():
        return pd.DataFrame(columns=COLS).astype({c: "object" for c in TEXT})
    return pd.read_csv(LOG, dtype={c: "object" for c in TEXT})


def record(found, day):
    """Add today's alerts. A card already alerted in the last 14 days is the same alert, not a new one."""
    a = load()
    recent = a[pd.to_datetime(a.day) >= pd.Timestamp(day) - pd.Timedelta(days=14)]
    known = set(zip(recent.pid, recent["sub"]))
    new = found[[k not in known for k in zip(found.pid, found["sub"])]]
    if len(new):
        start = int(a.id.max()) + 1 if len(a) else 1
        new = new.assign(id=range(start, start + len(new)), day=str(day)).reindex(columns=COLS)
        a = new if a.empty else pd.concat([a, new.astype({c: "object" for c in TEXT})])
        a.round(2).to_csv(LOG, index=False)
    return len(new)


def update(h=None):
    """Fill in when the cheap copy went and what the card was worth 30 days later."""
    a = load()
    if a.empty:
        return a
    h = load_history() if h is None else h
    h = h[h.pid.isin(a.pid)].assign(day=lambda d: pd.to_datetime(d.day))
    by = {k: g.sort_values("day") for k, g in h.groupby(["pid", "sub"])}
    for i, r in a.iterrows():
        g = by.get((r.pid, r["sub"]))
        if g is None:
            continue
        start = pd.Timestamp(r.day)
        after = g[g.day > start]
        up = after[after.low > r.low * 1.05]
        if pd.isna(r.gone_after) and len(up):
            a.loc[i, "gone_after"] = (up.day.iloc[0] - start).days
        late = after[(after.day >= start + pd.Timedelta(days=30)) & (after.day <= start + pd.Timedelta(days=37)) & after.mkt.notna()]
        if pd.isna(r.mkt_30d) and len(late):
            m = float(late.mkt.iloc[0])
            a.loc[i, ["mkt_30d", "profit_30d"]] = [m, sale_net(m) - r.low - 1.5]
    a.round(2).to_csv(LOG, index=False)
    return a


def result(id, what, note=""):
    a = load()
    if what not in RESULTS:
        raise ValueError(f"Result must be one of {', '.join(RESULTS)}.")
    if id not in set(a.id):
        raise ValueError(f"There is no alert {id}.")
    a.loc[a.id == id, ["result", "note"]] = [what, note]
    a.to_csv(LOG, index=False)


def lines(a):
    if a.empty:
        return []
    today = pd.Timestamp(load_history().day.max())
    age = (today - pd.to_datetime(a.day)).dt.days
    week, done = a[age >= 7], a[a.profit_30d.notna()]
    o = ["", "## How past alerts turned out", "", f"- {len(a)} alerts since {a.day.min()}."]
    if len(week):
        o.append(f"- Of {len(week)} at least a week old, {(week.gone_after <= 1).sum()} were gone the next day and "
                 f"{(week.gone_after <= 7).sum()} within a week (sold or withdrawn).")
    if len(done):
        o.append(f"- Of {len(done)} at least 30 days old, {(done.profit_30d > 0).sum()} would still have made money if the copy was Near Mint "
                 f"(typical ${done.profit_30d.median():.2f}).")
    else:
        o.append("- None is 30 days old yet, so there is no profit result.")
    checked = a[a.result.notna()]
    o.append(f"- You reported on {len(checked)}: " + ", ".join(f"{(checked.result == r).sum()} {r}" for r in RESULTS) + "." if len(checked)
             else "- No condition reports from you yet.")
    return o


def daily():
    from . import hunt
    found, day = hunt.tcgplayer()
    record(found, day)
    return update()
