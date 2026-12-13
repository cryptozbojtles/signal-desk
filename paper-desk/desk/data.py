"""Public market data only (no keys). Crypto 1h: Binance public market-data API (data-api.binance.vision, then api.binance.com),
fallback Yahoo 60m. Stocks daily: Yahoo. Cached as CSV in paper-desk/cache (Actions cache, not committed)."""
import json, os, time, urllib.request, urllib.error
import pandas as pd
from .config import CACHE, HISTORY_DAYS, YAHOO_MAP
UA={"User-Agent":"Mozilla/5.0"}
BINANCE=["https://data-api.binance.vision","https://api.binance.com"]
H=3600_000
def get(url,timeout=20,tries=3):
    err=None
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=timeout).read()
        except urllib.error.HTTPError as e:
            err=e
            if e.code in (451,403,404,400): break
            time.sleep(2*(k+1))
        except Exception as e:
            err=e; time.sleep(2*(k+1))
    raise err
def _binance_1h(sym,start_ms,base):
    rows=[]; t=start_ms
    while True:
        j=json.loads(get(f"{base}/api/v3/klines?symbol={sym}USDT&interval=1h&startTime={t}&limit=1000"))
        if not j: break
        rows+=j; t=j[-1][0]+H
        if len(j)<1000: break
    df=pd.DataFrame([[r[0],float(r[1]),float(r[2]),float(r[3]),float(r[4]),float(r[7])] for r in rows],columns=["t","open","high","low","close","volume"])
    return df
def _yahoo(ticker,interval="60m",rng="730d"):
    j=json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={rng}&interval={interval}"))["chart"]["result"][0]
    q=j["indicators"]["quote"][0]
    df=pd.DataFrame({"t":[int(x)*1000 for x in j["timestamp"]],"open":q["open"],"high":q["high"],"low":q["low"],"close":q["close"],"volume":q["volume"]}).dropna()
    return df
def crypto_1h(sym,now_ms=None):
    """Completed 1h bars (UTC) for SYMUSDT. Returns (DataFrame indexed by bar open time, source)."""
    os.makedirs(CACHE,exist_ok=True)
    now_ms=now_ms or int(time.time()*1000)
    p=os.path.join(CACHE,f"{sym}_1h.csv"); meta_p=p+".src"
    old=None; src_old=open(meta_p).read().strip() if os.path.exists(meta_p) else None
    if os.path.exists(p):
        try: old=pd.read_csv(p)
        except Exception: old=None
    start_full=now_ms-HISTORY_DAYS*86400_000
    df=None; src=None
    for base in BINANCE:
        try:
            st=int(old.t.iloc[-1])+H if (old is not None and len(old) and src_old==base) else start_full
            new=_binance_1h(sym,st,base)
            df=pd.concat([old,new]) if (old is not None and src_old==base) else new
            src=base; break
        except Exception as e:
            continue
    if df is None:
        tk=YAHOO_MAP.get(sym,f"{sym}-USD")
        df=_yahoo(tk); src="yahoo:"+tk
    df=df.drop_duplicates("t",keep="last").sort_values("t")
    df=df[df.t>=start_full]
    df=df[df.t+H<=now_ms]                       # completed bars only
    df.to_csv(p,index=False); open(meta_p,"w").write(src)
    out=df.copy(); out.index=pd.to_datetime(out.t,unit="ms",utc=True); out=out.drop(columns="t")
    return out,src
def latest_prices(syms,fallback):
    """Latest trade prices from Binance public ticker; fallback = last completed 1h close."""
    q=json.dumps([s+"USDT" for s in syms],separators=(",",":"))
    for base in BINANCE:
        try:
            j=json.loads(get(f"{base}/api/v3/ticker/price?symbols={urllib.request.quote(q)}"))
            px={d["symbol"][:-4]:float(d["price"]) for d in j}
            return {s:(px.get(s,fallback.get(s)),"ticker" if s in px else "last_close") for s in syms}
        except Exception: continue
    return {s:(fallback.get(s),"last_close") for s in syms}
def stock_daily(t):
    df=_yahoo(t,"1d","5y"); df.index=pd.DatetimeIndex(pd.to_datetime(df.t,unit="ms",utc=True)).normalize(); return df.drop(columns="t")
