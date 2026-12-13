"""Six strategy families = the Strategy Researcher's six sub-agents. Each pitches a fixed grid of parameter sets.
All are long/flat on 1h bars and return (entry, exit, stop_kind, stop_param, breakeven, max_hold)."""
import numpy as np, pandas as pd
from .indicators import sma, ema, rsi, macd
def _b(x): return np.asarray(x.fillna(False),dtype=bool)
def donchian(df,btc,n,m):
    e=df.close>df.high.rolling(n).max().shift(1); x=df.close<df.low.rolling(m).min().shift(1)
    return _b(e),_b(x),"atr",3.0,None,0
def ma_cross(df,btc,f,s):
    F,S=sma(df.close,f),sma(df.close,s); e=(F>S)&(F.shift(1)<=S.shift(1)); x=F<S
    return _b(e),_b(x),"atr",4.0,None,0
def trend_mom(df,btc,n,m):
    cond=(df.close>sma(df.close,n))&(df.close/df.close.shift(m)-1>0); cond=cond.fillna(False)
    e=cond&~cond.shift(1,fill_value=False); x=~cond
    return _b(e),_b(x),"atr",4.0,None,0
def rsi_mr(df,btc,n,lo,hi):
    R=rsi(df.close,n); e=(R<lo)&(df.close>sma(df.close,400)); x=R>hi
    return _b(e),_b(x),"atr",3.0,None,72
def macd_x(df,btc,f,s,g):
    m,sg=macd(df.close,f,s,g); cond=((m>sg)&(m>0)).fillna(False); e=cond&~cond.shift(1,fill_value=False); x=m<sg
    return _b(e),_b(x),"atr",3.0,None,0
def vol_breakout(df,btc,n,k,hold):
    """ENA-style: close above prior N-bar high, volume >= k x prior-24-bar average, BTC bar not down; 1.5% stop -> breakeven at +0.75%."""
    br=(btc.close/btc.open-1).reindex(df.index)
    e=(df.close>df.high.rolling(n).max().shift(1))&(df.volume>=k*df.volume.rolling(24).mean().shift(1))&(br>=0)
    x=df.close<df.low.rolling(n).min().shift(1)
    return _b(e),_b(x),"pct",0.015,0.0075,hold
FAMILIES={
 "donchian":(donchian,[(24,12),(48,24),(72,36),(120,48),(168,72),(240,120)]),
 "ma_cross":(ma_cross,[(12,48),(24,96),(50,200),(24,168),(48,240),(100,400)]),
 "trend_mom":(trend_mom,[(168,48),(200,24),(200,72),(400,168),(500,168),(720,168)]),
 "rsi_mr":(rsi_mr,[(14,25,55),(14,30,60),(7,20,55),(21,30,55),(14,25,70),(7,15,50)]),
 "macd":(macd_x,[(12,26,9),(19,39,9),(24,52,18),(48,104,36),(8,21,5),(36,78,27)]),
 "vol_breakout":(vol_breakout,[(4,2.5,8),(12,2.5,24),(24,2.5,24),(24,3.0,48),(48,2.5,48),(12,3.5,12)]),
}
DESCR={"donchian":"Donchian channel breakout (entry N-bar high, exit M-bar low, 3xATR stop)",
 "ma_cross":"SMA fast/slow golden cross, exit on death cross, 4xATR stop",
 "trend_mom":"Close above SMA(n) and n-bar momentum > 0, 4xATR stop",
 "rsi_mr":"RSI dip-buy in an uptrend (close > SMA400), exit on RSI recovery or 72h, 3xATR stop",
 "macd":"MACD above signal and above zero, exit on MACD < signal, 3xATR stop",
 "vol_breakout":"ENA-style volume breakout: N-bar high + volume >= k x 24h avg + BTC not down; 1.5% stop -> breakeven at +0.75%, time exit"}
def sid(family,params,sym): return f"{family}:{'-'.join(str(p) for p in params)}:{sym}"
def parse(s):
    f,p,sym=s.split(":"); return f,tuple(float(x) if "." in x else int(x) for x in p.split("-")),sym
