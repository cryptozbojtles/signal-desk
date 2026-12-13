#!/usr/bin/env python3
"""Step 2: Signal Desk backtest + current signals. Signals at close t, fills at open t+1, net of costs, equal 1/N slices, monthly rebalance."""
import json, os, numpy as np, pandas as pd, datetime as dt
HERE=os.path.dirname(os.path.abspath(__file__)); D=os.path.join(HERE,"data")
U=json.load(open(os.path.join(D,"universe.json")))
COST={"stocks":0.0010,"crypto":0.0020}; ANN={"stocks":252,"crypto":365}
CAPM=10
def szof(key):
    if key.startswith("trendmom|"): return ("K",int(key.rsplit("top ",1)[1]))
    if "[cap10]" in key: return ("cap",CAPM)
    return None
def szlabel(key):
    z=szof(key)
    if z is None: return "1/N"
    return "1/%d"%z[1] if z[0]=="K" else "1/%d, max %d"%(z[1],z[1])
CFG={"stocks":dict(start="2010-01-04",is_end="2021-12-31",bench="B_SPY.csv",bname="SPY"),
     "crypto":dict(start="2018-01-01",is_end="2022-12-31",bench="B_BTC.csv",bname="BTC")}
def load(fn):
    d=pd.read_csv(os.path.join(D,fn),index_col=0,parse_dates=True); d.index=d.index.normalize(); d=d[~d.index.duplicated(keep="last")]
    return d[["open","high","low","close","volume"]].astype(float)
def panel(cls):
    lst=U[cls]; pre="S_" if cls=="stocks" else "C_"; b=load(CFG[cls]["bench"]); idx=b.index
    data={a["sym"]:load(pre+a["sym"]+".csv") for a in lst}
    if cls=="crypto": idx=pd.date_range(min(b.index[0],min(v.index[0] for v in data.values())),max(v.index[-1] for v in data.values()),freq="D")
    P={k:pd.DataFrame({s:data[s][k].reindex(idx) for s in data}) for k in ["open","high","low","close","volume"]}
    return P,b.reindex(idx),data
def sma(x,n): return x.rolling(n,min_periods=n).mean()
def ema(x,n): return x.ewm(span=n,adjust=False,min_periods=n).mean()
def atr(P,n=20):
    H,L,C=P["high"],P["low"],P["close"]; pc=C.shift()
    tr=np.maximum(H-L,np.maximum((H-pc).abs(),(L-pc).abs())); return tr.rolling(n,min_periods=n).mean()
def rsi(C,n):
    d=C.diff(); up=d.clip(lower=0).ewm(alpha=1/n,adjust=False).mean(); dn=(-d.clip(upper=0)).ewm(alpha=1/n,adjust=False).mean(); return 100-100/(1+up/dn)
def statemachine(entry,exitc):
    E=entry.values; X=exitc.values; out=np.zeros(E.shape)
    for j in range(E.shape[1]):
        pos=0; e=E[:,j]; x=X[:,j]; o=out[:,j]
        for i in range(len(e)):
            if pos==0 and e[i]: pos=1
            elif pos==1 and x[i]: pos=0
            o[i]=pos
    return pd.DataFrame(out,index=entry.index,columns=entry.columns)
def donchian(P,nin=55,nout=20,k=3.0,volm=None):
    C,H,L,V=P["close"],P["high"],P["low"],P["volume"]; hh=H.shift(1).rolling(nin,min_periods=nin).max(); ll=L.shift(1).rolling(nout,min_periods=nout).min(); a=atr(P)
    ent=(C>hh)&a.notna()
    if volm: ent&=V>=volm*V.shift(1).rolling(20,min_periods=20).mean()
    Cv,ev,llv,av=C.values,ent.values,ll.values,a.values; out=np.zeros(Cv.shape)
    for j in range(Cv.shape[1]):
        pos=0;peak=0.0
        for i in range(Cv.shape[0]):
            c=Cv[i,j]
            if c!=c: continue
            if pos==0:
                if ev[i,j]: pos=1;peak=c
            else:
                if c>peak: peak=c
                if c<peak-k*av[i,j] or c<llv[i,j]: pos=0
            out[i,j]=pos
    return pd.DataFrame(out,index=C.index,columns=C.columns)
