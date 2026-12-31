"""python -m cardscout <command>. See .claude/skills/card-scout/SKILL.md for the workflow."""
import argparse
import os
import sys

from . import deals, imports, sync
from .ledger import Ledger


def usd(d):
    return "\n".join(f"  {k.replace('_', ' '):14} ${v:,.2f}" for k, v in d.items())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cardscout")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync", help="download today's prices (once a day)")
    sub.add_parser("daily", help="sync, re-rank, refresh dashboard files and write the trend report")
    p = sub.add_parser("picks", help="rank cards that pass the volume and price screen")
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--flip", action="store_true", help="cards to resell at once instead of holding")
    p = sub.add_parser("deal", help="price a listing; card lines come from the arguments or stdin")
    p.add_argument("cards", nargs="*")
    p.add_argument("--ask", type=float)
    p.add_argument("--ignore-cash", action="store_true")
    p.add_argument("--seller", type=float, help="price the seller just named; prints your next message")
    p.add_argument("--offered", type=float, default=0, help="your last offer, if you made one")
    p = sub.add_parser("buy")
    p.add_argument("item"), p.add_argument("cost", type=float)
    p.add_argument("--qty", type=int, default=1), p.add_argument("--source", default="")
    p = sub.add_parser("sell")
    p.add_argument("lot", type=int), p.add_argument("gross", type=float)
    p.add_argument("--fees", type=float, required=True), p.add_argument("--ship", type=float, required=True)
    p.add_argument("--qty", type=int, default=1), p.add_argument("--channel", default="")
    p = sub.add_parser("listed", help="note that a lot went up for sale, so days to sell can be measured")
    p.add_argument("lot", type=int), p.add_argument("--day", help="YYYY-MM-DD, default today")
    p = sub.add_parser("expense")
    p.add_argument("what"), p.add_argument("amount", type=float)
    sub.add_parser("status", help="cash, money tied up, revenue, net profit, next budget")
    p = sub.add_parser("supply", help="log a supply price; says whether it beats your normal cost")
    p.add_argument("item"), p.add_argument("store"), p.add_argument("pack_price", type=float), p.add_argument("units", type=int)
    p = sub.add_parser("sold", help="summarise a CSV of sold listings")
    p.add_argument("csv")
    p = sub.add_parser("ebay", help="live eBay listings via the official API")
    p.add_argument("query"), p.add_argument("--max", type=float, default=100)
    p = sub.add_parser("hunt", help="find underpriced cards on TCGplayer, and on eBay once keys are set")
    p.add_argument("--top", type=int, default=60, help="ranked cards to search on eBay")
    p = sub.add_parser("alert", help="say what happened with a bargain alert")
    p.add_argument("id", type=int), p.add_argument("result", choices=["bought", "worn", "gone", "passed"]), p.add_argument("--note", default="")
    p = sub.add_parser("leads", help="sort forwarded Marketplace alerts; one alert per line on stdin or in files")
    p.add_argument("files", nargs="*")
    sub.add_parser("packs", help="pack price, singles value and average return for every set")
    sub.add_parser("page", help="run the Facebook Page reply agent (needs a public host)")
    a = ap.parse_args(argv)
    try:
        return run(a)
    except ValueError as e:
        raise SystemExit(f"Not done: {e}")


def run(a):
    if a.cmd == "sync":
        print(sync.daily())
    elif a.cmd == "daily":
        from . import trends
        trends.daily()
    elif a.cmd == "picks":
        from . import score
        print(score.table(score.rank(), a.top, which="flip" if a.flip else "hold"))
    elif a.cmd == "deal":
        text = "\n".join(a.cards) if a.cards else sys.stdin.read()
        cash = None if a.ignore_cash else Ledger().cash()
        ev = deals.evaluate(text, a.ask, cash)
        print(deals.render(ev) if a.seller is None else deals.render_reply(ev, a.seller, a.offered))
    elif a.cmd == "buy":
        L = Ledger()
        print(f"Lot {L.buy(a.item, a.cost, a.qty, a.source)} recorded. Cash left ${L.cash():,.2f}")
    elif a.cmd == "sell":
        print(f"Net profit on this sale ${Ledger().sell(a.lot, a.gross, a.fees, a.ship, a.qty, a.channel):,.2f}")
    elif a.cmd == "listed":
        Ledger().listed(a.lot, a.day)
        print("Recorded.")
    elif a.cmd == "expense":
        Ledger().expense(a.what, a.amount)
        print("Recorded.")
    elif a.cmd == "status":
        L = Ledger()
        print(usd(L.status()))
        for r in L.days_to_sell():
            print(f"  sold after {r['days']:.0f} days: {r['item']}")
        for r in L.inventory():
            print(f"  lot {r['id']}: {r['left_qty']}x {r['item']} (cost ${r['cost'] / r['qty'] * r['left_qty']:.2f}, bought {r['day']}, {'listed ' + r['listed'] if r['listed'] else 'not listed'})")
    elif a.cmd == "supply":
        unit, deal = Ledger().supply_price(a.item, a.store, a.pack_price, a.units)
        print(f"${unit:.3f} each: " + ("DEAL, stock up" if deal else "not low enough to act on"))
    elif a.cmd == "hunt":
        from . import hunt
        lines, day = hunt.tcg_lines()
        print(f"TCGplayer, {day}:\n" + "\n".join(lines) + "\neBay:")
        if not os.environ.get("EBAY_CLIENT_ID"):
            print("- Not searched: no eBay keys yet.")
            return
        for x in hunt.ebay(a.top):
            print(f"- {x['action']} | ${x['landed']:.2f} with postage, {x['share']:.0%} of ${x['value']:.2f} | profit about ${x['profit']:.0f} | "
                  f"{x['title']}\n  {x['url']}")
    elif a.cmd == "alert":
        from . import alerts
        alerts.result(a.id, a.result, a.note)
        print("Recorded.")
    elif a.cmd == "leads":
        from . import leads
        text = "\n".join(open(f, encoding="utf-8").read() for f in a.files) if a.files else sys.stdin.read()
        print(leads.render(leads.triage(text.splitlines())))
    elif a.cmd == "packs":
        from . import packs
        print("\n".join(packs.lines(packs.today())))
    elif a.cmd == "page":
        from . import page
        page.serve()
    elif a.cmd == "sold":
        print(imports.sold_summary(a.csv).round(2).to_string())
    elif a.cmd == "ebay":
        for x in imports.ebay_active(a.query, a.max):
            print(f"${x['price']:.2f}  {x['title']}\n    {x['url']}")
