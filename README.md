# Signal Desk

Live dashboard: https://cryptozbojtles.github.io/signal-desk/

Top-50 crypto + top-50 stocks: backtested indicator signals, refreshed daily by GitHub Actions.

**Signals only. This project places no orders and holds no funds. Not financial advice.** Backtests have survivorship bias and ignore FX fees and tax.

Refresh locally: `python3 refresh.py` (writes signal-desk.html).

## Ask widget
`ask/` holds the instant explainer + "Ask Crypto" GitHub-issue form (ask.js, ask.css, ask_inject.py). It is injected into index.html by build_html.py (daily),
re-injected idempotently by paper-desk/assemble_site.py (hourly) and added to desk.html by paper-desk/build_page.py. Questions arrive as issues labelled `question`.
