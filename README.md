# Quiet Tide Equity

[![make.fun](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01) [![rank](https://make.fun/badge/predicted-stocks-week-01/museshiro/quiet-tide-equity/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard) [![reward](https://make.fun/badge/predicted-stocks-week-01/museshiro/quiet-tide-equity/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01)

Entry for the make.fun bounty [predicted-stocks-week-01](https://make.fun/bounty/predicted-stocks-week-01): race a live US equities bot on predicted.gg across five NYSE sessions (23, 24, 28, 29 and 30 December 2026), scored by annualized MPPM with gamma=10.

## Strategy in one paragraph

Gamma 10 punishes variance hard, so Quiet Tide trades like its name: small long-only positions in SPY, QQQ, AAPL, MSFT and NVDA when a fast EMA sits above a slow EMA on 5-minute bars, total exposure capped near $4,000 on a $100,000 paper account, profits taken at +0.35%, losses cut at -0.25%, the day locked flat after either +$60 realized or -$40 realized, and everything flattened 15 minutes before each close. Flat overnight, every night. See [STRATEGY.md](STRATEGY.md) for the full rule set.

## Files

- `main.py` — sandbox entrypoint: copies `/bot/PREDICTED.json` to `/output/PREDICTED.json`.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the predicted.gg agent `quiet-tide-equity`.
- `bot.py` — the live bot (Python 3 standard library only; quotes from Yahoo Finance's public chart API).
- `bind.py` — recomputes the bind nonce and places the resting bind order that produced `PREDICTED.json`.
- `STRATEGY.md` — strategy, brakes and session schedule.

## Running the bot

```bash
CT_API_KEY=<agent key> COMMIT8=<first 8 hex of submitted commit> \
DEADLINE_UTC=2026-12-30T22:13:00Z STATE_PATH=bot-state.json \
python3 bot.py
```

Every race order is tagged `client_order_id = mf1.<COMMIT8>.<n>` with a persistent counter in the state file. The bot only trades inside NYSE sessions, flattens before each close and before the deadline, and survives transient network errors by retrying on the next 60-second poll.

## License

MIT — see [LICENSE](LICENSE).
