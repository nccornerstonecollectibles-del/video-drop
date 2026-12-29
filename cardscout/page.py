"""Reply agent for a "we buy cards" Facebook Page, on Meta's official Messenger webhook.

Sellers write first. The agent says it is automated, prices their list, negotiates inside the limits in config.toml and
hands over to a person to confirm. It never commits money. Needs a host with a public https address, and four
environment variables: PAGE_TOKEN, APP_SECRET, VERIFY_TOKEN, GRAPH_VERSION (for example v24.0).
"""
import hashlib
import hmac
import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs, urlparse

import requests

from . import deals
from .common import CFG, ROOT

BOT = "Hi! This is an automated assistant. A person confirms every deal. Say \"human\" at any time to reach them.\n\n"
ASK = ("Please send one card per line with its name, number and condition, for example:\nCharizard ex 199/165 NM\n"
       "2x Pikachu ex 247/191 LP\nPhotos help too.")
HAND = "Thanks! I'm passing this to a person, who will reply here."
NUMBER = re.compile(r"[A-Z]{0,5}\d{1,3}\s*/\s*[A-Z]{0,5}\d{1,3}|\b(?:SWSH|SM|XY|BW|SVP)\s?\d{1,3}\b", re.I)
PRICE = re.compile(r"\$\s*(\d[\d,]*(?:\.\d\d)?)|\b(\d[\d,]*)\s*(?:cash|dollars|bucks)\b|"
                   r"\b(?:take|do|want|asking)\s+(\d[\d,]*)\b|^\s*(\d[\d,]*)\s*[?.!]*\s*$", re.I)
YES = re.compile(r"^\s*(yes|yeah|yep|ok|okay|deal|sure|sounds good|works for me|that works)\b[\s.!]*$", re.I)
HUMAN = re.compile(r"\b(human|person|agent|someone|stop|scam|police|stolen)\b", re.I)


def step(s, text, photos=False, cat=None):
    """Pure conversation logic. `s` is the saved state (changed in place). Returns (reply or None, alert or None)."""
    first = not s
    s.setdefault("lines", []), s.setdefault("ours", 0), s.setdefault("stage", "open")
    hello = BOT if first else ""
    if s["stage"] == "person":
        return None, None  # a person has the conversation now
    if HUMAN.search(text):
        s["stage"] = "person"
        return hello + HAND, "Seller asked for a person"
    cards = [x.strip() for x in text.splitlines() if NUMBER.search(x)]
    said = PRICE.search(NUMBER.sub(" ", text))
    price = float(next(g for g in said.groups() if g).replace(",", "")) if said else None
    if cards:
        s["lines"] += [re.sub(r"\$\s*\d[\d,.]*", "", x) for x in cards]
        s["ours"] = 0
    if not s["lines"]:
        return hello + ASK, "Photos to look at" if photos else None
    ev = deals.evaluate("\n".join(s["lines"]), cat=cat)
    big = ev["value"] > CFG["page"]["max_auto_value"] or any(r["market"] > CFG["page"]["max_auto_card"] for r in ev["rows"])
    if photos or big or ev["problems"] or any(r["note"] for r in ev["rows"]):
        s["stage"] = "person"
        why = "photos" if photos else "high value" if big else "a card needs checking"
        return hello + HAND, f"Needs a person: {why}. Value ${ev['value']:.0f}, stop at ${ev['ceiling']:.0f}"
    if s["ours"] and YES.match(text):
        s["stage"] = "person"
        return (f"Great, ${s['ours']:g} it is, once the cards have been checked in person. Someone will message you to confirm and "
                "arrange a time."), f"AGREED ${s['ours']:g} on value ${ev['value']:.0f}: confirm and arrange pickup"
    if price is None and not cards:
        return "What price would you like for them?", None
    if price is None:
        if ev["ceiling"] < 1:
            s["stage"] = "person"
            return hello + "Thanks, but these aren't ones we can buy right now.", None
        s["ours"] = max(1, int(ev["opening"]))
        return hello + (f"Going by TCGplayer prices, that comes to about ${ev['value']:.0f} in the condition described. "
                        f"We could offer ${s['ours']} cash, subject to checking the cards. Does that work?"), None
    act, offer, msg = deals.reply(ev, price, s["ours"])
    if act == "ACCEPT":
        s["stage"], s["ours"] = "person", offer
        return hello + (f"${offer:g} works for us, once the cards have been checked in person. Someone will message you to confirm."), (
            f"AGREED ${offer:g} on value ${ev['value']:.0f}: confirm and arrange pickup")
    if act == "WALK AWAY":
        s["stage"] = "person"
        return hello + msg, f"Walked away at ${s['ours']:g}; seller wants ${price:g}"
    s["ours"] = offer
    return hello + msg, None


def signed(body, header, secret):
    want = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header or "")


class Store:
    def __init__(self, path=ROOT / "page.db"):
        self.db, self.lock = sqlite3.connect(path, check_same_thread=False), Lock()
        self.db.executescript("create table if not exists chats(id text primary key, state text);"
                              "create table if not exists seen(mid text primary key);"
                              "create table if not exists alerts(at text default current_timestamp, chat text, note text);")

    def handle(self, event, send, cat=None):
        m = event.get("message") or {}
        if not m.get("mid") or m.get("is_echo"):
            return
        with self.lock, self.db:
            if not self.db.execute("insert or ignore into seen values(?)", (m["mid"],)).rowcount:
                return  # Meta repeats deliveries
            who = event["sender"]["id"]
            row = self.db.execute("select state from chats where id=?", (who,)).fetchone()
            s = json.loads(row[0]) if row else {}
            text, alert = step(s, m.get("text", ""), bool(m.get("attachments")), cat)
            self.db.execute("replace into chats values(?,?)", (who, json.dumps(s)))
            if alert:
                self.db.execute("insert into alerts(chat, note) values(?,?)", (who, alert))
            if text:
                send(who, text)


def send(who, text):
    r = requests.post(f"https://graph.facebook.com/{os.environ['GRAPH_VERSION']}/me/messages", timeout=20,
                      headers={"Authorization": f"Bearer {os.environ['PAGE_TOKEN']}"},
                      json={"recipient": {"id": who}, "messaging_type": "RESPONSE", "message": {"text": text}})
    r.raise_for_status()


def serve(port=8080):
    env = {k: os.environ.get(k) for k in ("PAGE_TOKEN", "APP_SECRET", "VERIFY_TOKEN", "GRAPH_VERSION")}
    if not all(env.values()):
        raise SystemExit("Set " + ", ".join(k for k, v in env.items() if not v))
    store, cat = Store(), deals.catalog()

    class Hook(BaseHTTPRequestHandler):
        def done(self, code, body=b""):
            self.send_response(code), self.end_headers(), self.wfile.write(body)

        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            ok = hmac.compare_digest(q.get("hub.verify_token", [""])[0].encode(), env["VERIFY_TOKEN"].encode())
            self.done(200, q.get("hub.challenge", [""])[0].encode()) if ok else self.done(403)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n < 1_000_000:
                return self.done(413)
            body = self.rfile.read(n)
            if not signed(body, self.headers.get("X-Hub-Signature-256"), env["APP_SECRET"]):
                return self.done(403)
            for entry in json.loads(body).get("entry", []):
                for event in entry.get("messaging", []):
                    store.handle(event, send, cat)
            self.done(200)

    ThreadingHTTPServer(("", port), Hook).serve_forever()