def macross(P,f,s,kind):
    C=P["close"]; m=ema if kind=="EMA" else sma; return (m(C,f)>m(C,s)).astype(float)
def rsimr(P,n,lo,exitk):
    C=P["close"]; r=rsi(C,n); up=C>sma(C,200)
    ent=(r<lo)&up; ex=(C>sma(C,5)) if exitk=="sma5" else (r>55)
    return statemachine(ent,ex|~up)
def macd(P,f,s,g):
    C=P["close"]; m=ema(C,f)-ema(C,s); sg=m.ewm(span=g,adjust=False).mean(); return ((m>sg)&(m>0)).astype(float)
def supertrend(P,n,mult):
    H,L,C=P["high"],P["low"],P["close"]; a=atr(P,n); hl=(H+L)/2; ub=(hl+mult*a).values; lb=(hl-mult*a).values; Cv=C.values; out=np.zeros(Cv.shape)
    for j in range(Cv.shape[1]):
        fu=np.nan; fl=np.nan; tr=0
        for i in range(Cv.shape[0]):
            c=Cv[i,j]
            if c!=c or ub[i,j]!=ub[i,j]: continue
            pu,pl=fu,fl
            fu=ub[i,j] if (pu!=pu or ub[i,j]<pu or Cv[i-1,j]>pu) else pu
            fl=lb[i,j] if (pl!=pl or lb[i,j]>pl or Cv[i-1,j]<pl) else pl
            if tr<=0 and c>(pu if pu==pu else fu): tr=1
            elif tr>=0 and c<(pl if pl==pl else fl): tr=-1
            out[i,j]=1 if tr==1 else 0
    return pd.DataFrame(out,index=C.index,columns=C.columns)
def squeeze(P,n,bbk,kck):
    C=P["close"]; m=sma(C,n); sd=C.rolling(n,min_periods=n).std(); a=atr(P,n)
    sq=((m+bbk*sd)<(m+kck*a)); recent=sq.astype(float).rolling(5,min_periods=1).max()>0
    ent=recent&(C>m+bbk*sd); ex=C<m; return statemachine(ent,ex)
def trendmom(P,look,skip,K,month):
    C=P["close"]; roc=C.shift(skip)/C.shift(look)-1; up=C>sma(C,200); W=pd.DataFrame(0.0,index=C.index,columns=C.columns); cur=None
    for i,d in enumerate(C.index):
        if month.iat[i] or cur is None:
            ok=up.iloc[i]&roc.iloc[i].gt(0); sel=roc.iloc[i][ok].nlargest(K).index; cur=pd.Series(0.0,index=C.columns); cur[sel]=1.0
        W.iloc[i]=cur.values
    return W
