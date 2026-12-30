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
| eBay live listings | Official Browse API (`hunt`, `ebay` commands) | Join eBay Partner Network and apply for production access. eBay says approval is not guaranteed | Free |
| eBay sold prices | Product Research in Seller Hub, about 3 years of history | Look up a card, save the rows as CSV, run `sold file.csv` | Free with Seller Hub |
| Facebook Marketplace | Saved-search alerts, then paste text or a screenshot to the agent | Turn on alerts for "pokemon cards" and similar | Free |

Facebook and eBay both ban scraping, and Facebook bans automated collection outright. Losing the account would end the sourcing channel, so
the agent never does either. eBay's sold-data API exists but is limited to approved partners.

Never paste passwords into a chat or this repo. Keys belong in the environment's secrets.

## Finding deals and buying through a Page

- `hunt` lists TCGplayer cards whose cheapest listing just dropped, and searches eBay's official API once keys are set. It is
  part of the daily report. Nothing is bought automatically; eBay's user agreement bans agents that order without a person.
- `page` runs a reply agent for a Facebook Page. Sellers write first, it says it is automated, offers 60%, moves to 70% and
  stops at 75% or lower. Photos, unclear cards and lots over the limits in `config.toml` go to a person, as does every agreed
  price. `PAGE_PLAN.md` has the launch steps.

## Liquidity

TCGplayer does not publish listing or sale dates, so selling speed is estimated from daily prices: how often the market price moves. Limits are in `[liquidity]` in `config.toml`. The daily run fills in the last 28 days first. This
filter is not part of the backtest. `listed` and `sell` record real days to sell for your own cards.

## Eras and packs

Cards and sets are split into vintage, mid era and modern by release date (cut-offs in `config.toml`). `packs` shows, per set, the
cheapest pack price, the value of one of every card, and the average return from opening a pack. Returns use measured pull rates in
`pull_rates.toml`, treat cards of one rarity as equally likely, and ignore cards under $1. `data/history/sets.csv` keeps the daily figures.
On the dashboard every unopened product (box, bundle, Elite Trainer Box, loose pack, blister, tin and so on) has its own row and price
under its set; `cardscout/products.py` sorts them into types.
`cardscout/mastersets.py` values a master set (every card, every version) for sets from the last ten years. `data/months` keeps one full
snapshot of card prices a month from February 2024, when the free archive starts.

## Flip now and hold

A flip clears the minimum profit in `[deal]` after fees and postage at today's price, so most are worth $50 or more (`[flip]` in `config.toml`).
Everything else is a hold: `rise_needed` is the price gain it needs first. Bargain alerts are followed up in `data/history/alerts.csv`.

## How the ranking works

1. Every Pokemon and trainer card, $4 and up, from sets at least 120 days old.
2. Volume screen: TCGplayer publishes no sales counts, but its market price is built from sales, so the share of the
   last 13 weeks in which it moved stands in for volume.
3. The weights are learned from the 25 watchlist Pokemon only, then used for every card. Signals are weighted by how well they ranked after-cost returns over the following 26 weeks, and dropped if the two halves of
   history disagree. `cardscout/backtest.py` holds the test, `data/evidence.json` the latest result.

It ranks on past behaviour in a mostly rising market. It is not a forecast, and reprints can sink any card.

Price data: thanks to [TCGCSV](https://tcgcsv.com).
