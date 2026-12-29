# "We buy cards" Page

Sellers message the Page first, so automatic replies are allowed. Marketplace chats started from a personal profile are not covered.

## What the agent does
1. Says it is automated, then asks for card names, numbers and condition.
2. Prices the list from the day's TCGplayer data and offers 60% of value.
3. Moves to 70%, then its limit (75% or lower, always leaving $5 profit after fees). Then it stops politely.
4. Passes to a person: photos, unclear cards, any card over $100, any lot over $250, anyone asking for a person, every agreed price.

## Launch steps
| Step | Who |
|---|---|
| Create the Page (category: collectibles store), with a photo and pickup area | Owner |
| In Meta Business Suite, Inbox, Automations: turn on Instant Reply with the text below | Owner |
| Post the text below, and in local groups that allow it | Owner |
| Create a Meta app with Messenger, subscribe the webhook to `messages` | Owner, guided |
| Pass Meta's Business Verification and App Review for `pages_messaging` (needed to message people outside the app's own team) | Owner, guided |
| In Page Settings, Advanced Messaging, set the response method to automated plus people (hybrid) | Owner |
| Pick an always-on host with https, set the four secrets, refresh prices daily, run `python3 -m cardscout page` | Together |
| Send alerts to the owner's phone (today they are only saved in `page.db`) | Agent |
| Trial from a second account before going public | Together |

Start with the Page and Instant Reply. They are free, need no hosting, and show whether sellers write in at all.
Turn off Instant Reply when the agent goes live, or sellers get two answers.

## Meta's rules, read 2026-12-29
- Replies are allowed for 24 hours after a person's message (up to 7 days after they click a message ad).
- Bots must say so where the law requires it; Meta names California. This agent always does.
- Fully automated bots must answer every message. This one hands over to a person, so it must be registered as hybrid.
- Until App Review passes, it can only talk to people with a role on the app, which is enough for a private trial.

## Instant Reply text
> Thanks for reaching out! This is an automatic reply. We buy Pokemon cards for cash. Please send each card's name, number and
> condition, clear front and back photos, and the price you'd like. A person will get back to you with an offer.

## First post
> Selling Pokemon cards? We pay cash for singles, binders and collections. Message us the card names and numbers with a few
> photos and we'll make an offer based on current TCGplayer prices.
