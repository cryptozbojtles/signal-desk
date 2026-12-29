#!/usr/bin/env python3
"""Step 3: current signals, agent log, chart data -> signal-desk.html (single offline file)."""
import json, os, sys, numpy as np, pandas as pd, datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__)); D=os.path.join(HERE,"data")
U=json.load(open(os.path.join(D,"universe.json"))); BT=json.load(open(os.path.join(D,"backtest.json")))
def sig(x,n=5):
    if x is None or not np.isfinite(x): return None
    return float(f"{x:.{n}g}")
def load(fn):
    d=pd.read_csv(os.path.join(D,fn),index_col=0,parse_dates=True); d.index=d.index.normalize(); d=d[~d.index.duplicated(keep="last")]; return d[["open","high","low","close","volume"]].astype(float).dropna(subset=["close"])
def rsi(C,n):
    d=C.diff(); up=d.clip(lower=0).ewm(alpha=1/n,adjust=False).mean(); dn=(-d.clip(upper=0)).ewm(alpha=1/n,adjust=False).mean(); return 100-100/(1+up/dn)
def analyze(df):
    C,H,L,V=df.close,df.high,df.low,df.volume; pc=C.shift(); tr=np.maximum(H-L,np.maximum((H-pc).abs(),(L-pc).abs())); a=tr.rolling(20,min_periods=20).mean()
    hh=H.shift(1).rolling(55,min_periods=55).max(); ll=L.shift(1).rolling(20,min_periods=20).min(); s50=C.rolling(50,min_periods=50).mean(); s200=C.rolling(200,min_periods=200).mean()
    pos=0;peak=0;ent_i=None;ev=[];state=np.zeros(len(C)); entries=[]; exits=[]
    for i in range(len(C)):
        c=C.iat[i]
        if pos==0:
            if hh.iat[i]==hh.iat[i] and c>hh.iat[i] and a.iat[i]==a.iat[i]: pos=1;peak=c;ent_i=i;entries.append(i)
        else:
            peak=max(peak,c)
            if c<peak-3*a.iat[i]: pos=0;exits.append((i,"STOP",ent_i))
            elif c<ll.iat[i]: pos=0;exits.append((i,"EXIT",ent_i))
        state[i]=pos
    n=len(C)-1; last=C.iat[n]; trig=float(H.iloc[-55:].max()); low20=float(L.iloc[-20:].min()); A=a.iat[n]
    macd=C.ewm(span=12,adjust=False).mean()-C.ewm(span=26,adjust=False).mean(); msig=macd.ewm(span=9,adjust=False).mean()
    hl=(H+L)/2; up_st=last>(hl-3*a).iloc[-10:].max() if len(C)>30 else False
    r14=rsi(C,14).iat[n]; vr=V.iat[n]/V.iloc[-21:-1].mean() if V.iloc[-21:-1].mean()>0 else None
    roc6=C.iat[n]/C.iat[max(0,n-126)]-1 if n>=126 else None
    dist=trig/last-1
    regime="n/a" if s200.iat[n]!=s200.iat[n] else ("Uptrend" if last>s200.iat[n] and s50.iat[n]>s200.iat[n] else "Recovering" if last>s200.iat[n] else "Weakening" if s50.iat[n]>s200.iat[n] else "Downtrend")
    score=0
    if s200.iat[n]==s200.iat[n] and last>s200.iat[n]: score+=20
    if s50.iat[n]==s50.iat[n] and s200.iat[n]==s200.iat[n] and s50.iat[n]>s200.iat[n]: score+=15
    if roc6 is not None and roc6>0: score+=15
    if macd.iat[n]>msig.iat[n]: score+=10
    if up_st: score+=10
    score+=20 if state[n]==1 and entries and n-entries[-1]<=5 else 15 if dist<=0.03 else 8 if dist<=0.08 else 0
    if vr is not None and vr>=1.5: score+=10
    if state[n]==1:
        e=entries[-1]; age=n-e; sl=max(peak-3*A,low20); signal="BUY" if age<=5 else "HOLD-IN TREND"; entry=float(C.iat[e]); stop=sl
        risk=(entry-(entry-3*a.iat[e]))/entry; target=entry+2*(3*a.iat[e])
    else:
        recent_exit=exits and n-exits[-1][0]<=5
        signal="EXIT" if recent_exit else ("AVOID" if s200.iat[n]==s200.iat[n] and last<s200.iat[n] else "NEAR TRIGGER" if dist<=0.03 else "WAIT")
        entry=trig; stop=trig-3*A; risk=3*A/trig; target=trig+2*3*A
    # events last 30 days
    cut=C.index[n]-pd.Timedelta(days=30); evs=[]
    for i in entries:
        if C.index[i]>=cut: evs.append((C.index[i],"LONG",f"breakout: close {sig(C.iat[i])} > 55d high {sig(hh.iat[i])}; next-open entry, initial stop {sig(C.iat[i]-3*a.iat[i])}"))
    for i,kind,ei in exits:
        if C.index[i]>=cut: evs.append((C.index[i],kind,("trailing 3×ATR stop hit" if kind=="STOP" else "close below 20d low, channel exit")+f" at {sig(C.iat[i])}"+(f" ({(C.iat[i]/C.iat[ei]-1)*100:+.1f}% vs signal close)" if ei is not None else "")))
    x=(C>s200).astype(int).diff()
    for d0,v in x[x.index>=cut].items():
        if v==1 and s200[d0]==s200[d0]: evs.append((d0,"SCAN","regime change: close crossed above SMA200"))
        if v==-1 and s200[d0]==s200[d0]: evs.append((d0,"RISK","regime change: close crossed below SMA200"))
    vv=V/V.shift(1).rolling(20,min_periods=20).mean()
    for d0 in vv[(vv.index>=cut)&(vv>=2.0)&(C>C.shift())].index: evs.append((d0,"SIGNAL",f"volume {vv[d0]:.1f}× 20d average on an up day"))
    if state[n]==1 and entries:
        e=entries[-1]; tgt=C.iat[e]+6*a.iat[e]; hit=C.iloc[e:][C.iloc[e:]>=tgt]
        if len(hit) and hit.index[0]>=cut: evs.append((hit.index[0],"TP",f"2R reference target {sig(tgt)} reached (rule keeps trailing; no fixed exit)"))
    cur=dict(price=sig(last,6),signal=signal,score=int(score),trigger=sig(entry,6),stop=sig(stop,6),target=sig(target,6),risk=round(float(risk),4),dist=round(float(dist),4),
             rsi=round(float(r14),1) if r14==r14 else None,regime=regime,vol=round(float(vr),2) if vr is not None and np.isfinite(vr) else None,atr=sig(A),
             chg1=round(float(C.iat[n]/C.iat[n-1]-1),4) if n>0 else None,chg30=round(float(C.iat[n]/C.iloc[max(0,n-30)]-1),4),date=str(C.index[n].date()),inpos=int(state[n]))
    return cur,[(str(d.date()),b,m) for d,b,m in evs]
