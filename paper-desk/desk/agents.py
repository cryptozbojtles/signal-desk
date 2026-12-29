"""The six specialist agents. Deterministic code; the Chief of Staff brief is assembled in chief.py."""
import json, os, time, math
import numpy as np, pandas as pd
from . import config as C
from .indicators import sma, atr, rsi, hurst
from .strategies import FAMILIES, DESCR, sid, parse
from . import backtest as BT
def now_iso(): return pd.Timestamp.now('UTC').strftime("%Y-%m-%dT%H:%M:%SZ")
def sp(name): return os.path.join(C.STATE,name)
def load(name,default=None):
    try: return json.load(open(sp(name)))
    except Exception: return default
def save(name,obj):
    os.makedirs(C.STATE,exist_ok=True); json.dump(obj,open(sp(name),"w"),indent=1,default=lambda x: None if (isinstance(x,float) and not math.isfinite(x)) else str(x))
def clean(x):
    if isinstance(x,float): return None if not math.isfinite(x) else round(x,6)
    if isinstance(x,dict): return {k:clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)): return [clean(v) for v in x]
    if isinstance(x,(np.floating,)): return clean(float(x))
    if isinstance(x,(np.integer,)): return int(x)
    if isinstance(x,np.bool_): return bool(x)
    return x
# ---------------- 01 Market Scout ----------------
def scout(data,stocks):
    prev=load("scout.json",{}) or {}; prevm={m["symbol"]:m for m in prev.get("markets",[])}
    out=[]; changes=[]
    def read(sym,df,kind):
        d=df.close.resample("1D").last().dropna() if kind=="crypto" else df.close
        s50,s200=sma(d,50).iloc[-1],sma(d,200).iloc[-1]; px=float(d.iloc[-1])
        trend="uptrend" if px>s50>s200 else ("downtrend" if px<s50<s200 else "mixed")
        a=atr(df,14)/df.close; win=a.iloc[-(24*365 if kind=="crypto" else 252):].dropna()
        pct=float((win<=win.iloc[-1]).mean()*100) if len(win) else float("nan")
        vol="high" if pct>=75 else ("low" if pct<=25 else "normal")
        H=hurst(df.close.values[-1000:] if kind=="crypto" else df.close.values[-500:],100 if kind=="crypto" else 50)
        hl="trending" if H>0.55 else ("mean-reverting" if H<0.45 else "random-walk")
        m=dict(symbol=sym,kind=kind,bar="1h" if kind=="crypto" else "1d",price=px if kind!="crypto" else float(df.close.iloc[-1]),last_bar_utc=str(df.index[-1]),
               sma50_d=float(s50),sma200_d=float(s200),trend=trend,atr_pct=float(a.iloc[-1]*100),atr_percentile=pct,vol_regime=vol,hurst=H,hurst_label=hl,
               rsi14=float(rsi(df.close,14).iloc[-1]),rsi14_daily=float(rsi(d,14).iloc[-1]))
        p=prevm.get(sym)
        if p:
            for k in ("trend","vol_regime","hurst_label"):
                if p.get(k)!=m[k]: changes.append(f"{sym}: {k} {p.get(k)} -> {m[k]}")
        out.append(m)
    for s,(df,src) in data.items(): read(s,df,"crypto")
    for s,df in stocks.items(): read(s,df,"stock")
    b=next(m for m in out if m["symbol"]=="BTC")
    btc="bull" if (b["price"]>b["sma200_d"] and b["sma50_d"]>b["sma200_d"]) else ("bear" if (b["price"]<b["sma200_d"] and b["sma50_d"]<b["sma200_d"]) else "neutral")
    if prev.get("btc_regime") and prev["btc_regime"]!=btc: changes.append(f"BTC regime {prev['btc_regime']} -> {btc}")
    res=clean(dict(agent="Market Scout",generated_utc=now_iso(),btc_regime=btc,markets=out,changes=changes,
             sources={s:src for s,(df,src) in data.items()},note="Describes markets only; never recommends trades."))
    save("scout.json",res); return res,f"{len(out)} markets read, BTC regime {btc}, {len(changes)} regime changes"
# ---------------- helpers ----------------
def _arrays(df): return df.open.values,df.high.values,df.low.values,df.close.values
def run_strategy(df,btc,family,params,cost):
    fn,_=FAMILIES[family]; e,x,sk,spm,be,mh=fn(df,btc,*params)
    a=atr(df,14).values; o,h,l,c=_arrays(df)
    return BT.run(o,h,l,c,e,x,a,sk,spm,be,mh,cost)
def split(df):
    k=int(len(df)*C.IS_FRACTION); return df.iloc[:k],df.iloc[k:]
