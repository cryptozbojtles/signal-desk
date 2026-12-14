# Paper Desk (7 agents, PAPER TRADING ONLY)

Simulated money only: public market data in, simulated fills out. No exchange keys, no order endpoints, no real money. Not financial advice.

- Page: https://cryptozbojtles.github.io/signal-desk/desk.html
- Brief data: https://cryptozbojtles.github.io/signal-desk/brief.json (raw: https://raw.githubusercontent.com/cryptozbojtles/signal-desk/main/paper-desk/state/brief.json)
- Runs hourly (self-chaining loop; GitHub cron as backup): .github/workflows/desk-loop.yml dispatches paper-desk.yml about once an hour; the 01:23 UTC run also runs the Strategy Researcher + Validator.
- Kill switch: set paper-desk/state/kill.json to {"kill": true} (flatten + stop) or {"kill": false} (resume). Takes effect on the next hourly run.

Agents: 00 Chief of Staff (brief.json), 01 Market Scout, 02 Strategy Researcher (6 families x 6 parameter sets, 7-test gate, in-sample 70%),
03 Validator (out-of-sample 30% at 1.5x costs), 04 Portfolio Manager (corr>0.7 = one bet, inverse-vol to 12%, max 50%/position),
05 Risk Officer (3x max gross, -10% DD halves, -20% DD flat, -2% day halt, kill), 06 Execution Trader (paper fills, 0.05% fee + 2 bp slippage, 10,000 USD virtual start).
Known simplifications: long/flat only; no margin interest on leveraged cash; stops checked on completed 1h bars.

## Signal Follower bot (second paper bot, virtual 10,000 USD)
- Code: paper-desk/follower.py (called from run.py every hourly run); state: paper-desk/state/follower/ (state.json, trades.csv, equity.csv, summary.json).
- Follows the Signal Desk winners with the same maths as backtest_sd.py and the same universe (data/universe.json, assets with >= 3 years of history):
  stocks sleeve (50%) = SMA200 + 6-month ROC top 5, 20% of the sleeve each, rebalanced monthly on the first US market day after month-end;
  crypto sleeve (50%) = MACD 19/39/9 on completed daily bars, 1/10 of the sleeve per slot, max 10 (best 6-month ROC if more), checked every run, monthly equal-weight rebalance.
- Fills: latest price +/- 5 bp slippage, 0.1% fee. Stocks only on US market days (completed daily close), crypto at the latest Binance public price.
- Benchmark: 50% SPY / 50% BTC buy & hold from the same start and costs. Honors kill.json by pausing trading (marks still update).
- Paper trading only: no keys, no orders, no custody. Not financial advice.