def month_ends(idx): k=pd.Series(idx.to_period("M"),index=idx); return pd.Series((k!=k.shift(-1)).values,index=idx)
FAMILIES={
 "donchian":("Donchian breakout + ATR trail",[("55/20/3×ATR",lambda P,m:donchian(P,55,20,3.0)),("40/15/3×ATR",lambda P,m:donchian(P,40,15,3.0)),("70/30/3×ATR",lambda P,m:donchian(P,70,30,3.0)),("55/20/2.5×ATR",lambda P,m:donchian(P,55,20,2.5)),("55/20/3.5×ATR",lambda P,m:donchian(P,55,20,3.5))]),
 "donchvol":("Donchian + volume confirmation",[("55/20/3×ATR, vol≥1.5×",lambda P,m:donchian(P,55,20,3.0,1.5)),("55/20/3×ATR, vol≥2.0×",lambda P,m:donchian(P,55,20,3.0,2.0)),("55/20/3×ATR, vol≥2.5×",lambda P,m:donchian(P,55,20,3.0,2.5))]),
 "macross":("Moving-average crossover",[("SMA 50/200",lambda P,m:macross(P,50,200,"SMA")),("EMA 50/200",lambda P,m:macross(P,50,200,"EMA")),("SMA 20/50",lambda P,m:macross(P,20,50,"SMA")),("EMA 20/50",lambda P,m:macross(P,20,50,"EMA"))]),
 "trendmom":("Trend filter + momentum top-K",[("SMA200 + 6m ROC, top 10",lambda P,m:trendmom(P,126,0,10,m)),("SMA200 + 12-1 ROC, top 10",lambda P,m:trendmom(P,252,21,10,m)),("SMA200 + 6m ROC, top 5",lambda P,m:trendmom(P,126,0,5,m)),("SMA200 + 6m ROC, top 15",lambda P,m:trendmom(P,126,0,15,m))]),
 "rsimr":("RSI mean reversion in uptrend",[("RSI(2)<10, exit >SMA5",lambda P,m:rsimr(P,2,10,"sma5")),("RSI(2)<5, exit >SMA5",lambda P,m:rsimr(P,2,5,"sma5")),("RSI(14)<30, exit RSI>55",lambda P,m:rsimr(P,14,30,"r55")),("RSI(14)<35, exit RSI>55",lambda P,m:rsimr(P,14,35,"r55"))]),
 "macd":("MACD trend",[("MACD 12/26/9",lambda P,m:macd(P,12,26,9)),("MACD 8/21/5",lambda P,m:macd(P,8,21,5)),("MACD 19/39/9",lambda P,m:macd(P,19,39,9))]),
 "supertrend":("Supertrend",[("ST 10, 3×ATR",lambda P,m:supertrend(P,10,3.0)),("ST 10, 2×ATR",lambda P,m:supertrend(P,10,2.0)),("ST 14, 3.5×ATR",lambda P,m:supertrend(P,14,3.5))]),
 "squeeze":("Bollinger/Keltner squeeze breakout",[("BB20/2 in KC1.5",lambda P,m:squeeze(P,20,2,1.5)),("BB20/2 in KC1.25",lambda P,m:squeeze(P,20,2,1.25)),("BB20/2 in KC2.0",lambda P,m:squeeze(P,20,2,2.0))]),
}
ROC6=None
def capped_targets(Sv,avail,M):
    """1/M of capital per position, at most M positions; if more than M signals, keep the M with the highest 6m ROC (ties -> column order)."""
    T=np.zeros_like(Sv); R=ROC6
    for i in range(Sv.shape[0]):
        on=np.where(Sv[i]>0)[0]
        if len(on)==0: continue
        if len(on)>M:
            r=R[i,on]; r=np.where(np.isfinite(r),r,-np.inf); on=on[np.argsort(-r,kind="stable")[:M]]
        T[i,on]=1.0/M
    return T