# ---------------- 02 Strategy Researcher ----------------
def gate(m):
    t=[("min_trades",m["trades"]>=C.GATE["min_trades"]),("positive_expectancy",m["expectancy"]>0),("sharpe",m["sharpe"]>C.GATE["min_sharpe"]),
       ("max_drawdown",m["max_dd"]>C.GATE["max_dd"]),("profit_factor",m["profit_factor"]>C.GATE["min_pf"]),("not_one_trade",m["sum_ex_best"]>0),
       ("stable_halves",m["half1"]>0 and m["half2"]>0)]
    return all(v for _,v in t),[k for k,v in t if not v]
def researcher(data):
    cost=C.FEE+C.SLIP; btc=data["BTC"][0]; rows=[]
    for sym,(df,src) in data.items():
        IS,_=split(df)
        for fam,(fn,grid) in FAMILIES.items():
            for p in grid:
                r,tr,_=run_strategy(IS,btc,fam,p,cost); m=BT.metrics(r,tr); ok,fails=gate(m)
                rows.append(dict(id=sid(fam,p,sym),family=fam,params=list(p),symbol=sym,passed=ok,failed_tests=fails,**m))
    df=pd.DataFrame(rows)
    cand=df[df.passed].sort_values("sharpe",ascending=False).groupby(["family","symbol"]).head(1)
    fam_summary={f:dict(description=DESCR[f],tested=int((df.family==f).sum()),passed=int(((df.family==f)&df.passed).sum()),
                       best_id=(df[df.family==f].sort_values("sharpe",ascending=False).iloc[0].id)) for f in FAMILIES}
    lead=df.sort_values("sharpe",ascending=False).head(40)
    any_df=next(iter(data.values()))[0]; IS,OOS=split(any_df)
    res=clean(dict(agent="Strategy Researcher",generated_utc=now_iso(),in_sample=[str(IS.index[0]),str(IS.index[-1])],out_of_sample=[str(OOS.index[0]),str(OOS.index[-1])],
        costs_per_side=cost,gate=C.GATE,tested=int(len(df)),passed_gate=int(df.passed.sum()),candidates=cand.id.tolist(),families=fam_summary,
        fail_counts={k:int(sum(k in f for f in df.failed_tests)) for k in ["min_trades","positive_expectancy","sharpe","max_drawdown","profit_factor","not_one_trade","stable_halves"]},
        leaderboard=lead.drop(columns=["half1","half2"]).to_dict("records"),
        candidate_metrics=cand.drop(columns=["half1","half2"]).to_dict("records")))
    save("research.json",res); return res,f"{len(df)} strategies tested, {int(df.passed.sum())} passed the 7-test gate, {len(cand)} sent to the Validator"
# ---------------- 03 Validator ----------------
def validator(data,research):
    cost=(C.FEE+C.SLIP)*C.VALIDATOR_COST_MULT; btc=data["BTC"][0]; verdicts=[]
    for s in research.get("candidates",[]):
        fam,p,sym=parse(s)
        if sym not in data: verdicts.append(dict(id=s,verdict="REJECT",reasons=["no data"])); continue
        IS,HO=split(data[sym][0])
        r_is,tr_is,_=run_strategy(IS,btc,fam,p,cost); m_is=BT.metrics(r_is,tr_is)
        r_ho,tr_ho,_=run_strategy(HO,btc,fam,p,cost); m_ho=BT.metrics(r_ho,tr_ho)
        t=[("is_min_trades",m_is["trades"]>=C.GATE["min_trades"]),("is_net_positive",m_is["total_return"]>0),
           ("is_sharpe",m_is["sharpe"]>C.GATE["min_sharpe"]),("is_profit_factor",m_is["profit_factor"]>C.GATE["min_pf"]),
           ("is_max_drawdown",m_is["max_dd"]>C.GATE["max_dd"]),
           ("holdout_net_positive",m_ho["total_return"]>C.HOLDOUT["min_return"]),
           ("holdout_profit_factor",m_ho["profit_factor"]>C.HOLDOUT["min_pf"])]
        fails=[k for k,v in t if not v]
        verdicts.append(dict(id=s,family=fam,symbol=sym,verdict="ACCEPT" if not fails else "REJECT",reasons=fails,in_sample=m_is,holdout=m_ho,oos=m_ho))
    acc=[v["id"] for v in verdicts if v["verdict"]=="ACCEPT"]
    res=clean(dict(agent="Validator",generated_utc=now_iso(),cost_multiplier=C.VALIDATOR_COST_MULT,
                   criteria=dict(in_sample=C.GATE,holdout=C.HOLDOUT),window="in-sample (first 75%) + holdout (most recent 25%)",
                   approved=acc,verdicts=verdicts,note="Accept/reject only; never edits a strategy. Must pass gate on in-sample and be net positive with PF > 1 on 25% holdout."))
    save("validated.json",res); return res,f"{len(acc)} approved, {len(verdicts)-len(acc)} rejected"
