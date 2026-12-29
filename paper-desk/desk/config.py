"""Static configuration. Risk limits here are human-only settings."""
import os
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # paper-desk/
STATE=os.environ.get("PAPER_STATE_DIR",os.path.join(ROOT,"state"))
CACHE=os.environ.get("PAPER_CACHE_DIR",os.path.join(ROOT,"cache"))
CRYPTO=["BTC","ETH","SOL","XRP","BNB","DOGE","ADA","LINK","AVAX","LTC","SUI","BCH","DOT","NEAR","ENA"]
STOCKS=["SPY","QQQ"]                      # scout only (daily bars); the desk trades crypto only
YAHOO_MAP={"SUI":"SUI20947-USD","UNI":"UNI7083-USD"}
HISTORY_DAYS=730                          # 1h history used for research (~2 years)
START_EQUITY=10000.0
FEE=0.0005                                # 0.05% per side
SLIP=0.0002                               # 2 bp per side
VALIDATOR_COST_MULT=1.5
IS_FRACTION=0.75                          # first 75% in-sample (research), most recent 25% holdout (validator)
GATE=dict(min_trades=30,min_sharpe=0.8,max_dd=-0.35,min_pf=1.10)
VALID=dict(min_trades=8,min_sharpe=0.5,max_dd=-0.30,min_pf=1.05)
HOLDOUT=dict(min_return=0.0,min_pf=1.0)
PORTFOLIO=dict(target_vol=0.12,max_position=0.50,corr_cap=0.70,vol_lookback_h=24*30,rebalance_band=0.02)
RISK=dict(max_gross=3.0,dd_half=-0.10,dd_flat=-0.20,daily_halt=-0.02)
RESEARCH_HOUR_UTC=1
HOURS_PER_YEAR=24*365
