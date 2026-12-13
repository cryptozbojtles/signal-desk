"""06 Execution Trader (PAPER). Simulated fills only, at the latest public price, with fee and slippage. No exchange connection."""
import csv, os
import pandas as pd
from . import config as C
from .agents import load, save, sp, now_iso, clean
COLS=["id","time_utc","symbol","side","qty","price","ref_price","notional","fee","slippage_cost","reason","strategy","realized_pnl"]
def new_ledger(): return dict(cash=C.START_EQUITY,positions={},start_equity=C.START_EQUITY,peak_equity=C.START_EQUITY,day_start={},created_utc=now_iso(),next_trade_id=1)
def equity_of(L,px): return L["cash"]+sum(p["qty"]*px.get(s,p.get("last_px",p["avg_px"])) for s,p in L["positions"].items())
def _log(L,rows,t,sym,side,qty,fill,ref,reason,strat,pnl):
    notional=qty*fill; fee=notional*C.FEE; slip=abs(fill-ref)*qty
    rows.append(dict(id=L["next_trade_id"],time_utc=t,symbol=sym,side=side,qty=round(qty,8),price=round(fill,8),ref_price=round(ref,8),notional=round(notional,2),
                     fee=round(fee,4),slippage_cost=round(slip,4),reason=reason,strategy=strat or "",realized_pnl=round(pnl,2) if pnl is not None else ""))
    L["next_trade_id"]+=1; return fee
def _sell(L,rows,t,sym,qty,fill,ref,reason):
    p=L["positions"][sym]; fee=qty*fill*C.FEE
    pnl=(fill-p["avg_px"])*qty-fee-p.get("entry_fee_per_unit",0)*qty
    _log(L,rows,t,sym,"SELL",qty,fill,ref,reason,p.get("strategy"),pnl)
    L["cash"]+=qty*fill-fee; p["qty"]-=qty
    if p["qty"]<=1e-12: del L["positions"][sym]
def _buy(L,rows,t,sym,qty,fill,ref,reason,strat,stop):
    fee=qty*fill*C.FEE; _log(L,rows,t,sym,"BUY",qty,fill,ref,reason,strat,None); L["cash"]-=qty*fill+fee
    p=L["positions"].get(sym)
    if p:
        tot=p["qty"]+qty; p["avg_px"]=(p["avg_px"]*p["qty"]+fill*qty)/tot; p["entry_fee_per_unit"]=(p.get("entry_fee_per_unit",0)*p["qty"]+fee)/tot; p["qty"]=tot
    else: L["positions"][sym]=dict(qty=qty,avg_px=fill,entry_fee_per_unit=fee/qty,entry_time=t,strategy=strat,stop=stop,last_px=fill,last_checked=t)
    if stop is not None: L["positions"][sym]["stop"]=stop
def stop_checks(L,data,rows):
    for sym in list(L["positions"]):
        p=L["positions"][sym]; st=p.get("stop")
        if st is None or sym not in data: continue
        df=data[sym][0]; bars=df[df.index>=pd.Timestamp(p["last_checked"])]
        hit=bars[bars.low<=st]
        if len(hit):
            b=hit.iloc[0]; ref=min(b.open,st); fill=ref*(1-C.SLIP)
            _sell(L,rows,str(hit.index[0]+pd.Timedelta(hours=1)).replace("+00:00","Z"),sym,p["qty"],fill,ref,"stop hit (1h bar low)")
        else: p["last_checked"]=str(df.index[-1]+pd.Timedelta(hours=1))
def execute(L,approved,prices,data):
    t=now_iso(); rows=[]
    stop_checks(L,data,rows)
    px={s:v[0] for s,v in prices.items() if v[0]}
    eq=equity_of(L,px)
    orders=[]
    for sym,a in approved.items():
        if sym not in px: continue
        cur=L["positions"].get(sym,{}).get("qty",0.0)*px[sym]; tgt=a["weight"]*eq; diff=tgt-cur
        if abs(diff)<C.PORTFOLIO["rebalance_band"]*eq and not (tgt==0 and cur>0): continue
        if diff==0: continue
        orders.append((diff,sym,a))
    for diff,sym,a in sorted(orders,key=lambda o:o[0]):    # sells first
        ref=px[sym]
        if diff<0:
            q=min(L["positions"][sym]["qty"],-diff/ref); _sell(L,rows,t,sym,q,ref*(1-C.SLIP),ref,"kill switch" if a.get("strategy") is None and (load("kill.json",{}) or {}).get("kill") else ("risk/portfolio target reduced" if a["weight"]>0 else "signal exit / target 0"))
        else:
            fill=ref*(1+C.SLIP); _buy(L,rows,t,sym,diff/fill,fill,ref,"approved target",a.get("strategy"),a.get("stop"))
    for s,p in L["positions"].items():
        if s in px: p["last_px"]=px[s]
    eq=equity_of(L,px); L["peak_equity"]=max(L.get("peak_equity",C.START_EQUITY),eq)
    f=sp("trades.csv"); new=not os.path.exists(f)
    with open(f,"a",newline="") as fh:
        w=csv.DictWriter(fh,fieldnames=COLS)
        if new: w.writeheader()
        for r in rows: w.writerow(r)
    gross=sum(p["qty"]*px.get(s,p["last_px"]) for s,p in L["positions"].items())
    e=sp("equity.csv"); new=not os.path.exists(e)
    with open(e,"a") as fh:
        if new: fh.write("time_utc,equity,cash,positions_value,gross_leverage\n")
        fh.write(f"{t},{eq:.2f},{L['cash']:.2f},{gross:.2f},{gross/eq if eq>0 else 0:.4f}\n")
    L["last_run_utc"]=t; save("ledger.json",clean(L))
    return rows,eq,f"{len(rows)} paper fills, equity {eq:,.2f} USD, {len(L['positions'])} open positions"