# ---------------- 04 Portfolio Manager ----------------
def portfolio(data,validated):
    cost=C.FEE+C.SLIP; btc=data["BTC"][0]; vmap={v["id"]:v for v in validated.get("verdicts",[])}
    appr=sorted(validated.get("approved",[]),key=lambda s:-(vmap.get(s,{}).get("oos",{}).get("sharpe") or 0))
    rets={}; states={}
    for s in appr:
        fam,p,sym=parse(s)
        if sym not in data: continue
        df=data[sym][0]; r,tr,st=run_strategy(df,btc,fam,p,cost)
        rets[s]=pd.Series(r,index=df.index).iloc[-24*180:]; states[s]=(st,df)
    kept=[]; merged=[]
    for s in rets:
        sym=parse(s)[2]
        dup=next((k for k in kept if parse(k)[2]==sym or rets[s].corr(rets[k])>C.PORTFOLIO["corr_cap"]),None)
        if dup: merged.append(dict(dropped=s,kept=dup,reason="same symbol" if parse(dup)[2]==sym else f"corr>{C.PORTFOLIO['corr_cap']}"))
        else: kept.append(s)
    n=max(1,len(kept)); targets={}; detail=[]
    for s in kept:
        st,df=states[s]; sym=parse(s)[2]
        vol=float((df.close.pct_change().iloc[-C.PORTFOLIO["vol_lookback_h"]:]).std()*math.sqrt(C.HOURS_PER_YEAR))
        w=min(C.PORTFOLIO["max_position"],C.PORTFOLIO["target_vol"]/math.sqrt(n)/vol) if vol>0 else 0.0
        tgt=w if st["in_position"] else 0.0
        targets[sym]=dict(weight=tgt,strategy=s,stop=st["stop"],signal_entry=st["entry_price"],signal_since=str(df.index[st["entry_index"]]) if st["in_position"] else None,asset_vol=vol,weight_if_in=w)
        detail.append(dict(strategy=s,symbol=sym,in_position=st["in_position"],weight=tgt,asset_vol=vol))
    res=clean(dict(agent="Portfolio Manager",generated_utc=now_iso(),kept=kept,merged=merged,targets=targets,
                   gross=sum(t["weight"] for t in targets.values()),detail=detail,
                   note="Correlated (>0.7) or same-symbol strategies count as one bet; inverse-vol sizing to ~12% annual vol, max 50% per position."))
    save("portfolio.json",res); return res,f"{len(kept)} strategies kept, {len(merged)} merged, gross target {res['gross']:.2f}x"
# ---------------- 05 Risk Officer ----------------
def risk(port,ledger,equity):
    kill=bool((load("kill.json",{}) or {}).get("kill",False))
    peak=max(ledger.get("peak_equity",C.START_EQUITY),equity); dd=equity/peak-1
    day=ledger.get("day_start",{}); dpl=equity/day.get("equity",equity)-1
    flags=[]; mult=1.0
    if dd<=C.RISK["dd_flat"]: mult=0.0; flags.append(f"drawdown {dd:.1%} <= {C.RISK['dd_flat']:.0%}: FLAT")
    elif dd<=C.RISK["dd_half"]: mult=0.5; flags.append(f"drawdown {dd:.1%} <= {C.RISK['dd_half']:.0%}: size halved")
    halt=dpl<=C.RISK["daily_halt"]
    if halt: flags.append(f"daily P/L {dpl:.2%} <= {C.RISK['daily_halt']:.0%}: reduce-only")
    if kill: mult=0.0; flags.append("KILL SWITCH ON: everything flat, no trading")
    cur={s:p["qty"]*p.get("last_px",p["avg_px"])/equity for s,p in ledger["positions"].items()} if equity>0 else {}
    appr={}
    for s,t in port.get("targets",{}).items():
        w=t["weight"]*mult
        if halt: w=min(w,cur.get(s,0.0))
        appr[s]=dict(t,weight=w)
    for s in cur:
        if s not in appr: appr[s]=dict(weight=0.0 if (kill or mult==0 or True) else cur[s],strategy=None,stop=None)
    gross=sum(abs(v["weight"]) for v in appr.values()); vetoes=[]
    if gross>C.RISK["max_gross"]:
        k=C.RISK["max_gross"]/gross; vetoes.append(f"gross {gross:.2f}x > {C.RISK['max_gross']}x: scaled to {C.RISK['max_gross']}x")
        for v in appr.values(): v["weight"]*=k
        gross=C.RISK["max_gross"]
    res=clean(dict(agent="Risk Officer",generated_utc=now_iso(),kill=kill,equity=equity,peak_equity=peak,drawdown=dd,day_pl=dpl,size_multiplier=mult,
                   daily_halt=halt,approved_gross=gross,max_gross=C.RISK["max_gross"],limits=C.RISK,flags=flags,vetoes=vetoes,approved_targets=appr))
    save("risk.json",res); return res,("KILL ON" if kill else "ok")+f", drawdown {dd:.1%}, day {dpl:+.2%}, approved gross {gross:.2f}x"+(f", flags: {'; '.join(flags)}" if flags else "")
