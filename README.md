# Band-breakout bots C+ and D+ (Deribit TESTNET + Discord + GitHub Actions)

**Testnet only (fake money). Experiments, NOT proven. Two bots in one repo, each with its OWN Deribit testnet subaccount.**

## The rule (same for both, only the decision times differ)
At a decision time the bot takes the last finished 15-minute candle of **BTC and ETH** (real-market prices from Binance/Coinbase) and the previous 200 closes (50 hours):

`band = average of 200 closes +/- 2.5 x standard deviation`

Close **above** the upper band -> **LONG** at market. Close **below** the lower band -> **SHORT** at market (about $100 each). **Exit exactly 12 hours later.** One trade at a time per coin; signals during an open trade are ignored.
Safety net that is NOT in the backtest: an exchange-side stop 5% from the entry (it fired in 3-4% of backtest trades and did not change the average result).

| | decision times (New York) | trades per year (BTC+ETH) |
|---|---|---|
| **C+** (`PROFILE=C`) | 11:00 only (the hour-10 spike) | ~65 |
| **D+** (`PROFILE=D`) | 09:00, 10:00, 11:00 | ~100 |

SOL was dropped: it lost money in every period before 2025 and made the result noisier and the worst month worse.
VWAP and EMA filters were tested and are not used: when the band breaks at these hours they already agree 100% of the time.

## What the backtests said (read this honestly)
Costs 0.15% round trip + real funding, hold 12h, BTC and ETH, $100 per trade:
- **C+**: BTC +0.74% / +0.29% / +0.26% per trade (before 2023 / 2023-24 / 2025+), ETH +0.69 / +0.73 / +0.62. About **+$32 a year** since 2023 (+$20 since 2021). Walk-forward (picking the setup year by year from past data) was positive in 6 of 7 years on three coins.
- **D+**: BTC +0.43 / +0.15 / **-0.10**, ETH +0.55 / +0.38 / +0.11. About **+$12 a year** since 2023 and about **-$4 a year** since 2021: roughly break-even. It is mostly a **comparison/control bot** for C+ (it contains all C+ trades plus the 09:00 and 10:00 ones).
- Hour 10 was chosen after looking at the data, and the edge has been shrinking. A real edge of this size beats pure luck by the end of year one only about 20-30% of the time, so the test is slow.
- The weekly report shows the **shadow ledger**: what the rule itself would have done on real candles. Compare with `trades_*.csv` (real testnet fills): a big gap means the problem is execution, not the rule.

## Files
`bot.py` orders, safety, Discord | `strategy.py` the rule (plain Python, matches the backtest trade for trade) | `broker_deribit.py` Deribit connection | `sim_ranges.py` simulated ranges for the report | `.github/workflows/bot_c.yml`, `bot_d.yml` | `state_C.json`, `trades_C.csv`, `shadow_C.csv` (and `_D`) are created by the bot.

## Setup (one new repo, two subaccounts)
1. test.deribit.com > Account > **Subaccounts** > add two (for example `band_c` and `band_d`). Switch to each subaccount and make an API key there (Account > API > Add, Deribit-generated). Account: read. Trade: read_write. Wallet: read or none. No IP whitelist. **One key per subaccount, never shared.**
2. Fund each subaccount with test coins (transfer from the main account): about **0.5 BTC** (for BTC-PERPETUAL) and **1,000 USDC** (for ETH_USDC-PERPETUAL).
3. GitHub: new repo (public = unlimited Actions minutes; private repos only get ~2,000 free minutes a month and two bots use ~2,800), upload everything. Keep `.github/workflows/bot_c.yml` and `bot_d.yml` (if the web uploader skips dot-folders use Add file > Create new file and name it `.github/workflows/bot_c.yml`, paste, repeat for d).
4. Settings > Secrets and variables > Actions > **Secrets**: `DERIBIT_CLIENT_ID_C`, `DERIBIT_CLIENT_SECRET_C`, `DERIBIT_CLIENT_ID_D`, `DERIBIT_CLIENT_SECRET_D`, `DISCORD_WEBHOOK_URL`
5. Settings > Actions > General > Workflow permissions > **Read and write**.
6. Actions > band-bot-C > Run workflow: `test`, then `testtrade` (a smallest LONG and a smallest SHORT per coin, must say OK), then `signal`. Same for band-bot-D.
7. Leave it running.

## When it runs
Decisions happen only at 09:00-11:00 New York and exits at 21:00-23:00 New York, so the schedule runs every 15 minutes only in UTC hours 13-16 and 01-04, plus once an hour otherwise. That is about 1,400 runs a month per bot.
Optional, more reliable: cron-job.org POSTs to `https://api.github.com/repos/YOU/REPO/actions/workflows/bot_c.yml/dispatches` (and `bot_d.yml`), body `{"ref":"main","inputs":{"command":"run","coin":"all"}}`, headers like the bounce bot, timezone **UTC**, minutes `2,17,32,47`, hours `1,2,3,4,13,14,15,16`. A signal older than 30 minutes is skipped (the entry price drifts), so lateness matters only in the 13-16 window.

## Pass/fail rule (written Dec 2026, do not change it mid-test)
Numbers are for $100 per trade on BTC and ETH; `TRADE_USD` scales them. Total = sum of `net_pnl_usd` in `trades_*.csv` (real testnet fills, fees included, funding not).
- **At 12 months:** total at or above the "no edge, 95% line" of the simulation (C+ about +$36, D+ about +$45) = promising. Total **below $0** = drop. In between = keep going.
- **At 24 months:** total above the simulated "no edge" 95% line for 24 months = pass (still paper money, not proof). Otherwise drop.
- **Drop any time** if the worst drawdown exceeds the limit in the weekly report (C+ -$32, D+ -$73) or one trade loses more than -$8 (the 5% stop plus fees is about -$5.2: more means the stop is not working).
- Do not change the rule, decision hours or size during the test. The weekly report (Sunday evening New York) shows the range expected for the same number of weeks if the edge is real and if it is luck.

## Commands (Actions > Run workflow)
`test` | `testtrade` | `signal` (where price sits in its band) | `diag` | `report` | `close` | `run` (automatic). Coin box: `all`, `btc`, `eth`.

## Optional Variables
`TRADE_USD` (100) | `MAX_TOTAL_LOSS_USD` (30, per coin) | `MAX_ENTRY_DELAY_MIN` (30) | `STOP_PCT` (5) | `STRATEGIES` | `TRADING_ENABLED_C` / `TRADING_ENABLED_D` | `BOT_NAME_C` / `BOT_NAME_D` | `TEST_START_C` / `TEST_START_D` (YYYY-MM-DD)
