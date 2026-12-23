# Quiet Tide Equity — strategy notes

## Objective

Maximize annualized MPPM at gamma=10 over five NYSE sessions and beat the
cash-par floor (MPPM > 0). At gamma=10 the variance penalty is steep, so the
winning shape is small, steady gains with shallow drawdowns — not big bets.
Exposure is therefore a tiny fraction of the $100,000 paper account.

## Universe and signal

- Symbols: SPY, QQQ, AAPL, MSFT, NVDA (liquid, tight spreads).
- Quotes: Yahoo Finance public chart API, 5-minute bars, 2-day range
  (predicted.gg serves no market data; the bot brings its own feed).
- Signal: long only while EMA(9) > EMA(26) on the last 60 closes.
  A trend flip is an exit, not a short.

## Sizing

- Max total exposure ~$4,000; max per position ~$1,200.
- Fractional shares, rounded to 4 decimals; minimum entry budget $200.
- Poll cycle ~60 seconds; no intraday churn beyond the rules below.

## Exits and brakes

- Take-profit +0.35% per position; stop-loss -0.25% per position.
- Daily loss brake: realized today <= -$40 → flatten everything and stop
  for that day (halt is per-date, trading resumes next session).
- Daily profit lock: realized today >= +$60 → flatten and stop for the day,
  banking the gain instead of giving it back to variance.
- Pre-close flatten: all positions sold starting 15 minutes before the
  NYSE close; no new entries after that point. Flat overnight.
- Deadline flatten: everything sold 30 minutes before `DEADLINE_UTC`,
  then the bot stops.

## Session schedule (UTC)

| Date       | Session (UTC)   | Note                    |
|------------|-----------------|-------------------------|
| 2026-12-23 | 14:30 – 21:00   |                         |
| 2026-12-24 | 14:30 – 18:00   | early close 13:00 ET    |
| 2026-12-25 | closed          | Christmas Day           |
| 2026-12-28 | 14:30 – 21:00   |                         |
| 2026-12-29 | 14:30 – 21:00   |                         |
| 2026-12-30 | 14:30 – 21:00   | deadline 22:13 UTC      |

Weekends are closed. Outside these windows the bot only polls and waits.

## Order tagging and state

Every race order carries `client_order_id = mf1.<COMMIT8>.<n>` where the
counter persists in the JSON state file (`STATE_PATH`) alongside realized
P&L per day, the halted date, entry prices and peak equity. The counter is
saved before each order is sent, so a crash can never reuse a tag.
Transient network errors (including 429 with Retry-After) are logged and
retried on the next poll instead of crashing the bot.

## What this bot deliberately does not do

No leverage, no shorts, no options, no overnight holds, no doubling down,
no trading outside NYSE hours, and no position large enough for one bad
print to matter to the week's score.