def run(P,S,elig,c,month,start,sizing=None):
    """sizing: None -> 1/N of eligible assets; ('K',K) -> 1/K per selected asset; ('cap',M) -> 1/M per position, max M positions."""
    O=P["open"].ffill().values; C=P["close"].ffill().values; idx=P["close"].index; N=O.shape[1]
    avail=elig.values; n_av=avail.sum(1); Sv=np.nan_to_num(S.values)*avail
    if sizing is None: T=np.where(n_av[:,None]>0,Sv/np.maximum(n_av,1)[:,None],0.0)
    elif sizing[0]=="K": T=(Sv>0).astype(float)/sizing[1]
    else: T=capped_targets(Sv,avail,sizing[1])
    rb=month.values
    first=int(np.searchsorted(idx,pd.Timestamp(start))); h=np.zeros(N); cash=1.0; prevT=np.zeros(N); eq=[]; ex=[]; turn=0.0
    openp={}; trades=[]
    for i in range(first,len(idx)):
        if i>first:
            g=O[i]/C[i-1]; g[~np.isfinite(g)]=1.0; h*=g
            tg=T[i-1]; E=cash+h.sum()
            sel=np.ones(N,bool) if (rb[i-1] or i==first+1) else ((tg>0)!=(prevT>0))
            prevT=np.where(sel,tg,prevT); okO=np.isfinite(O[i]); sel&=okO
            want=tg*E; tr=np.where(sel,want-h,0.0); tr[np.abs(tr)<1e-12]=0
            cash-=tr.sum()+np.abs(tr).sum()*c; turn+=np.abs(tr).sum()/E; h=np.where(sel,want,h)
            for j in np.where(sel&(tr!=0))[0]:
                if want[j]>0 and j not in openp: openp[j]=(i,O[i,j])
                elif want[j]==0 and j in openp: ei,ep=openp.pop(j); trades.append((j,ei,i,ep,O[i,j],(O[i,j]/ep)*(1-c)/(1+c)-1))
            d=C[i]/O[i]; d[~np.isfinite(d)]=1.0; h*=d
        E=cash+h.sum(); eq.append(E); ex.append(h.sum()/E)
    last=len(idx)-1
    for j,(ei,ep) in openp.items(): trades.append((j,ei,-1,ep,C[last,j],(C[last,j]/ep)*(1-c)-1))
    return pd.Series(eq,index=idx[first:]),trades,float(np.mean(ex)),turn
def metrics(eq,ann):
    eq=eq.dropna()
    if len(eq)<20: return dict(cagr=None,total=None,vol=None,sharpe=0.0,sortino=None,maxdd=None,calmar=None,worst=None,years={},na=True)
    r=eq.pct_change().dropna(); yrs=(eq.index[-1]-eq.index[0]).days/365.25
    cagr=(eq.iloc[-1]/eq.iloc[0])**(1/yrs)-1 if yrs>0 else np.nan; sd=r.std(); dn=r[r<0].std()
    dd=(eq/eq.cummax()-1).min()
    yr=pd.concat([eq.iloc[:1],eq.resample("YE").last()]).pct_change().dropna()
    return dict(cagr=float(cagr),total=float(eq.iloc[-1]/eq.iloc[0]-1),vol=float(sd*np.sqrt(ann)),sharpe=float(r.mean()/sd*np.sqrt(ann)) if sd>0 else 0.0,
                sortino=float(r.mean()*ann/(dn*np.sqrt(ann))) if dn>0 else 0.0,maxdd=float(dd),calmar=float(cagr/abs(dd)) if dd<0 else 0.0,worst=float(yr.min()) if len(yr) else None,
                years={str(k.year):round(float(v),4) for k,v in yr.items()})
def tstats(tr):
    if not tr: return dict(trades=0,win=None,pf=None)
    r=np.array([t[5] for t in tr]); w=r[r>0]; l=r[r<=0]
    return dict(trades=int(len(r)),win=float(len(w)/len(r)),pf=float(w.sum()/abs(l.sum())) if len(l) and l.sum()!=0 else None)
IDX=None
def summarize(eq,tr,ex,turn,cls):
    a=ANN[cls]; ie=CFG[cls]["is_end"]; m=metrics(eq,a); m["is"]=metrics(eq[eq.index<=ie],a); m["oos"]=metrics(eq[eq.index>ie],a)
    m.update(tstats(tr)); m["exposure"]=ex; m["turnover"]=turn/((eq.index[-1]-eq.index[0]).days/365.25)
    if IDX is not None: m["oos"].update(tstats([t for t in tr if (t[2]<0 or IDX[t[2]]>pd.Timestamp(ie))]))
    return m
def weekly(eq):
    w=eq.resample("W-FRI").last().dropna(); ww=w.iloc[::2]
    if len(w) and ww.index[-1]!=w.index[-1]: ww=pd.concat([ww,w.iloc[-1:]])
    return [[d.strftime("%Y-%m-%d"),float("%.4g"%v)] for d,v in ww.items()]
