#!/usr/bin/env python3
"""Step 1: universe + data download for Signal Desk.
Crypto: CoinGecko top market cap (stablecoins / wrapped / staked excluded), Yahoo SYMBOL-USD daily (validated vs CoinGecko price),
fallback Binance SYMBOLUSDT klines. Stocks: companiesmarketcap.com global ranking, US exchange listings only (incl. ADRs), Yahoo daily from 2010."""
import json, os, re, time, urllib.request, urllib.error, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
HERE=os.path.dirname(os.path.abspath(__file__)); D=os.path.join(HERE,"data"); os.makedirs(D,exist_ok=True)
UA={"User-Agent":"Mozilla/5.0"}
def cached(url,path,maxage=86400):
    if os.path.exists(path) and time.time()-os.path.getmtime(path)<maxage: return open(path,"rb").read()
    try: raw=get(url)
    except Exception:
        if os.path.exists(path): return open(path,"rb").read()
        raise
    open(path,"wb").write(raw); return raw
def get(url,timeout=20):
    for k in range(5):
        try: return urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=timeout).read()
        except urllib.error.HTTPError as e:
            if e.code==429 and k<4: print("  429 backoff",flush=True); time.sleep(10*(k+1)); continue
            raise
        except Exception:
            if k>=1: raise
            time.sleep(2)
STABLE_SYMS={"U","FIGR_HELOC","USDT","USDC","DAI","FDUSD","USDE","USDS","TUSD","PYUSD","USDD","BUSD","USD0","USDX","FRAX","GHO","RLUSD","USD1","USDY","USDTB","BFUSD","SUSDE","SUSDS","USDF","USDG","EURC","XAUT","PAXG","USYC","BUIDL","USDO","AUSD","LUSD","CRVUSD","USDB","DOLA","EUTBL","USTB","OUSG","USDZ","USDA","USR","DEUSD","USDAI"}
WRAP_SYMS={"WBTC","STETH","WSTETH","WETH","WEETH","EETH","CBBTC","RETH","METH","CBETH","WBETH","BTCB","LBTC","SOLVBTC","JITOSOL","MSOL","BNSOL","STSOL","RSETH","EZETH","TBTC","CLBTC","OSETH","SFRXETH","FRXETH","SWETH","JUPSOL","BBSOL","SAVAX","STKAIDOT","LSETH","PUFETH","UNIBTC","ENZOBTC","SOLVBTC.BBN","BTC.B","WHYPE","KHYPE","STHYPE","WSOL","WTRX","WBNB","WAVAX","WMATIC","WPOL","FBTC","PUMPBTC","BEDROCK","USDT0","WEEth"}
YMAP={"GRAM":"TON11419-USD"}  # Toncoin renamed to Gram; Yahoo keeps the old TON ticker
def crypto_universe(n=50):
    raw=cached("https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=150&page=1",os.path.join(D,"coingecko_markets.json")); cg=json.loads(raw)
    out=[];skipped=[]
    for c in cg:
        s=c["symbol"].upper(); name=c["name"]; low=name.lower()
        stable = s in STABLE_SYMS or (c.get("current_price") and 0.97<c["current_price"]<1.03 and "usd" in (s.lower()+low)) or "usd" in s.lower() and s not in ("BUSD",)
        wrapped = s in WRAP_SYMS or any(w in low for w in ["wrapped","staked","bridged","liquid staking","restaked"]) or low.startswith("lido ") or "lst" in low.split()
        if stable or wrapped: skipped.append(f"{s} ({name}): {'stablecoin' if stable else 'wrapped/staked duplicate'}"); continue
        out.append({"sym":s,"id":c["id"],"name":name,"rank":c["market_cap_rank"],"price":c["current_price"],"mcap":c["market_cap"]})
    return out,skipped
def stock_universe(n=50):
    html=cached("https://companiesmarketcap.com/",os.path.join(D,"companiesmarketcap.html")).decode("utf-8","ignore")
    rows=re.findall(r'<div class="company-name">(.*?)</div><div class="company-code"><span class="rank">\d+</span>([^<]+)</div>',html)
    out=[];skipped=[]
    for name,code in rows:
        code=code.strip(); name=re.sub("<.*?>","",name).strip()
        if re.search(r"\.[A-Z]{1,3}$",code) and code not in ("BRK.B","BRK-B") or re.match(r"^\d",code): skipped.append(f"{code} ({name}): not US-listed"); continue
        if code in ("TCEHY",): skipped.append(f"{code} ({name}): OTC ADR, not exchange-listed"); continue
        code=code.replace(".","-"); out.append({"sym":code,"name":name})
        if len(out)>=n+15: break
    return out,skipped
