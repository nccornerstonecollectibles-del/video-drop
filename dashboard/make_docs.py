"""Build the dashboard's documents. Usage: make_docs.py picks=/_blob/x summary=... backtest=... pokemon=..."""
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "dash" / "docs"
INFO = {
    "picks": ("Buy list", "Ranked cards from TCGplayer market prices, copied daily by tcgcsv.com."),
    "summary": ("Headline numbers", "Averages over the backtest dates, and the count of cards that pass today."),
    "backtest": ("Backtest by start date", "Six-month results of the top-ranked fifth against all cards that passed, using only earlier data."),
    "sets": ("Sets", "Value of the singles, top card and average return per pack. Pull rates are counts of opened packs, mostly TCGplayer's."),
    "masters": ("Master sets", "TCGplayer market value of every card in every version, for sets from the last ten years."),
    "master_months": ("Master set values by month", "Today's value worked back by the change in cards priced on both dates."),
    "products": ("Unopened products", "TCGplayer price of each unopened product by set, copied daily by tcgcsv.com."),
    "pokemon": ("12-month change by Pokémon", "Median change of cards that passed the checks a year ago."),
}
OUT.mkdir(parents=True, exist_ok=True)
now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
for k, url in (a.split("=", 1) for a in sys.argv[1:]):
    title, desc = INFO[k]
    doc = {"title": title, "description": desc, "link": "https://tcgcsv.com",
           "source": {"kind": "file", "url": url, "name": f"{k}.csv", "format": "csv"}, "updated": {"at": now, "by": "Card Scout"}}
    (OUT / f"{k}.json").write_text(json.dumps(doc))
(OUT / "meta.json").write_text(json.dumps({"title": "Pokémon card buy list", "lang": "en"}))
(OUT / "index.json").write_text(json.dumps({"text": (ROOT / "dashboard" / "index.html").read_text()}))
print("wrote", OUT)
