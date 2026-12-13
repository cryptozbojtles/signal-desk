# Paper Desk (7 agents, PAPER TRADING ONLY)

Simulated money only: public market data in, simulated fills out. No exchange keys, no order endpoints, no real money. Not financial advice.

- Page: https://cryptozbojtles.github.io/signal-desk/desk.html
- Brief data: https://cryptozbojtles.github.io/signal-desk/brief.json (raw: https://raw.githubusercontent.com/cryptozbojtles/signal-desk/main/paper-desk/state/brief.json)
- Runs hourly at :17 UTC (.github/workflows/paper-desk.yml); the 01:17 UTC run also runs the Strategy Researcher + Validator.
- Kill switch: set paper-desk/state/kill.json to {"kill": true} (flatten + stop) or {"kill": false} (resume). Takes effect on the next hourly run.

Agents: 00 Chief of Staff (brief.json), 01 Market Scout, 02 Strategy Researcher (6 families x 6 parameter sets, 7-test gate, in-sample 70%),
03 Validator (out-of-sample 30% at 1.5x costs), 04 Portfolio Manager (corr>0.7 = one bet, inverse-vol to 12%, max 50%/position),
05 Risk Officer (3x max gross, -10% DD halves, -20% DD flat, -2% day halt, kill), 06 Execution Trader (paper fills, 0.05% fee + 2 bp slippage, 10,000 USD virtual start).
Known simplifications: long/flat only; no margin interest on leveraged cash; stops checked on completed 1h bars.