def yahoo(t,start="2009-06-01"):
    p1=int(pd.Timestamp(start).timestamp()); p2=int(time.time())+86400
    u=f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?period1={p1}&period2={p2}&interval=1d&events=div%2Csplit&includeAdjustedClose=true"
    j=json.loads(get(u))["chart"]["result"][0]
    if "timestamp" not in j: return None
    q=j["indicators"]["quote"][0]; adj=j["indicators"].get("adjclose",[{}])[0].get("adjclose",q["close"])
    df=pd.DataFrame({"open":q["open"],"high":q["high"],"low":q["low"],"close":q["close"],"volume":q["volume"],"adjclose":adj},index=pd.to_datetime(j["timestamp"],unit="s").normalize())
    df=df.dropna(subset=["close","open","high","low"]); df=df[~df.index.duplicated(keep="last")]
    f=(df.adjclose/df.close).fillna(1.0)
    out=pd.DataFrame({"open":df.open*f,"high":df.high*f,"low":df.low*f,"close":df.adjclose.fillna(df.close),"volume":df.volume.fillna(0)})
    out.index.name="date"; return out
def binance(sym):
    rows=[];start=int(pd.Timestamp("2017-01-01").timestamp()*1000)
    while True:
        j=json.loads(get(f"https://api.binance.com/api/v3/klines?symbol={sym}USDT&interval=1d&startTime={start}&limit=1000"))
        if not j: break
        rows+=j; start=j[-1][0]+86400000
        if len(j)<1000: break
    if not rows: return None
    df=pd.DataFrame([[pd.to_datetime(r[0],unit="ms"),float(r[1]),float(r[2]),float(r[3]),float(r[4]),float(r[5])*float(r[4])] for r in rows],columns=["date","open","high","low","close","volume"]).set_index("date")
    return df
if __name__=="__main__":
    asof=dt.date.today().isoformat()
    cu,cskip=crypto_universe(); su,sskip=stock_universe()
    meta={"asof_run":asof,"crypto":[],"stocks":[],"crypto_skipped":cskip,"stocks_skipped":sskip,"crypto_failed":[],"stocks_failed":[]}
    def fresh(p): return os.path.exists(p) and time.time()-os.path.getmtime(p)<6*3600
    def fc(c):
        df=None;src=None
        p=os.path.join(D,f"C_{c['sym']}.csv")
        if fresh(p): return c,pd.read_csv(p,index_col=0,parse_dates=True),"yahoo"
        try:
            df=yahoo(YMAP.get(c["sym"],c["sym"]+"-USD"),start="2014-01-01"); src="yahoo"
            if df is None or len(df)<30 or (pd.Timestamp.today()-df.index[-1]).days>4 or abs(df.close.iloc[-1]/c["price"]-1)>0.15: df=None
        except Exception: df=None
        if df is None:
            try: df=binance(c["sym"]); src="binance"
            except Exception: df=None
            if df is not None and ((pd.Timestamp.today()-df.index[-1]).days>4 or abs(df.close.iloc[-1]/c["price"]-1)>0.15): df=None
        return c,df,src
    def fs(s0):
        p=os.path.join(D,f"S_{s0['sym']}.csv")
        if fresh(p): return s0,pd.read_csv(p,index_col=0,parse_dates=True),"yahoo"
        time.sleep(0.4)
        try: df=yahoo(s0["sym"])
        except Exception: df=None
        return s0,df,"yahoo"
    cres=[];sres=[]
    for c in cu[:75]:
        if sum(1 for r in cres if r[1] is not None)>=50: break
        r=fc(c); cres.append(r); print("C",c["sym"],None if r[1] is None else len(r[1]),flush=True)
    for s0 in su[:62]:
        if sum(1 for r in sres if r[1] is not None and len(r[1])>=30)>=50: break
        r=fs(s0); sres.append(r); print("S",s0["sym"],None if r[1] is None else len(r[1]),flush=True); time.sleep(0.6)
    for c,df,src in cres:
        if len(meta["crypto"])>=50: break
        if df is None: meta["crypto_failed"].append(f"{c['sym']} ({c['name']}): no matching Yahoo/Binance history"); continue
        df.to_csv(os.path.join(D,f"C_{c['sym']}.csv")); c.update(src=src,start=str(df.index[0].date()),end=str(df.index[-1].date()),rows=len(df)); meta["crypto"].append(c)
    for s0,df,_ in sres:
        if len(meta["stocks"])>=50: break
        if df is None or len(df)<30: meta["stocks_failed"].append(f"{s0['sym']} ({s0['name']}): no Yahoo data"); continue
        df.to_csv(os.path.join(D,f"S_{s0['sym']}.csv")); s0.update(start=str(df.index[0].date()),end=str(df.index[-1].date()),rows=len(df)); meta["stocks"].append(s0)
    for b,fn in [("SPY","B_SPY.csv"),("BTC-USD","B_BTC.csv")]:
        df=yahoo(b,start="2009-06-01" if b=="SPY" else "2014-01-01"); df.to_csv(os.path.join(D,fn))
    meta["asof_stocks"]=str(pd.read_csv(os.path.join(D,"B_SPY.csv")).date.iloc[-1])[:10]; meta["asof_crypto"]=str(pd.read_csv(os.path.join(D,"B_BTC.csv")).date.iloc[-1])[:10]
    json.dump(meta,open(os.path.join(D,"universe.json"),"w"),indent=1)
    print("DONE",len(meta["crypto"]),len(meta["stocks"]),meta["asof_stocks"],meta["asof_crypto"])
