#!/usr/bin/env python3
"""Signal Follower bot - PAPER TRADING ONLY (virtual money, public market data, no keys, no orders, no custody).
Follows the Signal Desk's two winning strategies with its own virtual 10,000 USD (state in paper-desk/state/follower/):
  Stocks sleeve (50%): "SMA200 + 6m ROC, top 5"  = close > SMA200 and 6-month ROC > 0, take the 5 strongest, 1/5 of the sleeve each,
                       rebalanced MONTHLY (backtest_sd.py: month_ends(), signals at the month-end close).
  Crypto sleeve (50%): "MACD 19/39/9 [1/10, max 10]" = long while MACD(19,39) > its 9-EMA signal and > 0 on completed daily bars,
                       1/10 of the sleeve per position, at most 10 (if more are on, the 10 with the best 6-month ROC), checked every run,
                       plus a monthly equal-weight rebalance (same as the backtest engine).
Universes: data/universe.json (same lists the Signal Desk uses; assets with < 3 years of history are excluded, as in its backtest).
Fills: latest price +/- 5 bp slippage, 0.1% fee. Stocks use completed US daily closes; crypto uses the latest Binance price.
Usage: python paper-desk/follower.py   (also called by run.py every hourly run)"""
import os, sys, json, csv, math, time, urllib.request, urllib.error, urllib.parse, http.cookiejar
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
from desk import config as C
FD=os.path.join(C.STATE,"follower")
UNIVERSE=os.path.join(os.path.dirname(HERE),"data","universe.json")
START_EQUITY=10000.0; SPLIT={"stocks":0.5,"crypto":0.5}
FEE=0.001; SLIP=0.0005                       # 0.1% fee + 5 bp slippage per side
STOCK_K=5; CRYPTO_CAP=10; LOOK=126; MACD=(19,39,9); MIN_YEARS=3
PP_STOCK_THRESH=0.20; PP_STOCK_ATR_MULT=2.1  # daily profit-protection on stocks sleeve (OOS Sharpe 0.77->0.86, MaxDD -54.5%->-32.3%)
PEAD_BOOST=0.05; PEAD_DAYS=60                # post-earnings drift tilt: +5% 6m ROC boost on EPS beat within 60d (OOS Sharpe 0.86->0.92, MaxDD -32.3%->-27.7%)
UA={"User-Agent":"Mozilla/5.0"}
BIN=["https://data-api.binance.vision","https://api.binance.com"]
YMAP={"GRAM":"TON11419-USD","SUI":"SUI20947-USD","UNI":"UNI7083-USD"}
TRADE_COLS=["time_utc","sleeve","symbol","name","side","qty","price","ref_price","value","fee","slippage_cost","realized_pnl","reason"]
EQ_COLS=["time_utc","equity","stocks","crypto","bench","spy","btc"]
def iso(ts=None): return (pd.Timestamp.now("UTC") if ts is None else pd.Timestamp(ts)).strftime("%Y-%m-%dT%H:%M:%SZ")
def P(n): return os.path.join(FD,n)
def jload(n,default=None):
    try: return json.load(open(P(n)))
    except Exception: return default
def jsave(n,obj):
    os.makedirs(FD,exist_ok=True)
    def d(x):
        if isinstance(x,(np.floating,)): return float(x)
        if isinstance(x,(np.integer,)): return int(x)
        if isinstance(x,(np.bool_,)): return bool(x)
        return str(x)
    s=json.dumps(obj,indent=1,default=d)
    open(P(n),"w").write(s)
def rows(n):
    try: return list(csv.DictReader(open(P(n))))
    except Exception: return []
def append_rows(n,cols,rs):
    os.makedirs(FD,exist_ok=True); new=not os.path.exists(P(n))
    with open(P(n),"a",newline="") as f:
        w=csv.writer(f)
        if new: w.writerow(cols)
        for r in rs: w.writerow([r.get(c,"") for c in cols])
def get(url,timeout=25,tries=4):
    err=None
    for k in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url,headers=UA),timeout=timeout).read()
        except urllib.error.HTTPError as e:
            err=e
            if e.code in (400,403,404,451): break
            time.sleep(3*(k+1) if e.code!=429 else 8*(k+1))
        except Exception as e: err=e; time.sleep(2*(k+1))
    raise err
