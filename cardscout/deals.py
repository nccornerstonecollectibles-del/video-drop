"""Price a seller's listing, work out the offer, and draft the message. You send it."""
import re

import pandas as pd

from . import liquidity
from .common import CFG, DATA, sale_net

CONDS = [("DMG", r"\b(damaged|dmg|crease[sd]?|torn)\b"), ("HP", r"\b(hp|heavily played|heavy play)\b(?!\s*\d)"),
         ("MP", r"\b(mp|moderately played)\b"), ("LP", r"\b(lp|lightly played|light play)\b"),
         ("NM", r"\b(nm|near mint|mint|pack fresh)\b")]
GRADED = re.compile(r"\b(psa|bgs|cgc|sgc|beckett|tag)\s*\d", re.I)


def catalog():
    p = pd.read_parquet(DATA / "products.parquet")
    x = pd.read_parquet(DATA / "prices.parquet")
    c = p[p.num.notna()].merge(x[["pid", "sub", "low", "mkt"]], on="pid")
    c = liquidity.add(c[c.mkt.notna()])
    c["n"] = c.num.str.split("/").str[0].str.lstrip("0").str.upper()
    c["tot"] = c.num.str.split("/").str[1].fillna("").str.lstrip("0").str.upper()
    return c


def tokens(s):
    return set(re.findall(r"[a-zé]+", re.sub(r"\d+/\d+", " ", s.lower())))


def match(line, cat):
    """Best catalog rows for one line of text. Returns (rows, note). Never guesses silently."""
    m = re.search(r"\b([A-Z]{0,5}\d{1,3})\s*/\s*([A-Z]{0,5}\d{1,3})\b", line, re.I)
    promo = None if m else re.search(r"\b((?:SWSH|SM|XY|BW|SVP|TG|GG|DP|HGSS)\s?\d{1,3})\b", line, re.I)
    if m:
        c = cat[(cat.n == m[1].lstrip("0").upper()) & (cat.tot == m[2].lstrip("0").upper())]
    elif promo:
        c = cat[cat.n == promo[1].replace(" ", "").upper()]
    else:
        return cat.iloc[:0], "no card number (add one like 199/165)"
    want = tokens(line)
    c = c.assign(hit=c.name.map(lambda n: len(tokens(n.split(" - ")[0]) & want)))
    c = c[(c.hit > 0) & (c.hit == c.hit.max())]
    if c.empty:
        return c, "number found but the name does not match"
    low = line.lower()
    for word, pat in (("Reverse Holofoil", "reverse"), ("1st Edition", "1st|first ed")):
        flag = c["sub"].str.contains(word)
        if flag.any() and not flag.all():
            c = c[flag] if re.search(pat, low) else c[~flag]
    note = "" if len(c) == 1 else f"{len(c)} possible versions; priced as the cheapest"
    return c.sort_values("mkt"), note


def evaluate(text, ask=None, cash=None, cat=None):
    """Lines like '2x Charizard ex 199/165 LP'. Returns a dict with per-card rows and the verdict."""
    d = CFG["deal"]
    cat = catalog() if cat is None else cat
    rows, problems = [], []
    for line in filter(None, map(str.strip, text.splitlines())):
        if GRADED.search(line):
            problems.append(f"{line!r}: graded card. Price it from sold listings, not raw market price")
            continue
        c, note = match(line, cat)
        if c.empty:
            problems.append(f"{line!r}: {note}")
            continue
        q = re.match(r"\s*(\d{1,3})\s*x\b", line, re.I)
        cond = next((k for k, pat in CONDS if re.search(pat, line, re.I)), None)
        r = c.iloc[0]
        qty = int(q[1]) if q else 1
        value = float(r.mkt) * d["condition"][cond or "LP"]
        rows.append(dict(card=f"{r['name']} ({r['set']}, {r['sub']})", qty=qty, cond=cond or "unstated, assumed LP",
                         market=float(r.mkt), value=value * qty, net=sale_net(value) * qty, note=note, speed=r.get("speed", "unknown"), url=r.url))
    value, net = sum(r["value"] for r in rows), sum(r["net"] for r in rows)
    ceiling = max(0.0, min(sum(r["value"] * (CFG["liquidity"]["slow_max_pct"] if r["speed"] == "slow" else d["max_pct"]) for r in rows), net - d["min_net_profit"]))
    if cash is not None:
        ceiling = min(ceiling, cash * (1 - CFG["bankroll"]["reserve_pct"]))
    out = dict(rows=rows, problems=problems, value=value, net_if_sold=net,
               opening=min(ceiling, value * d["opening_pct"]), target=min(ceiling, value * d["target_pct"]), ceiling=ceiling)
    if not rows or ceiling <= 0:
        out["verdict"] = "PASS: no profit left after fees"
    elif ask is None:
        out["verdict"] = "OFFER"
    elif ask <= ceiling:
        out["verdict"] = "BUY at asking price" if ask <= out["target"] else "NEGOTIATE (already under your ceiling)"
    elif ask <= ceiling * 1.5:
        out["verdict"] = "NEGOTIATE"
    else:
        out["verdict"] = "PASS: asking price too far above your ceiling"
    out["ask"] = ask
    return out


