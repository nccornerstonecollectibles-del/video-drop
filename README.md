# Card Scout

An agent that finds, prices and tracks Pokemon cards for resale. It follows the three jobs in the @pullpipeline videos
(sourcing, profit tracking, supply deals) and adds a backtested buy list. You approve every message and purchase.

```
pip install -r requirements.txt
python3 -m cardscout daily                                    # sync prices, re-rank, write reports/<date>.md
python3 -m cardscout picks --top 25                           # buy list with the most to pay
python3 -m cardscout deal "Charizard ex 199/165 LP" --ask 220 # verdict, offer range, draft message
python3 -m cardscout buy "Charizard ex 199/165" 200           # record a purchase
python3 -m cardscout sell 1 290 --fees 38.83 --ship 5         # record a sale from lot 1
python3 -m cardscout status                                   # cash, tied up, revenue, net profit
python3 -m cardscout supply toploader Amazon 20 200           # is this supply price a deal?
```

Settings (Pokemon, price range, offer percentages, fees, bankroll) are in `config.toml`.

## Data access

| Source | How it connects | What you do | Cost |
|---|---|---|---|
| TCGplayer | Prices for every card through tcgcsv.com, a public daily copy of its API | Nothing, working now. TCGplayer's terms ban collecting from its own site | Free |
| PriceCharting | Official API token or CSV: yearly units sold, graded prices | Subscribe to Legendary, download the Pokemon CSV, run `import-pricecharting file.csv`. The site refuses automated visits without it | $49 a month (December 2026) |
| eBay live listings | Official Browse API (`ebay` command) | Make a free developer account and create production keys | Free |
| eBay sold prices | Product Research in Seller Hub, about 3 years of history | Look up a card, save the rows as CSV, run `sold file.csv` | Free with Seller Hub |
| Facebook Marketplace | Saved-search alerts, then paste text or a screenshot to the agent | Turn on alerts for "pokemon cards" and similar | Free |

Facebook and eBay both ban scraping, and Facebook bans automated collection outright. Losing the account would end the sourcing channel, so
the agent never does either. eBay's sold-data API exists but is limited to approved partners.

Never paste passwords into a chat or this repo. Keys belong in the environment's secrets.

## How the ranking works

1. Cards of 25 popular Pokemon, $10 to $75, from sets at least 120 days old.
2. Volume screen: TCGplayer publishes no sales counts, but its market price is built from sales, so the share of the
   last 13 weeks in which it moved stands in for volume. A PriceCharting import adds real yearly sales.
3. Signals are weighted by how well they ranked after-cost returns over the following 26 weeks, and dropped if the two halves of
   history disagree. `cardscout/backtest.py` holds the test, `data/evidence.json` the latest result.

It ranks on past behaviour in a mostly rising market. It is not a forecast, and reprints can sink any card.

Price data: thanks to [TCGCSV](https://tcgcsv.com).
