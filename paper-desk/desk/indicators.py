import numpy as np, pandas as pd
def sma(s,n): return s.rolling(n,min_periods=n).mean()
def ema(s,n): return s.ewm(span=n,adjust=False,min_periods=n).mean()
def atr(df,n=14):
    pc=df.close.shift(1)
    tr=pd.concat([df.high-df.low,(df.high-pc).abs(),(df.low-pc).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/n,adjust=False,min_periods=n).mean()
def rsi(s,n=14):
    d=s.diff(); up=d.clip(lower=0).ewm(alpha=1/n,adjust=False,min_periods=n).mean(); dn=(-d.clip(upper=0)).ewm(alpha=1/n,adjust=False,min_periods=n).mean()
    return 100-100/(1+up/dn.replace(0,np.nan))
def hurst(close,max_lag=100):
    """Hurst exponent from the scaling of lagged log-price differences (std ~ lag^H)."""
    x=np.log(np.asarray(close,dtype=float)); x=x[np.isfinite(x)]
    if len(x)<max_lag*3: return float("nan")
    lags=np.arange(2,max_lag); tau=np.array([np.std(x[l:]-x[:-l]) for l in lags])
    m=tau>0
    return float(np.polyfit(np.log(lags[m]),np.log(tau[m]),1)[0])
def macd(s,f,sl,sig):
    m=ema(s,f)-ema(s,sl); return m,ema(m,sig)
