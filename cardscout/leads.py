"""Sort Marketplace alerts forwarded from the user's own phone or email. Reads text only; never opens Facebook."""
import csv
import datetime as dt
import re

from .common import CFG, ROOT

LOG = ROOT / "reports" / "local_leads.csv"
FIELDS = ["first_seen", "town", "title", "price", "page", "status"]
# Straight-line miles from Kannapolis, rounded. Only used to drop far-away towns; an unknown town is kept and marked.
TOWNS = {"kannapolis": 0, "china grove": 6, "landis": 4, "concord": 6, "mount pleasant": 13, "harrisburg": 13, "davidson": 13, "cornelius": 14,
         "huntersville": 14, "mooresville": 13, "salisbury": 14, "granite quarry": 14, "rockwell": 14, "midland": 19, "charlotte": 23,
         "mint hill": 23, "troutman": 19, "statesville": 23, "locust": 18, "albemarle": 26, "denver": 22, "mount holly": 25, "belmont": 27,
         "matthews": 27, "stallings": 27, "indian trail": 29, "lexington": 29, "monroe": 35, "mocksville": 28, "lincolnton": 35, "gastonia": 34,
         "pineville": 30, "waxhaw": 39, "fort mill": 35, "conover": 40, "newton": 38, "thomasville": 38}
FAR = re.compile(r",\s*(?!NC\b)(A[KLRZ]|C[AOT]|DE|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[DEHJMVY]|O[HKR]|PA|RI|SD|T[NX]|UT|V[AT]|W[AIVY])\b")
CARDS = re.compile(r"pok[eé]mon|\btcg\b|trading cards?|charizard|pikachu|binder", re.I)
LOT = re.compile(r"collection|\blots?\b|binders?|bulk|vintage|\bwotc\b|childhood|old |tote|\d{2,}\s*\+?\s*cards|cards\b", re.I)
SKIP = re.compile(r"mystery|repack|custom|proxy|proxies|\bfake|plush|t-?shirt|costume|video ?game|game ?boy|nintendo|booster (box|bundle|pack)|\betb\b|"
                  r"elite trainer|\bsealed\b|\bsold\b|\biso\b|looking for|\bwtb\b", re.I)
PRICE = re.compile(r"\$\s?(\d[\d,]*)(?:\.\d\d)?")
NOISE = re.compile(r"new listings?( that)? match(es)?( your)?( saved)? search|marketplace|just listed|new listing|facebook|\bnear you\b|\blisted\b", re.I)


def read(text):
    """One alert's text to a dict. Missing parts are None, never guessed."""
    text = " ".join(text.split())
    link = re.search(r"facebook\.com/marketplace/item/(\d+)", text)
    prices = [int(p.replace(",", "")) for p in PRICE.findall(text)]
    town = max((t for t in TOWNS if re.search(rf"\b{t}\b", text, re.I)), key=len, default=None)
    title = PRICE.sub(" ", re.sub(r"https?://\S+", " ", text))
    if town:
        title = re.sub(rf"\b(in\s+)?{town}\b(,?\s*(NC|North Carolina))?", " ", title, flags=re.I)
    title = re.sub(r"\s+", " ", re.sub(r"[·|:•\"“”]", " ", NOISE.sub(" ", title))).strip(" -,.")
    return dict(title=title or None, price=prices[0] if prices else None, town=town.title() if town else None,
                page=f"https://www.facebook.com/marketplace/item/{link[1]}/" if link else "", raw=text)


def judge(x):
    """LOOK, MAYBE or SKIP, with the reason."""
    c, raw = CFG["leads"], x["raw"]
    if SKIP.search(raw):
        return "SKIP", "not an open lot: " + SKIP.search(raw)[0].lower()
    if FAR.search(raw) or (x["town"] and TOWNS[x["town"].lower()] > c["max_miles"]):
        return "SKIP", "too far away"
    if not CARDS.search(raw):
        return ("SKIP", "not cards") if x["price"] else ("MAYBE", "alert has no details; open Marketplace")
    if x["price"] is None:
        return "MAYBE", "no price in the alert"
    if x["price"] <= 5 or str(x["price"]) in ("123", "1234", "12345", "111", "999", "9999"):
        return "MAYBE", "price looks like a placeholder"
    if not c["min_price"] <= x["price"] <= c["max_price"]:
        return "SKIP", f"outside ${c['min_price']}-${c['max_price']}"
    if not x["town"] and re.search(r"[A-Z][a-z]+,\s*(NC|SC|North Carolina|South Carolina)\b", raw):
        return "MAYBE", "do not know how far that town is"
    if not LOT.search(raw):
        return "MAYBE", "may be a single card"
    return "LOOK", "in range" if x["town"] else "in range, town not given"


def needs(price):
    """Market value a lot must hold for the asking price to meet the target share."""
    return price / CFG["deal"]["target_pct"]


def triage(alerts, log=LOG):
    """Judge alerts, drop repeats already in the log, and record new LOOK leads."""
    old = list(csv.DictReader(open(log))) if log.exists() else []
    seen = {}
    for r in old:
        for k in filter(None, (r["page"] if "/item/" in r["page"] else "", r["title"].lower() + "|" + r["town"].lower())):
            seen[k] = float(r["price"] or 0)
    out, new = [], []
    for text in alerts:
        if not text.strip():
            continue
        x = read(text)
        x["call"], x["why"] = judge(x)
        keys = [k for k in (x["page"], f"{(x['title'] or '').lower()}|{(x['town'] or '').lower()}") if k and k != "|"]
        before = next((seen[k] for k in keys if k in seen), None)
        if x["call"] == "LOOK" and before is not None:
            if x["price"] >= before:
                continue
            x["why"] = f"price cut from ${before:.0f}"
        if x["call"] == "LOOK":
            new.append(dict(first_seen=str(dt.date.today()), town=x["town"] or "", title=x["title"] or "", price=x["price"], page=x["page"], status="alert"))
            seen |= {k: x["price"] for k in keys}
        out.append(x)
    if new:
        with open(log, "w", newline="") as f:
            w = csv.DictWriter(f, FIELDS)
            w.writeheader(), w.writerows(old + new)
    return sorted(out, key=lambda x: ["LOOK", "MAYBE", "SKIP"].index(x["call"]))


def render(found):
    o = []
    for x in found:
        if x["call"] == "SKIP":
            continue
        where = f", {x['town']}" if x["town"] else ""
        price = f" ${x['price']}" if x["price"] else ""
        o.append(f"{x['call']}:{price} {x['title'] or 'new listing'}{where} ({x['why']})" + (f"\n  {x['page']}" if x["page"] else ""))
        if x["call"] == "LOOK":
            o.append(f"  Worth it only if the cards total about ${needs(x['price']):.0f} or more at market. Ask first:\n"
                     "  \"Hi, is this still available? Could you send a few close photos of the best cards, front and back? I can pick up.\"")
    skipped = sum(x["call"] == "SKIP" for x in found)
    return "\n".join(o + ([f"Skipped {skipped} that did not fit."] if skipped else [])) or "No new alerts."
