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
def _desk_main():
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
# ---------------- run history (paper-desk/state/runs.json, last 48 runs) ----------------
RUNS_KEEP=48; BRIEF_RUNS=10
def _iso(ts): return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
def next_scheduled_utc(now=None):
    """Next hourly :23 UTC slot strictly after now (matches cron '23 * * * *')."""
    now=pd.Timestamp.now("UTC") if now is None else pd.Timestamp(now)
    return now+pd.Timedelta(minutes=60)   # desk loop: roughly hourly from the dispatch, not tied to a cron minute
def _trigger():
    ev=os.environ.get("GITHUB_EVENT_NAME","").strip()
    if ev=="schedule": return "Scheduled"
    if ev=="workflow_dispatch": return "Manual"
    if ev: return ev
    return "Local" if not os.environ.get("GITHUB_ACTIONS") else "Unknown"
def _run_url():
    rid=os.environ.get("GITHUB_RUN_ID","").strip(); repo=os.environ.get("GITHUB_REPOSITORY","").strip()
    if not rid or not repo: return None
    return os.environ.get("GITHUB_SERVER_URL","https://github.com").rstrip("/")+"/"+repo+"/actions/runs/"+rid
def _record_run(entry):
    runs=A.load("runs.json",[]) or []
    if isinstance(runs,dict): runs=runs.get("runs",[])
    runs=[r for r in runs if isinstance(r,dict)]+[entry]
    runs=runs[-RUNS_KEEP:]
    A.save("runs.json",runs); return runs
def _annotate_brief(runs):
    b=A.load("brief.json",None)
    if not isinstance(b,dict): return
    last=runs[-1] if runs else None
    b["last_run"]=dict(last or {}, next_expected_scheduled_utc=_iso(next_scheduled_utc()),
                       next_expected_note="the desk loop dispatches the desk about 58-60 minutes after its previous dispatch; this is only a rough estimate",
                       schedule="hourly (self-chaining loop; GitHub cron as backup): .github/workflows/desk-loop.yml dispatches paper-desk.yml about once an hour; runs it starts show as Manual (workflow_dispatch). GitHub cron 23 * * * * is kept as backup")
    b["runs"]=list(reversed(runs[-BRIEF_RUNS:]))  # newest first
    try:
        import follower as FW
        v=FW.brief_view()
        if v: b["follower"]=v
    except Exception as e: print("warning: follower brief view:",repr(e),flush=True)
    A.save("brief.json",b)
def main():
    os.makedirs(C.STATE,exist_ok=True)
    start=pd.Timestamp.now("UTC"); before=(A.load("research.json",{}) or {}).get("generated_utc")
    agents_before={k:(v or {}).get("last_run_utc") for k,v in ((A.load("agents.json",{}) or {}).get("agents") or {}).items()}
    rc=1; outcome="error: run did not finish"
    try:
        rc=_desk_main()
        st=A.load("agents.json",{}) or {}
        if rc==0: outcome="ok"
        else:
            a01=(st.get("agents") or {}).get("01") or {}
            outcome="error: "+(a01.get("output") or "exit code "+str(rc))
        errs=[k+" "+str(v.get("name"))+": "+str(v.get("output")) for k,v in (st.get("agents") or {}).items()
              if v.get("status")=="error" and v.get("last_run_utc")!=agents_before.get(k)]
        if rc==0 and errs: outcome="ok (agent errors: "+"; ".join(errs)[:300]+")"
    except BaseException as e:
        rc=1; outcome="error: "+type(e).__name__+": "+str(e)[:200]
        try: _finish(start,before,outcome)
        finally: raise
    _finish(start,before,outcome)
    return rc
def _finish(start,research_before,outcome):
    fstat="ok"   # Signal Follower bot (second paper bot, own state in paper-desk/state/follower/); never fails the desk run
    try:
        import follower as FW
        fstat="ok" if FW.run() is not None else "waiting for data"
    except Exception as e:
        fstat="error: "+type(e).__name__+": "+str(e)[:150]; traceback.print_exc()
    print("follower:",fstat,flush=True)
    try:
        st=A.load("agents.json",{}) or {}; d=st.get("data") or {}
        after=(A.load("research.json",{}) or {}).get("generated_utc")
        research_ran=bool(after and after!=research_before)
        fetched=d.get("fetched"); failed=d.get("failed") or []
        num=os.environ.get("GITHUB_RUN_NUMBER","").strip()
        entry=dict(start_utc=_iso(start), end_utc=_iso(pd.Timestamp.now("UTC")),
                   trigger=_trigger(), event=os.environ.get("GITHUB_EVENT_NAME") or None,
                   run_number=int(num) if num.isdigit() else None, run_id=os.environ.get("GITHUB_RUN_ID") or None,
                   run_url=_run_url(), research_ran=research_ran,
                   data_fetched=fetched, data_failed=len(failed) if isinstance(failed,list) else failed,
                   runtime_s=round((pd.Timestamp.now("UTC")-start).total_seconds(),1), outcome=outcome, follower=fstat)
        runs=_record_run(entry); _annotate_brief(runs)
        print("run logged:",json.dumps(entry),flush=True)
    except Exception as e:
        print("warning: could not record run history:",repr(e),flush=True)
if __name__=="__main__": sys.exit(main())