# ---------------- data (public, no keys) ----------------
def yahoo_daily(t,rng="2y"):
    j=json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range={rng}&interval=1d&events=div%2Csplit&includeAdjustedClose=true"))["chart"]["result"][0]
    ts=j.get("timestamp")
    if not ts: return None,j.get("meta",{})
    q=j["indicators"]["quote"][0]; adj=(j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
    df=pd.DataFrame({"open":q["open"],"high":q["high"],"low":q["low"],"close":q["close"],"adj":adj},index=pd.to_datetime(ts,unit="s").normalize()).dropna(subset=["close"])
    for col in ("open","high","low","adj"): df[col]=df[col].fillna(df["close"])
    df=df[~df.index.duplicated(keep="last")]
    return df,j.get("meta",{})
def us_complete(df,now):
    """Drop a still-forming US daily bar (today's date in New York before 16:15 ET)."""
    et=now.tz_convert("America/New_York")
    if len(df) and df.index[-1].date()==et.date() and et.hour*60+et.minute<16*60+15: return df.iloc[:-1]
    return df
def binance_ticker():
    for b in BIN:
        try: return b,{x["symbol"]:float(x["price"]) for x in json.loads(get(b+"/api/v3/ticker/price",tries=2))}
        except Exception: continue
    return None,{}
def binance_daily(base,sym,now_ms):
    j=json.loads(get(f"{base}/api/v3/klines?symbol={sym}USDT&interval=1d&limit=1000"))
    j=[r for r in j if r[6]<now_ms]            # completed UTC daily bars only
    if len(j)<60: return None
    return pd.DataFrame({"close":[float(r[4]) for r in j]},index=pd.to_datetime([r[0] for r in j],unit="ms").normalize())
def load_universe():
    U=json.load(open(UNIVERSE))
    def ok(a,asof): return pd.Timestamp(a["start"])<=pd.Timestamp(asof)-pd.Timedelta(days=365*MIN_YEARS)
    st=[a for a in U["stocks"] if ok(a,U["asof_stocks"])]; cr=[a for a in U["crypto"] if ok(a,U["asof_crypto"])]
    return U,st,cr
def fetch_crypto(cr,now,held,issues):
    base,tick=binance_ticker(); now_ms=int(now.timestamp()*1000); out={}
    def one(a):
        s=a["sym"]
        if base and s+"USDT" in tick:
            try:
                df=binance_daily(base,s,now_ms)
                if df is not None: return s,dict(df=df,px=tick[s+"USDT"],src="binance")
            except Exception: pass
        try:
            df,meta=yahoo_daily(YMAP.get(s,s+"-USD"),"3y"); time.sleep(0.25)
            if df is None or len(df)<200: return s,None
            df=df[df.index<now.tz_localize(None).normalize()]          # completed UTC days only
            px=float(meta.get("regularMarketPrice") or df.close.iloc[-1])
            ref=a.get("price")
            if s not in held and ref and abs(df.close.iloc[-1]/ref-1)>0.30: issues.append(f"{s}: Yahoo price differs >30% from CoinGecko reference, skipped"); return s,None
            return s,dict(df=df[["close"]],px=px,src="yahoo")
        except Exception as e: issues.append(f"{s}: no data ({str(e)[:60]})"); return s,None
    with ThreadPoolExecutor(6) as ex:
        for s,v in ex.map(one,cr):
            if v is not None: out[s]=v
    return out
def fetch_stocks(stk,issues):
    out={}
    for a in stk:
        s=a["sym"]
        try: df,_=yahoo_daily(s,"2y")
        except Exception as e: issues.append(f"{s}: no data ({str(e)[:60]})"); df=None
        if df is not None and len(df)>=200: out[s]=df
        time.sleep(0.3)
    return out
def fetch_stock_earnings(syms,issues):
    """Fetch next earnings date and latest EPS surprise from Yahoo quoteSummary (free, no key).
    Falls back gracefully to {} on any error so the desk never stalls."""
    out={}
    try:
        yh={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
        cj=http.cookiejar.CookieJar(); op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        try: op.open(urllib.request.Request("https://fc.yahoo.com",headers=yh),timeout=10)
        except Exception: pass
        crumb=op.open(urllib.request.Request("https://query2.finance.yahoo.com/v1/test/getcrumb",headers=yh),timeout=10).read().decode().strip()
        if not crumb: return out
        def one(sym):
            u=f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{urllib.parse.quote(sym)}?modules=calendarEvents,earningsHistory&crumb={urllib.parse.quote(crumb)}"
            try:
                j=json.loads(op.open(urllib.request.Request(u,headers=yh),timeout=12).read().decode())["quoteSummary"]["result"][0]
                cal=(j.get("calendarEvents") or {}).get("earnings") or {}
                nxt=[x.get("fmt") for x in (cal.get("earningsDate") or []) if x.get("fmt")]
                call_dt=[x.get("fmt") for x in (cal.get("earningsCallDate") or []) if x.get("fmt")]
                hist=(j.get("earningsHistory") or {}).get("history") or []
                last_h=hist[-1] if hist else {}
                sp=(last_h.get("surprisePercent") or {}).get("raw")
                q=(last_h.get("quarter") or {}).get("fmt")
                last_dt=call_dt[0] if call_dt else (str((pd.Timestamp(q)+pd.Timedelta(days=35)).date()) if q else None)
                sp_pct=round(float(sp)*100.0,2) if sp is not None else None
                return sym,dict(next_earnings=nxt[0] if nxt else None,is_estimate=cal.get("isEarningsDateEstimate"),
                                last_earnings=last_dt,last_quarter=q,eps_surprise_pct=sp_pct,beat=(sp_pct>0 if sp_pct is not None else None))
            except Exception:
                return sym,None
        with ThreadPoolExecutor(6) as ex:
            for sym,v in ex.map(one,syms):
                if v is not None: out[sym]=v
    except Exception as e:
        issues.append(f"earnings lookup skipped ({str(e)[:60]})")
    return out
# ---------------- signals (same maths as backtest_sd.py) ----------------
def sma(x,n): return x.rolling(n,min_periods=n).mean()
def stock_ranking(frames,cut=None,earnings=None):
    """SMA200 + 6m ROC + PEAD tilt top-K: close>SMA200 and ROC(126)>0, ranked by ROC + PEAD_BOOST if EPS beat within PEAD_DAYS."""
    earnings=earnings or {}; rows_=[]
    for s,df in frames.items():
        d=df if cut is None else df[df.index<=cut]
        c=d.adj
        if len(c)<LOOK+1 or c.notna().sum()<200: continue
        s200=sma(c,200).iloc[-1]; roc=c.iloc[-1]/c.iloc[-1-LOOK]-1
        if not np.isfinite(s200) or not np.isfinite(roc): continue
        asof_dt=d.index[-1]; above=bool(c.iloc[-1]>s200); ei=earnings.get(s) or {}
        boost=0.0
        if above and roc>0 and ei.get("beat") is True and ei.get("last_earnings"):
            try:
                age=(asof_dt-pd.Timestamp(ei["last_earnings"])).days
                if 0<age<=PEAD_DAYS: boost=PEAD_BOOST
            except Exception: pass
        rows_.append(dict(sym=s,roc=float(roc),score=float(roc+boost),pead_boost=float(boost),above=above,
                          asof=str(asof_dt.date()),close=float(c.iloc[-1]),sma200=float(s200),
                          next_earnings=ei.get("next_earnings"),last_earnings=ei.get("last_earnings"),eps_surprise_pct=ei.get("eps_surprise_pct")))
    rows_.sort(key=lambda r:-r["score"])
    ok=[r for r in rows_ if r["above"] and r["roc"]>0]
    for i,r in enumerate(rows_,1): r["rank"]=i
    return ok[:STOCK_K],rows_,ok
def crypto_signals(frames,held=None):
    """MACD 19/39/9 long when MACD>signal and MACD>0 (completed daily bars); new buys require 6m ROC > 0; existing holdings exit only on normal MACD rule; cap 10 by 6m ROC."""
    held=set(held or ()); f,s,g=MACD; rows_=[]
    for sym,v in frames.items():
        c=v["df"].close
        if len(c)<200: continue
        m=c.ewm(span=f,adjust=False,min_periods=f).mean()-c.ewm(span=s,adjust=False,min_periods=s).mean(); sg=m.ewm(span=g,adjust=False).mean()
        on=bool((m.iloc[-1]>sg.iloc[-1]) and (m.iloc[-1]>0)); roc=float(c.iloc[-1]/c.iloc[-1-LOOK]-1) if len(c)>LOOK else float("nan")
        mom_ok=bool(np.isfinite(roc) and roc>0)
        rows_.append(dict(sym=sym,on=on,roc=roc,mom_ok=mom_ok,macd=float(m.iloc[-1]),signal=float(sg.iloc[-1]),asof=str(c.index[-1].date())))
    on=[r for r in rows_ if r["on"] and (r["sym"] in held or r["mom_ok"])]
    on.sort(key=lambda r:-(r["roc"] if np.isfinite(r["roc"]) else -1e9))
    return on[:CRYPTO_CAP],on,rows_
def stock_profit_protect(S,sfr,now,tr):
    """Daily profit-protection check on open stock positions (completed US daily bars).
    Armed once peak close >= +20% above avg_cost while still in profit (close > avg_cost).
    Signals: (a) trailing stop: close <= peak - 2.1*ATR(14); (b) close < SMA(20);
    (c) momentum fade: RSI(14) was > 70 and < 65, OR MACD(12,26,9) histogram fell 3 bars in a row.
    First warning sells 50%; distinct second warning or trailing stop sells the rest."""
    for s in list(S["positions"]):
        df=sfr.get(s)
        if df is None or len(df)<35: continue
        p=S["positions"][s]; c=df["close"]; px=float(c.iloc[-1]); asof=str(df.index[-1].date())
        entry_dt=pd.Timestamp(p["entry_utc"]).tz_localize(None).normalize()
        sub=c[c.index>=entry_dt]
        d=c.diff(); up=d.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean(); dn=(-d.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
        r14=100-100/(1+up/dn.replace(0,np.nan))
        if "peak_close" not in p: p["peak_close"]=float(max(p["avg_cost"],sub.max() if len(sub) else px))
        else: p["peak_close"]=float(max(p["peak_close"],px))
        if "rsi_ob" not in p:
            rsub=r14[r14.index>=entry_dt].dropna()
            p["rsi_ob"]=bool(len(rsub) and (rsub>70.0).any())
        rv=float(r14.iloc[-1]) if np.isfinite(r14.iloc[-1]) else float("nan")
        if np.isfinite(rv) and rv>70.0: p["rsi_ob"]=True
        p.setdefault("pp_stage",0); p.setdefault("pp_sigs",[])
        if p["peak_close"]/p["avg_cost"]-1.0<PP_STOCK_THRESH or px<=p["avg_cost"]: continue
        pc=c.shift(1); tr_hl=np.maximum(df["high"]-df["low"],np.maximum((df["high"]-pc).abs(),(df["low"]-pc).abs()))
        atr14=tr_hl.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
        s20=sma(c,20)
        ml=c.ewm(span=12,adjust=False,min_periods=12).mean()-c.ewm(span=26,adjust=False,min_periods=26).mean()
        hist=ml-ml.ewm(span=9,adjust=False,min_periods=9).mean()
        av=float(atr14.iloc[-1]) if np.isfinite(atr14.iloc[-1]) else float("nan")
        s20v=float(s20.iloc[-1]) if np.isfinite(s20.iloc[-1]) else float("nan")
        sig_trail=np.isfinite(av) and (px<=p["peak_close"]-PP_STOCK_ATR_MULT*av)
        sig_sma=np.isfinite(s20v) and (px<s20v)
        sig_rsi=bool(p["rsi_ob"]) and np.isfinite(rv) and (rv<65.0)
        sig_h3d=len(hist)>=4 and bool(hist.iloc[-1]<hist.iloc[-2]<hist.iloc[-3]<hist.iloc[-4])
        sig_mom=sig_rsi or sig_h3d
        reasons=[]
        if sig_trail: reasons.append(f"trailing stop ({PP_STOCK_ATR_MULT}xATR from peak {p['peak_close']:.2f})")
        if sig_sma: reasons.append(f"close < SMA20 ({s20v:.2f})")
        if sig_rsi: reasons.append(f"RSI14 faded <65 ({rv:.1f})")
        if sig_h3d: reasons.append("MACD histogram fell 3 bars")
        act=None
        if sig_trail: act="all"
        elif sig_sma or sig_mom:
            fired=[]
            if sig_sma: fired.append("sma20")
            if sig_mom: fired.append("momentum")
            if p["pp_stage"]==0:
                if len(fired)>=2: act="all"
                else: p["pp_stage"]=1; p["pp_sigs"]=fired; act="half"
            elif any(x not in p["pp_sigs"] for x in fired):
                act="all"
        if act=="half":
            do_sell(S,"stocks",s,p["qty"]*0.5,px,f"SELL {s} (50%): profit-protection warning ({', '.join(reasons)}); gain {pct(px/p['avg_cost']-1)}, peak {pct(p['peak_close']/p['avg_cost']-1)}; daily bar {asof}",now,tr)
        elif act=="all":
            do_sell(S,"stocks",s,p["qty"],px,f"SELL {s} (100%): profit-protection exit ({', '.join(reasons)}); gain {pct(px/p['avg_cost']-1)}, peak {pct(p['peak_close']/p['avg_cost']-1)}; daily bar {asof}",now,tr)
# ---------------- paper execution ----------------
def sleeve_equity(sl): return sl["cash"]+sum(p["qty"]*p.get("last_px",p["avg_cost"]) for p in sl["positions"].values())
def do_buy(sl,sleeve,sym,name,spend,ref,reason,now,tr):
    spend=min(spend,sl["cash"])
    if spend<5 or not ref or ref<=0: return False
    pf=ref*(1+SLIP); qty=spend/(pf*(1+FEE)); fee=qty*pf*FEE; cost=qty*pf+fee; sl["cash"]-=cost
    p=sl["positions"].get(sym)
    if p: nq=p["qty"]+qty; p["avg_cost"]=(p["qty"]*p["avg_cost"]+cost)/nq; p["qty"]=nq
    else: p=sl["positions"][sym]=dict(qty=qty,avg_cost=cost/qty,entry_utc=iso(now),name=name,peak_close=ref,pp_stage=0,pp_sigs=[],rsi_ob=False)
    p["last_px"]=ref; p["last_px_utc"]=iso(now)
    tr.append(dict(time_utc=iso(now),sleeve=sleeve,symbol=sym,name=name,side="BUY",qty=qty,price=pf,ref_price=ref,value=qty*pf,fee=fee,slippage_cost=qty*(pf-ref),realized_pnl="",reason=reason)); return True
def do_sell(sl,sleeve,sym,qty,ref,reason,now,tr):
    p=sl["positions"].get(sym)
    if not p or qty<=0: return False
    qty=min(qty,p["qty"]); pf=ref*(1-SLIP); gross=qty*pf; fee=gross*FEE; sl["cash"]+=gross-fee; real=gross-fee-qty*p["avg_cost"]
    p["qty"]-=qty
    if p["qty"]<=1e-12: del sl["positions"][sym]
    tr.append(dict(time_utc=iso(now),sleeve=sleeve,symbol=sym,name=p.get("name",sym),side="SELL",qty=qty,price=pf,ref_price=ref,value=gross,fee=fee,slippage_cost=qty*(ref-pf),realized_pnl=real,reason=reason)); return True
def pct(x): return f"{x*100:+.1f}%"
# ---------------- one run ----------------
def next_us_trading_day_expected(d):
    d=pd.Timestamp(d)
    while d.weekday()>=5 or (d.month,d.day) in ((1,1),(7,4),(12,25),(6,19)): d+=pd.Timedelta(days=1)
    return d
def run():
    t0=time.time(); now=pd.Timestamp.now("UTC"); os.makedirs(FD,exist_ok=True)
    U,stk,cr=load_universe(); names={a["sym"]:a.get("name",a["sym"]) for a in U["stocks"]+U["crypto"]}
    issues=[]; st=jload("state.json"); first=st is None
    kill=False
    try: kill=bool(json.load(open(os.path.join(C.STATE,"kill.json"))).get("kill"))
    except Exception: pass
    held_c=set(st["sleeves"]["crypto"]["positions"]) if st else set()
    crypto=fetch_crypto(cr,now,held_c,issues)
    try: spy,_=yahoo_daily("SPY","3mo"); spy=us_complete(spy,now)
    except Exception as e: spy=None; issues.append("SPY: "+str(e)[:80])
    if "BTC" not in crypto or spy is None or not len(spy):
        issues.append("BTC or SPY unavailable: follower skipped this run")
        if first: print("follower: cannot start yet:",issues[-3:]); return None
        st["issues"]=issues[-20:]; st["last_run_utc"]=iso(now); jsave("state.json",st); write_summary(st,names,now); return st
    btc_px=crypto["BTC"]["px"]; spy_date=str(spy.index[-1].date()); spy_px=float(spy.close.iloc[-1])
    tr=[]
    # stocks data: refetch only when a new completed daily bar exists
    sfr=None; need_stocks=first or spy_date>st["stocks_asof"]
    if need_stocks:
        sfr=fetch_stocks(stk,issues)
        sfr={s:us_complete(df,now) for s,df in sfr.items()}
        if len(sfr)<max(40,int(len(stk)*0.85)):
            issues.append(f"only {len(sfr)}/{len(stk)} stocks fetched; stock update postponed")
            if first: print("follower: cannot start yet:",issues[-3:]); return None
            sfr=None
    if first:
        asof=max(df.index[-1] for df in sfr.values()); asof_s=str(asof.date())
        half=START_EQUITY*SPLIT["stocks"]
        st=dict(version=1,start_utc=iso(now),start_equity=START_EQUITY,split=SPLIT,params=dict(fee=FEE,slippage=SLIP,stock_k=STOCK_K,crypto_cap=CRYPTO_CAP,macd=list(MACD),roc_days=LOOK,min_history_years=MIN_YEARS),
                universe=dict(stocks=[a["sym"] for a in stk],crypto=[a["sym"] for a in cr],universe_asof_stocks=U["asof_stocks"],universe_asof_crypto=U["asof_crypto"]),
                stocks_asof=asof_s,
                sleeves=dict(stocks=dict(cash=START_EQUITY*SPLIT["stocks"],positions={},last_rebalance_month=str(asof.to_period("M"))),
                             crypto=dict(cash=START_EQUITY*SPLIT["crypto"],positions={},last_rebalance_month=str(now.tz_localize(None).to_period("M")))),
                bench=None,issues=[])
        sq=START_EQUITY*SPLIT["stocks"]; cq=START_EQUITY*SPLIT["crypto"]
        sp_=spy_px*(1+SLIP); bp_=btc_px*(1+SLIP)
        st["bench"]=dict(spy_qty=sq/(sp_*(1+FEE)),btc_qty=cq/(bp_*(1+FEE)),spy_entry=sp_,btc_entry=bp_,spy_px=spy_px,btc_px=btc_px,spy_date=spy_date,
                         note="50/50 SPY/BTC buy-and-hold from the same start, same 0.1% fee + 5 bp slippage at entry")
        append_rows("equity.csv",EQ_COLS,[dict(time_utc=iso(now),equity=START_EQUITY,stocks=START_EQUITY*SPLIT["stocks"],crypto=START_EQUITY*SPLIT["crypto"],bench=START_EQUITY,spy=spy_px,btc=btc_px)])
    S=st["sleeves"]["stocks"]; Cr=st["sleeves"]["crypto"]
    # ---- stocks sleeve ----
    watch_s=st.get("watch_stocks")
    if sfr is not None:
        earn=fetch_stock_earnings(list(sfr.keys()),issues)
        if earn: st["stock_earnings"]=earn
        else: earn=st.get("stock_earnings") or {}
        top,table,ok=stock_ranking(sfr,earnings=earn); watch_s=dict(asof=str(max(df.index[-1] for df in sfr.values()).date()),top=table[:10],selected=[r["sym"] for r in top],qualifying=len(ok),ranked=len(table))
        last_bar=max(df.index[-1] for df in sfr.values())
        for s,p in S["positions"].items():
            if s in sfr: p["last_px"]=float(sfr[s].close.iloc[-1]); p["last_px_utc"]=str(sfr[s].index[-1].date())
        mon_now=str(last_bar.to_period("M")); due=(not first) and mon_now>S["last_rebalance_month"]
        if first or due:
            if due:
                cut=last_bar.to_period("M").start_time-pd.Timedelta(days=1); top,table,ok=stock_ranking(sfr,cut,earnings=earn); sig_asof=table[0]["asof"] if table else str(cut.date())
            else: sig_asof=watch_s["asof"]
            rank={r["sym"]:r for r in table}; sel=[r["sym"] for r in top]; px={s:float(sfr[s].close.iloc[-1]) for s in sfr}
            if not kill:
                for s in list(S["positions"]):
                    if s in sel or s not in px: continue
                    r=rank.get(s)
                    why=("fell below the SMA200 trend filter" if r and not r["above"] else "6-month momentum turned negative" if r and r["roc"]<=0 else f"slipped out of the top {STOCK_K} by 6-month momentum (now rank #{r['rank']})" if r else "no longer in the eligible universe")
                    do_sell(S,"stocks",s,S["positions"][s]["qty"],px[s],f"SELL {s}: {why}; monthly rebalance using closes to {sig_asof}",now,tr)
                E=sleeve_equity(S); slot=E/STOCK_K
                for s in sel:
                    r=rank[s]; pt=(f", +{int(PEAD_BOOST*100)}% post-earnings drift tilt (EPS beat {r['eps_surprise_pct']:+.1f}%)" if r.get("pead_boost",0)>0 and r.get("eps_surprise_pct") is not None else f", +{int(PEAD_BOOST*100)}% post-earnings drift tilt" if r.get("pead_boost",0)>0 else ""); why=f"entered top {STOCK_K} by 6-month momentum ({pct(r['roc'])}{pt}, rank #{r['rank']} of {len(table)} ranked), above SMA200"
                    if s in S["positions"]:
                        p=S["positions"][s]; p["pp_stage"]=0; p["pp_sigs"]=[]; val=p["qty"]*px[s]; diff=slot-val
                        if diff>max(5,slot*0.02): do_buy(S,"stocks",s,names.get(s,s),diff,px[s],f"BUY {s}: monthly rebalance, topped up to 1/{STOCK_K} of the stocks sleeve ({STOCK_K} slots, {100/STOCK_K:.0f}% each); still top {STOCK_K} ({pct(r['roc'])}, above SMA200)",now,tr)
                        elif -diff>max(5,slot*0.02): do_sell(S,"stocks",s,-diff/px[s],px[s],f"SELL {s}: monthly rebalance, trimmed back to 1/{STOCK_K} of the stocks sleeve; still top {STOCK_K} ({pct(r['roc'])}, above SMA200)",now,tr)
                    else:
                        do_buy(S,"stocks",s,names.get(s,s),slot,px[s],f"BUY {s}: "+why+(f". Initial portfolio built from the latest closing signals ({sig_asof})" if first else f"; monthly rebalance using closes to {sig_asof}"),now,tr)
            S["last_rebalance_month"]=mon_now
        elif not kill:
            stock_profit_protect(S,sfr,now,tr)
        S["last_signal_asof"]=watch_s["asof"]
        st["stocks_asof"]=str(last_bar.date()); st["watch_stocks"]=watch_s
    for p_ in S["positions"].values():     # stock marks are completed US daily closes: label them with the bar date, not the run time
        if str(p_.get("last_px_utc","")).endswith("Z"): p_["last_px_utc"]=st["stocks_asof"] if first or sfr is not None else p_["last_px_utc"]
    # ---- crypto sleeve ----
    csel,con,crows=crypto_signals(crypto,held=Cr["positions"].keys()); cr_by={r["sym"]:r for r in crows}; selsyms=[r["sym"] for r in csel]; pxc={s:v["px"] for s,v in crypto.items()}
    for s,p in Cr["positions"].items():
        if s in pxc: p["last_px"]=pxc[s]; p["last_px_utc"]=iso(now)
    mon_c=str(now.tz_localize(None).to_period("M")); rebal_c=(not first) and mon_c>Cr["last_rebalance_month"]
    asof_c=crows[0]["asof"] if crows else "?"
    if not kill:
        for s in list(Cr["positions"]):
            r=cr_by.get(s)
            if r is None or s not in pxc: continue             # no data this run: hold, never sell blind
            if s not in selsyms:
                why=("MACD 19/39/9 turned off (MACD fell below its signal line or below zero)" if not r["on"] else f"bumped out of the {CRYPTO_CAP}-position cap by stronger 6-month momentum")
                do_sell(Cr,"crypto",s,Cr["positions"][s]["qty"],pxc[s],f"SELL {s}: {why}; daily bar {r['asof']}",now,tr)
        E=sleeve_equity(Cr); slot=E/CRYPTO_CAP
        for s in selsyms:
            if s not in pxc: continue
            r=cr_by[s]
            if s not in Cr["positions"]:
                if not r.get("mom_ok"): continue
                capn=f", ranked in the top {CRYPTO_CAP} by 6-month momentum ({pct(r['roc'])}, > 0)" if len(con)>CRYPTO_CAP else f", 6-month momentum {pct(r['roc'])} (> 0)"
                do_buy(Cr,"crypto",s,names.get(s,s),slot,pxc[s],f"BUY {s}: MACD 19/39/9 is on (MACD above its signal line and above zero){capn}; slot 1/{CRYPTO_CAP} of the crypto sleeve"+(f". Initial portfolio built from today's signals (daily bar {r['asof']})" if first else f"; daily bar {r['asof']}"),now,tr)
            elif rebal_c:
                p=Cr["positions"][s]; diff=slot-p["qty"]*pxc[s]
                if diff>max(5,slot*0.02): do_buy(Cr,"crypto",s,names.get(s,s),diff,pxc[s],f"BUY {s}: monthly rebalance, topped up to 1/{CRYPTO_CAP} of the crypto sleeve; MACD 19/39/9 still on",now,tr)
                elif -diff>max(5,slot*0.02): do_sell(Cr,"crypto",s,-diff/pxc[s],pxc[s],f"SELL {s}: monthly rebalance, trimmed back to 1/{CRYPTO_CAP} of the crypto sleeve; MACD 19/39/9 still on",now,tr)
        if rebal_c: Cr["last_rebalance_month"]=mon_c
    st["watch_crypto"]=dict(asof=asof_c,on=[dict(sym=r["sym"],roc=r["roc"]) for r in con],selected=selsyms,scanned=len(crows),on_count=len(con))
    # ---- benchmark, equity ----
    b=st["bench"]; b["spy_px"]=spy_px; b["spy_date"]=spy_date; b["btc_px"]=btc_px
    eq_s=sleeve_equity(S); eq_c=sleeve_equity(Cr); eq=eq_s+eq_c; beq=b["spy_qty"]*spy_px+b["btc_qty"]*btc_px
    append_rows("equity.csv",EQ_COLS,[dict(time_utc=iso(now),equity=round(eq,2),stocks=round(eq_s,2),crypto=round(eq_c,2),bench=round(beq,2),spy=spy_px,btc=btc_px)])
    if tr: append_rows("trades.csv",TRADE_COLS,tr)
    st["issues"]=issues[-20:]; st["last_run_utc"]=iso(now); st["kill_pause"]=kill; st["runtime_s"]=round(time.time()-t0,1)
    jsave("state.json",st); write_summary(st,names,now)
    print(f"follower: equity {eq:.2f} (stocks {eq_s:.2f}, crypto {eq_c:.2f}); bench {beq:.2f}; {len(tr)} trade(s) this run; {len(S['positions'])}+{len(Cr['positions'])} positions; issues {len(issues)}")
    return st
def write_summary(st,names,now):
    S=st["sleeves"]["stocks"]; Cr=st["sleeves"]["crypto"]; b=st["bench"]
    eqr=rows("equity.csv"); trs=rows("trades.csv")
    eq_s=sleeve_equity(S); eq_c=sleeve_equity(Cr); eq=eq_s+eq_c; beq=b["spy_qty"]*b["spy_px"]+b["btc_qty"]*b["btc_px"]
    vals=[float(r["equity"]) for r in eqr]+[eq]; peak=np.maximum.accumulate(vals); mdd=float(((np.array(vals)/peak)-1).min()) if len(vals) else 0.0
    bvals=[float(r["bench"]) for r in eqr]+[beq]; bpk=np.maximum.accumulate(bvals); bmdd=float(((np.array(bvals)/bpk)-1).min())
    pos=[]
    for sleeve,sl,tot in (("stocks",S,eq),("crypto",Cr,eq)):
        for s,p in sl["positions"].items():
            lp=p.get("last_px",p["avg_cost"]); v=p["qty"]*lp
            ei=(st.get("stock_earnings") or {}).get(s) if sleeve=="stocks" else None
            pos.append(dict(sleeve=sleeve,symbol=s,name=p.get("name",names.get(s,s)),qty=p["qty"],avg_cost=p["avg_cost"],last_px=lp,value=v,weight_pct=v/tot*100,unrealized_pnl=v-p["qty"]*p["avg_cost"],unrealized_pct=(lp/p["avg_cost"]-1)*100,entry_utc=p.get("entry_utc"),last_px_utc=p.get("last_px_utc"),next_earnings=ei.get("next_earnings") if ei else None))
    pos.sort(key=lambda p:-p["value"])
    cutoff=now-pd.Timedelta(hours=12); last12=[t for t in trs if pd.Timestamp(t["time_utc"])>=cutoff]
    t12=[dict(time_utc=t["time_utc"],symbol=t["symbol"],side=t["side"],value=round(float(t["value"]),2),reason=t["reason"]) for t in last12]
    ws=st.get("watch_stocks") or {}; wc=st.get("watch_crypto") or {}
    reb=next_us_trading_day_expected((pd.Timestamp(st["stocks_asof"]).to_period("M")+1).start_time) if S.get("last_rebalance_month") else None
    nxt=dict(stocks_rebalance_expected=str(reb.date()) if reb is not None else None,
             text=(f"Stocks: next monthly rebalance on the first US market day of {reb.strftime('%B %Y')} (expected {reb.strftime('%a %d %b %Y')}), using the month-end closes; between rebalances stock positions are checked daily for profit-protection (armed at +20% gain). " if reb is not None else "")+
                  f"Crypto: re-checks MACD 19/39/9 on every run (hourly); signals flip when a new UTC daily bar closes (00:00 UTC = 01:00 Warsaw), and the crypto sleeve is re-equalised once a month (first run of the month). "
                  f"Right now {wc.get('on_count',0)} of {wc.get('scanned',0)} scanned coins have MACD on, so {len(Cr['positions'])} crypto slot(s) of {CRYPTO_CAP} are filled.")
    out=dict(title="Signal Follower bot (PAPER TRADING - virtual money, not financial advice)",generated_utc=iso(now),start_utc=st["start_utc"],start_equity_usd=st["start_equity"],
             equity_usd=round(eq,2),pnl_usd=round(eq-st["start_equity"],2),pnl_pct=round((eq/st["start_equity"]-1)*100,3),cash_usd=round(S["cash"]+Cr["cash"],2),
             invested_usd=round(eq-S["cash"]-Cr["cash"],2),max_drawdown_pct=round(mdd*100,3),
             sleeves=dict(stocks=dict(equity_usd=round(eq_s,2),cash_usd=round(S["cash"],2),positions=len(S["positions"]),target_pct=SPLIT["stocks"]*100,rule="SMA200 + 6m ROC + PEAD (+5% 60d beat tilt), top 5 (monthly) + daily profit-protection (>=+20%)"),
                          crypto=dict(equity_usd=round(eq_c,2),cash_usd=round(Cr["cash"],2),positions=len(Cr["positions"]),target_pct=SPLIT["crypto"]*100,rule="MACD 19/39/9 + 6m ROC > 0 (new buys), max 10 positions")),
             benchmark=dict(name="50% SPY / 50% BTC buy & hold",equity_usd=round(beq,2),pnl_pct=round((beq/st["start_equity"]-1)*100,3),max_drawdown_pct=round(bmdd*100,3),spy_px=b["spy_px"],spy_date=b["spy_date"],btc_px=b["btc_px"]),
             positions=pos,open_positions=len(pos),trades_total=len(trs),trades_last_12h=len(last12),trades_last_12h_list=t12,
             recent_trades=list(reversed(trs[-20:])),next=nxt,watch_stocks=ws,watch_crypto=wc,split=SPLIT,params=st["params"],stocks_asof=st["stocks_asof"],
             universe_counts=dict(stocks=len(st["universe"]["stocks"]),crypto=len(st["universe"]["crypto"])),issues=st.get("issues",[]),paused_by_kill_switch=bool(st.get("kill_pause")),
             disclaimer="PAPER TRADING ONLY. Virtual money, no exchange keys, no real orders. Not financial advice.")
    jsave("summary.json",out); return out
def brief_view():
    s=jload("summary.json")
    if not s: return None
    keep=["equity_usd","pnl_usd","pnl_pct","cash_usd","max_drawdown_pct","start_utc","open_positions","trades_total","trades_last_12h","trades_last_12h_list","generated_utc"]
    v={k:s[k] for k in keep}; v["benchmark"]=s["benchmark"]; v["positions"]=[dict(symbol=p["symbol"],sleeve=p["sleeve"],value_usd=round(p["value"],2),weight_pct=round(p["weight_pct"],2),unrealized_pnl_usd=round(p["unrealized_pnl"],2)) for p in s["positions"]]
    v["next"]=s["next"]["text"]; v["page"]="https://cryptozbojtles.github.io/signal-desk/desk.html#follower"; v["note"]="Signal Follower bot: paper trading only, virtual 10,000 USD, 50% stocks / 50% crypto sleeves. Not financial advice."
    return v
if __name__=="__main__":
    r=run(); sys.exit(0 if r is not None else 1)