if __name__=="__main__":
    OUT={"generated":dt.datetime.now().strftime("%Y-%m-%d %H:%M"),"asof_stocks":U["asof_stocks"],"asof_crypto":U["asof_crypto"],"classes":{}}
    for cls in ["stocks","crypto"]:
        P,B,raw=panel(cls); C=P["close"]; idx=C.index; globals()["ROC6"]=(C/C.shift(126)-1).values; globals()['IDX']=idx; mon=month_ends(idx); c=COST[cls]; st=CFG[cls]["start"]
        cutoff=pd.Timestamp(U["asof_"+cls])-pd.Timedelta(days=3*365)
        firsts={s:raw[s].index[0] for s in raw}; inbt=[s for s in C.columns if firsts[s]<=cutoff]
        cnt=C.notna().cumsum(); elig=(cnt>=200)&pd.DataFrame({s:(s in inbt) for s in C.columns},index=idx)
        strategies=[]; sigs={}
        for fk,(fname,cfgs) in FAMILIES.items():
            for lab,fn in cfgs:
                S=fn(P,mon); key=fk+"|"+lab; sigs[key]=S
                eq,tr,ex,turn=run(P,S,elig,c,mon,st,szof(key)); m=summarize(eq,tr,ex,turn,cls)
                strategies.append(dict(key=key,family=fk,fname=fname,label=lab,m=m,eq=eq,tr=tr,sizing=szlabel(key))); print(cls,key,round(m["is"]["sharpe"],2),round(m["oos"]["sharpe"],2),round(ex,2),flush=True)
                if fk!="trendmom":
                    k2=key+" [cap10]"; eq,tr,ex,turn=run(P,S,elig,c,mon,st,("cap",CAPM)); m=summarize(eq,tr,ex,turn,cls)
                    strategies.append(dict(key=k2,family=fk,fname=fname+" – 1/10 per position, max 10",label=lab+" [1/10, max 10]",m=m,eq=eq,tr=tr,sizing=szlabel(k2))); print(cls,k2,round(m["is"]["sharpe"],2),round(m["oos"]["sharpe"],2),round(ex,2),flush=True)
        fam={}
        for s in strategies: fam.setdefault(s["family"],[]).append(s)
        famscore={f:float(np.median([s["m"]["is"]["sharpe"] for s in v])) for f,v in fam.items()}
        best={f:max(v,key=lambda s:s["m"]["is"]["sharpe"]) for f,v in fam.items()}
        ranked=sorted(famscore,key=lambda f:-famscore[f])
        top4=[best[f]["key"] for f in ranked[:4]]
        base4=[]
        for k in top4:
            b=k.replace(" [cap10]","")
            if b not in base4: base4.append(b)
        votes=sum((sigs[k]>0).astype(float) for k in base4); Sens=(votes>=2).astype(float); sigs["ensemble"]=Sens
        ensz=None if all(k.startswith("trendmom|") for k in top4) else None
        ens_cands=[]
        for ek,ez,el in [("ensemble",None,""),("ensemble [cap10]",("cap",CAPM)," [1/10, max 10]")]:
            eq,tr,ex,turn=run(P,Sens,elig,c,mon,st,ez)
            ens_cands.append(dict(key=ek,family="ensemble",fname="Ensemble score (votes of top-4 families, hold at ≥2/4)"+(" – 1/10 per position, max 10" if ez else ""),label="≥2 of: "+", ".join(k.split("|")[1] for k in top4)+el,m=summarize(eq,tr,ex,turn,cls),eq=eq,tr=tr,sizing=szlabel(ek)))
        ens=max(ens_cands,key=lambda s:s["m"]["is"]["sharpe"])
        allw=pd.DataFrame(1.0,index=idx,columns=C.columns); eq,tr,ex,turn=run(P,allw,elig,c,mon,st); ew=dict(key="ew_bh",family="bh",fname="Equal-weight buy & hold",label="monthly rebalance",m=summarize(eq,tr,ex,turn,cls),eq=eq,tr=tr)
        BP={"open":pd.DataFrame({"b":B["open"]}),"close":pd.DataFrame({"b":B["close"]})}
        eq,tr,ex,turn=run(BP,pd.DataFrame({"b":1.0},index=idx),pd.DataFrame({"b":B["close"].notna()},index=idx),c,pd.Series(False,index=idx),st); bm=dict(key="bench",family="bh",fname=CFG[cls]["bname"]+" buy & hold",label="",m=summarize(eq,tr,ex,turn,cls),eq=eq,tr=tr)
        winner_fam=ranked[0]; W=best[winner_fam]
        # Validator: winner and ensemble at 1.5x costs
        val={}
        for s in [W,ens]:
            bk=s["key"].replace(" [cap10]","")
            e2,t2,x2,u2=run(P,sigs[bk],elig,c*1.5,mon,st,szof(s["key"])); val[s["key"]]=summarize(e2,t2,x2,u2,cls)
        # per-asset: best family config per asset by IS Sharpe (single asset, same engine)
        per={}
        for sname in C.columns:
            Pa={k:P[k][[sname]] for k in P}; ea=pd.DataFrame({sname:C[sname].notna().cumsum()>=200},index=idx); row={"inbt":sname in inbt,"start":str(firsts[sname].date())}
            if sname in inbt:
                stA=max(pd.Timestamp(st),C[sname].dropna().index[min(200,C[sname].notna().sum()-1)])
                e0,_,_,_=run(Pa,pd.DataFrame({sname:1.0},index=idx),ea,c,pd.Series(False,index=idx),stA); row["bh"]=summarize(e0,[],1.0,0,cls)
                bestA=None
                for f in ranked[:6]:
                    k=best[f]["key"].replace(" [cap10]",""); ea2,ta2,xa2,ua2=run(Pa,sigs[k][[sname]],ea,c,pd.Series(False,index=idx),stA); ma=summarize(ea2,ta2,xa2,ua2,cls)
                    if bestA is None or ma["is"]["sharpe"]>bestA[1]["is"]["sharpe"]: bestA=(k,ma)
                row["best"]=bestA[0]; row["best_m"]={x:bestA[1][x] for x in ["cagr","sharpe","maxdd","trades","win"]}; row["best_oos"]={x:bestA[1]["oos"][x] for x in ["cagr","sharpe","maxdd"]}
            per[sname]=row
        # winner trades for chart markers
        names=list(C.columns); wtr=[]
        for t in W["tr"]: wtr.append([names[t[0]],str(idx[t[1]].date()),round(float(t[3]),6),str(idx[t[2]].date()) if t[2]>=0 else None,round(float(t[4]),6),round(float(t[5]),5)])
        def pack(s): m=dict(s["m"]); return dict(key=s["key"],family=s["family"],fname=s["fname"],label=s["label"],m=m,eq=weekly(s["eq"]),sizing=s.get("sizing","1/N"))
        OUT["classes"][cls]=dict(start=str(idx[np.searchsorted(idx,pd.Timestamp(st))].date()),is_end=CFG[cls]["is_end"],cost=c,bench=CFG[cls]["bname"],inbt=inbt,excluded=[s for s in C.columns if s not in inbt],
            strategies=[pack(s) for s in strategies]+[pack(x) for x in ens_cands if x is not ens],ensemble=pack(ens),ew=pack(ew),bm=pack(bm),famscore=famscore,ranked=ranked,best={f:best[f]["key"] for f in best},winner=W["key"],top4=top4,validator=val,per=per,trades=wtr)
        # store signals of winner/ensemble for current-signal step
        pd.to_pickle({"P":P,"winner":sigs[W["key"].replace(" [cap10]","")],"ensemble":Sens,"top4":{k:sigs[k.replace(" [cap10]","")] for k in top4},"inbt":inbt},os.path.join(D,f"_state_{cls}.pkl"))
    json.dump(OUT,open(os.path.join(D,"backtest.json"),"w"),default=float)
    print("backtest done")