def chart(df,asof):
    cut=pd.Timestamp(asof)-pd.Timedelta(days=730+420)
    w=df[df.index<cut].resample("W-FRI").agg({"open":"first","high":"max","low":"min","close":"last","volume":"sum"}).dropna()
    d=df[df.index>=cut]; both=pd.concat([w,d]); base=pd.Timestamp("2000-01-01")
    return dict(t=[int((x-base).days) for x in both.index],o=[sig(v) for v in both.open],h=[sig(v) for v in both.high],l=[sig(v) for v in both.low],c=[sig(v) for v in both.close],v=[sig(v,3) for v in both.volume],nw=len(w))
assets=[]; log=[]
for cls,pre in [("stocks","S_"),("crypto","C_")]:
    for rank,a in enumerate(U[cls],1):
        df=load(pre+a["sym"]+".csv"); cur,evs=analyze(df); per=BT["classes"][cls]["per"].get(a["sym"],{})
        hist_years=(df.index[-1]-df.index[0]).days/365.25
        assets.append(dict(sym=a["sym"],name=a["name"],cls=cls,rank=rank,start=str(df.index[0].date()),years=round(hist_years,1),inbt=per.get("inbt",False),cur=cur,best=per.get("best"),best_m=per.get("best_m"),best_oos=per.get("best_oos"),bh=({k:per["bh"][k] for k in ["cagr","sharpe","maxdd"]} if per.get("bh") else None),chart=chart(df,U["asof_"+cls])))
        for d0,b,m in evs: log.append([d0,b,a["sym"],m])
log.sort(key=lambda x:(x[0],x[2]),reverse=True)
# Portfolio manager: correlation clusters among in-signal assets
ins=[a for a in assets if a["cur"]["signal"] in ("BUY","HOLD-IN TREND")]
R={}
for a in ins:
    df=load(("S_" if a["cls"]=="stocks" else "C_")+a["sym"]+".csv"); R[a["sym"]]=df.close.pct_change()
clusters=[]
if R:
    Rd=pd.DataFrame(R).dropna(how="all"); Rd=Rd[Rd.index>=Rd.index[-1]-pd.Timedelta(days=130)]
    cm=Rd.corr(min_periods=40); left=list(Rd.columns)
    while left:
        s0=left.pop(0); grp=[s0]+[s for s in left if cm.loc[s0,s]>0.7]; left=[s for s in left if s not in grp]; clusters.append(grp)
html=open(os.path.join(HERE,"template.html"),encoding="utf-8").read()
pit_p=os.path.join(D,"pit_stocks_backtest.json"); pit_stocks=json.load(open(pit_p)) if os.path.exists(pit_p) else None
payload=dict(bt=BT,pit_stocks=pit_stocks,assets=assets,log=log[:400],clusters=clusters,universe=dict(crypto_skipped=U["crypto_skipped"][:40],crypto_failed=U["crypto_failed"],stocks_skipped=U["stocks_skipped"][:40],stocks_failed=U["stocks_failed"]))
out=html.replace("/*__DATA__*/null",json.dumps(payload,separators=(",",":"),default=float).replace("</","<\\/"))
try:  # Ask widget (instant explainer + Ask Crypto form); also re-injected by paper-desk/assemble_site.py
    sys.path.insert(0,os.path.join(HERE,"ask")); from ask_inject import build_ask_data, inject
    out=inject(out,build_ask_data(out,os.path.join(HERE,"paper-desk","state")),"main")
except Exception as ex: print("WARNING: ask widget not injected:",ex)
open(os.path.join(HERE,"signal-desk.html"),"w",encoding="utf-8").write(out)
json.dump({k:payload[k] for k in ["log","clusters"]}|{"signals":[{"sym":a["sym"],"cls":a["cls"],**a["cur"]} for a in assets]},open(os.path.join(D,"signals.json"),"w"),default=float,indent=0)
print("html MB",round(len(out)/1e6,2))