def message(ev):
    n = sum(r["qty"] for r in ev["rows"])
    what = "the card" if n == 1 else f"the {n} cards"
    opening = round(ev["opening"])
    return (f"Hi! I'm interested in {what}. Could you send close-up photos of the front and back, including corners? "
            f"If they look good I could do ${opening} cash and pick up at a time that suits you.")


def reply(ev, seller, ours=0):
    """Next move after the seller names a price. Returns (action, offer, message). Never goes above the ceiling."""
    target, ceiling = int(ev["target"]), int(ev["ceiling"])
    if ev["verdict"].startswith("PASS: no profit") or ceiling < 1:
        return "WALK AWAY", 0, "Thanks for getting back to me. I'm going to pass on this one. Good luck with the sale!"
    if seller <= max(target, ours) or (seller <= ceiling and ours >= target):
        return "ACCEPT", seller, f"${seller:g} works for me, as long as the cards match the photos. When and where is good to meet?"
    if ours >= ceiling:
        return "WALK AWAY", ours, (f"I understand. ${ours:g} is the most I can do, so I'll leave it there. "
                                   "If it's still for sale later, feel free to message me.")
    if ours < target:
        offer = target if ours else max(1, int(ev["opening"]))
        n = sum(r["qty"] for r in ev["rows"])
        return "COUNTER", offer, (f"Thanks! Going by TCGplayer prices, I have {'it' if n == 1 else 'the lot'} at about ${ev['value']:.0f} in "
                                  f"this condition, and I need room for fees and shipping. Would you take ${offer} cash? I can pick up.")
    return "FINAL OFFER", ceiling, f"I can stretch to ${ceiling} cash, and that's my best. I can pick up whenever suits you."


def render_reply(ev, seller, ours=0):
    action, offer, text = reply(ev, seller, ours)
    share = f" ({offer / ev['value']:.0%} of value)" if ev["value"] and offer else ""
    o = [f"{action}: ${offer:g}{share}. Walk away above ${ev['ceiling']:.0f}."]
    return "\n".join(o + [f"  NOT PRICED {p}" for p in ev["problems"]] + ["\nSend this yourself:", text])


def render(ev):
    o = [f"VERDICT: {ev['verdict']}"]
    for r in ev["rows"]:
        o.append(f"  {r['qty']}x {r['card']} | market ${r['market']:.2f} | {r['cond']} | value ${r['value']:.2f} | sells: {r['speed']}"
                 + (f" | CHECK: {r['note']}" if r["note"] else ""))
    o += [f"  NOT PRICED {p}" for p in ev["problems"]]
    o.append(f"  Value ${ev['value']:.2f}; cash after fees and shipping if all sell ${ev['net_if_sold']:.2f}")
    if ev["ceiling"] > 0:
        o.append(f"  Open ${ev['opening']:.0f}, aim ${ev['target']:.0f}, walk away above ${ev['ceiling']:.0f}"
                 f" (profit at the ceiling ${ev['net_if_sold'] - ev['ceiling']:.2f})")
        if not ev["verdict"].startswith("PASS"):
            o.append("\nDraft message (review, then send it yourself):\n" + message(ev))
    return "\n".join(o)
