#!/usr/bin/env python3
"""Paper Desk orchestrator. python paper-desk/run.py [--research]
PAPER TRADING ONLY: public market data in, simulated fills out. No keys, no order endpoints, no real money."""
import os, sys, json, time, traceback, csv
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
from desk import config as C
from desk.data import crypto_1h, stock_daily, latest_prices
from desk import agents as A
from desk.execution import new_ledger, execute, equity_of
from desk.chief import write_brief
AG=[("00","Chief of Staff","Writes brief.json for the human briefs (2x daily), relays kill status"),
    ("01","Market Scout","Hourly: trend, volatility regime, Hurst, RSI, BTC regime. Never recommends trades"),
    ("02","Strategy Researcher","Nightly ~01:00 UTC: 6 strategy families x 6 parameter sets x each coin, 7-test gate on in-sample data"),
    ("03","Validator","After research: re-tests gate winners on out-of-sample data at 1.5x costs. Accept/reject only"),
    ("04","Portfolio Manager","Hourly: merges correlated bets, inverse-vol sizing to ~12% vol, max 50% per position"),
    ("05","Risk Officer","Hourly: 3x max gross (final veto), -10% DD halves size, -20% DD flat, -2% day halt, kill switch"),
    ("06","Execution Trader","Hourly: paper fills at latest public price with 0.05% fee + 2bp slippage; ledger from 10,000 USD")]
def main():
    os.makedirs(C.STATE,exist_ok=True); t0=time.time()
    force="--research" in sys.argv
    status=A.load("agents.json",{}) or {}; status.setdefault("agents",{})
    def mark(code,ok,summary):
        a=next(x for x in AG if x[0]==code)
        status["agents"][code]=dict(code=code,name=a[1],role=a[2],last_run_utc=A.now_iso(),status="ok" if ok else "error",output=summary)
        print(f"[{code} {a[1]}] {'OK' if ok else 'ERROR'}: {summary}",flush=True)
    data={}; failed=[]
    for s in C.CRYPTO:
        try:
            df,src=crypto_1h(s)
            if len(df)<24*200: raise RuntimeError(f"only {len(df)} bars")
            data[s]=(df,src)
        except Exception as e: failed.append(f"{s}: {str(e)[:80]}")
    stocks={}
    for s in C.STOCKS:
        try: stocks[s]=stock_daily(s)
        except Exception as e: failed.append(f"{s}: {str(e)[:80]}")
    status["data"]=dict(fetched=len(data),failed=failed,sources=sorted(set(v[1] for v in data.values())))
    if "BTC" not in data:
        mark("01",False,"BTC data unavailable; desk skipped this hour (no trades)"); A.save("agents.json",status); write_brief(status,None,[]); return 1
    try: sc,msg=A.scout(data,stocks); mark("01",True,msg)
    except Exception as e: mark("01",False,repr(e)[:200]); traceback.print_exc()
    res=A.load("research.json")
    due=force or res is None or (pd.Timestamp.now('UTC').hour==C.RESEARCH_HOUR_UTC and (pd.Timestamp.now('UTC')-pd.Timestamp(res["generated_utc"])).total_seconds()>20*3600)
    if due:
        try: res,msg=A.researcher(data); mark("02",True,msg)
        except Exception as e: mark("02",False,repr(e)[:200]); traceback.print_exc()
        try: val,msg=A.validator(data,res or {}); mark("03",True,msg)
        except Exception as e: mark("03",False,repr(e)[:200]); traceback.print_exc()
    val=A.load("validated.json",{}) or {}
    L=A.load("ledger.json") or new_ledger()
    last={s:float(df.close.iloc[-1]) for s,(df,_) in data.items()}
    prices=latest_prices(list(data),last)
    px={s:v[0] for s,v in prices.items()}
    eq0=equity_of(L,px); today=pd.Timestamp.now('UTC').strftime("%Y-%m-%d")
    if L.get("day_start",{}).get("date")!=today: L["day_start"]=dict(date=today,equity=round(eq0,2))
    try: port,msg=A.portfolio(data,val); mark("04",True,msg)
    except Exception as e: port={"targets":{}}; mark("04",False,repr(e)[:200]); traceback.print_exc()
    for s,p in L["positions"].items(): p["last_px"]=px.get(s,p["last_px"])
    try: rk,msg=A.risk(port,L,eq0); mark("05",True,msg)
    except Exception as e: rk={"approved_targets":{s:{"weight":0.0,"strategy":None} for s in L["positions"]},"kill":True}; mark("05",False,"risk error -> flatten: "+repr(e)[:150]); traceback.print_exc()
    try: fills,eq,msg=execute(L,rk["approved_targets"],prices,data); mark("06",True,msg)
    except Exception as e: fills=[]; mark("06",False,repr(e)[:200]); traceback.print_exc()
    status["last_run_utc"]=A.now_iso(); status["runtime_s"]=round(time.time()-t0,1)
    write_brief(status,prices,fills); mark("00",True,"brief.json written"); A.save("agents.json",status)
    print("runtime",round(time.time()-t0,1),"s"); return 0
if __name__=="__main__": sys.exit(main())
