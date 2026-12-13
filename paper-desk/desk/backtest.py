"""Long/flat event-driven backtester on completed bars. Fill at the signal bar close; costs per side (fee+slippage).
Stops are checked on bar lows (gap-through fills at the open). Same engine drives research, validation and live signal state."""
import numpy as np
from .config import HOURS_PER_YEAR
def run(o,h,l,c,entry,exit_,atr_arr,stop_kind="atr",stop_param=3.0,be=None,max_hold=0,cost=0.0007):
    n=len(c); r=np.zeros(n); trades=[]
    pos=False; E=0.0; stop=0.0; ei=0
    for i in range(1,n):
        if pos:
            if l[i]<=stop:
                fill=min(o[i],stop); r[i]=fill/c[i-1]-1-cost
                trades.append((ei,i,E,fill,(fill*(1-cost))/(E*(1+cost))-1,"stop")); pos=False; continue
            r[i]=c[i]/c[i-1]-1
            if be is not None and h[i]>=E*(1+be): stop=max(stop,E)
            if exit_[i] or (max_hold and i-ei>=max_hold):
                r[i]-=cost; trades.append((ei,i,E,c[i],(c[i]*(1-cost))/(E*(1+cost))-1,"exit" if exit_[i] else "time")); pos=False; continue
        elif entry[i]:
            a=atr_arr[i]
            if stop_kind=="atr" and not (a==a and a>0): continue
            E=c[i]; ei=i; pos=True; r[i]-=cost
            stop=E-stop_param*a if stop_kind=="atr" else E*(1-stop_param)
    state=dict(in_position=pos,entry_price=E if pos else None,stop=stop if pos else None,entry_index=ei if pos else None)
    return r,trades,state
def metrics(r,trades):
    r=np.asarray(r); n=len(r)
    eq=np.cumprod(1+r); total=float(eq[-1]-1) if n else 0.0
    sd=r.std(); sharpe=float(r.mean()/sd*np.sqrt(HOURS_PER_YEAR)) if sd>0 else 0.0
    peak=np.maximum.accumulate(eq); mdd=float((eq/peak-1).min()) if n else 0.0
    tr=np.array([t[4] for t in trades]) if trades else np.array([])
    wins=tr[tr>0].sum(); losses=-tr[tr<0].sum()
    pf=float(wins/losses) if losses>0 else (float("inf") if wins>0 else 0.0)
    half=n//2
    h1=float(np.prod(1+r[:half])-1); h2=float(np.prod(1+r[half:])-1)
    ex_best=float(tr.sum()-tr.max()) if len(tr) else 0.0
    years=n/HOURS_PER_YEAR
    cagr=float((1+total)**(1/years)-1) if years>0 and total>-1 else -1.0
    exposure=float(np.mean(r!=0)) if n else 0.0
    return dict(trades=int(len(tr)),total_return=total,cagr=cagr,sharpe=sharpe,max_dd=mdd,profit_factor=pf if np.isfinite(pf) else 99.0,
                expectancy=float(tr.mean()) if len(tr) else 0.0,win_rate=float((tr>0).mean()) if len(tr) else 0.0,
                best_trade=float(tr.max()) if len(tr) else 0.0,sum_ex_best=ex_best,half1=h1,half2=h2,exposure=exposure)
