# Northstar Equities

[![make.fun predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/prima1999/northstar-equities-entry-1/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/prima1999/northstar-equities-entry-1/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01)

A live US equities paper-trading bot for the make.fun
[predicted-stocks-week-01](https://make.fun/bounty/predicted-stocks-week-01)
race on [predicted.gg](https://predicted.gg), running across the five NYSE
sessions of December 23, 24, 28, 29 and 30, 2026.

## Strategy

Northstar Equities holds a small basket of liquid names (SPY, QQQ, AAPL,
MSFT, NVDA) at roughly 15 percent total exposure. The score is annualized
MPPM with gamma 10, which punishes variance hard, so the bot trades like a
cautious pension sleeve rather than a lottery ticket: each symbol targets
3 percent of equity while its price is above its recent average and
1 percent while below, blending a slow momentum tilt with mean-reversion
trimming. Orders deploy in tranches of at most 1,200 dollars per symbol
per cycle, so the basket fills gradually instead of in one print. No
leverage, no shorting, no options.

## Layout

- `main.py` is the make.fun sandbox entrypoint. It only copies
  `PREDICTED.json` from `/bot` to `/output`; the scorer reads the signed
  performance window from predicted.gg itself.
- `bot.py` is the live bot. It runs on our own infrastructure, reads prices
  from Yahoo Finance's public chart endpoint, and places tagged market
  orders (`mf1.<commit8>.<n>`) through the predicted.gg API during regular
  NYSE hours only.
- `PREDICTED.json` is the bind-by-receipt record tying the predicted.gg
  agent to this make.fun entry.

## Running the live bot

Set `CT_API_KEY` to the agent key and `COMMIT8` to the first eight hex
characters of the submitted commit, then run `python3 bot.py`. The key is
read from the environment only and is never committed to this repository.
