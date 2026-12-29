"""00 Chief of Staff data: brief.json, a self-explanatory summary for the human briefs."""
import csv, os
import pandas as pd
from . import config as C
from .agents import load, save, sp, now_iso, clean
def _trades():
    try: return list(csv.DictReader(open(sp("trades.csv"))))
    except Exception: return []
def write_brief(status,prices,fills):
    L=load("ledger.json",{}) or {}; rk=load("risk.json",{}) or {}; sc=load("scout.json",{}) or {}; rs=load("research.json",{}) or {}; va=load("validated.json",{}) or {}; pm=load("portfolio.json",{}) or {}
    eq_rows=[]
    try: eq_rows=list(csv.DictReader(open(sp("equity.csv"))))
    except Exception: pass
    eq=float(eq_rows[-1]["equity"]) if eq_rows else C.START_EQUITY
    day=(L.get("day_start") or {}).get("equity",eq)
    now=pd.Timestamp.now('UTC'); tr=_trades()
    recent=[t for t in tr if pd.Timestamp(t["time_utc"])>=now-pd.Timedelta(hours=24)]
    pos=[dict(symbol=s,qty=p["qty"],avg_entry=p["avg_px"],last_price=p.get("last_px"),value_usd=p["qty"]*p.get("last_px",p["avg_px"]),
              unrealized_pnl_usd=(p.get("last_px",p["avg_px"])-p["avg_px"])*p["qty"],stop=p.get("stop"),strategy=p.get("strategy"),since_utc=p.get("entry_time")) for s,p in (L.get("positions") or {}).items()]
    accepted=va.get("approved",[])
    headline=("KILL SWITCH ON - desk flat, no trading. " if rk.get("kill") else "")+(f"{len(pos)} open paper position(s). " if pos else "Flat (no open positions). ")+             (f"{len(accepted)} strategy(ies) approved by the Validator." if accepted else "No strategy passed the Validator, so the desk stays flat by design.")
    b=dict(
      title="Paper Desk brief data (PAPER TRADING - simulated money, not financial advice)",
      generated_utc=now_iso(), headline=headline,
      how_to_read="All money is simulated (virtual 10,000 USD start). Times are UTC (Warsaw = UTC+1 in winter). trades_last_24h lists every paper fill in the last 24 hours; filter by time_utc for 'since last brief'.",
      urls=dict(page="https://cryptozbojtles.github.io/signal-desk/desk.html",brief_pages="https://cryptozbojtles.github.io/signal-desk/brief.json",
                brief_raw="https://raw.githubusercontent.com/cryptozbojtles/signal-desk/main/paper-desk/state/brief.json"),
      account=dict(equity_usd=round(eq,2),start_equity_usd=C.START_EQUITY,total_pl_usd=round(eq-C.START_EQUITY,2),total_pl_pct=round((eq/C.START_EQUITY-1)*100,3),
                   day_pl_usd=round(eq-day,2),day_pl_pct=round((eq/day-1)*100 if day else 0,3),cash_usd=round(L.get("cash",C.START_EQUITY),2),peak_equity_usd=L.get("peak_equity")),
      open_positions=pos,
      trades_last_24h=recent, total_trades=len(tr), last_trade=tr[-1] if tr else None,
      regime=dict(btc_regime=sc.get("btc_regime"),changes_last_run=sc.get("changes",[]),
                  markets=[dict(symbol=m["symbol"],trend=m["trend"],vol_regime=m["vol_regime"],hurst=m["hurst_label"],rsi14=m.get("rsi14")) for m in sc.get("markets",[])]),
      research=dict(generated_utc=rs.get("generated_utc"),tested=rs.get("tested"),passed_gate=rs.get("passed_gate"),candidates=rs.get("candidates",[]),fail_counts=rs.get("fail_counts")),
      validator=dict(generated_utc=va.get("generated_utc"),window=va.get("window"),holdout_window=rs.get("out_of_sample"),approved=accepted,
                     approved_details=[dict(id=v["id"],holdout={k:(v.get("holdout") or v.get("oos") or {}).get(k) for k in ("trades","total_return","sharpe","profit_factor","max_dd","win_rate")}) for v in va.get("verdicts",[]) if v["verdict"]=="ACCEPT"],
                     rejected=[dict(id=v["id"],reasons=v["reasons"],holdout={k:(v.get("holdout") or v.get("oos") or {}).get(k) for k in ("trades","total_return","sharpe","profit_factor","max_dd","win_rate")}) for v in va.get("verdicts",[]) if v["verdict"]!="ACCEPT"],
                     holdout={v["id"]:{k:(v.get("holdout") or v.get("oos") or {}).get(k) for k in ("trades","total_return","sharpe","profit_factor","max_dd","win_rate")} for v in va.get("verdicts",[])}),
      portfolio=dict(kept=pm.get("kept",[]),merged=pm.get("merged",[]),gross_target=pm.get("gross")),
      risk=dict(kill=rk.get("kill",False),drawdown_pct=round((rk.get("drawdown") or 0)*100,2),day_pl_pct=round((rk.get("day_pl") or 0)*100,3),size_multiplier=rk.get("size_multiplier"),
                daily_halt=rk.get("daily_halt"),approved_gross=rk.get("approved_gross"),max_gross=C.RISK["max_gross"],flags=rk.get("flags",[]),vetoes=rk.get("vetoes",[])),
      kill_switch=dict(on=bool(rk.get("kill",False)),file="paper-desk/state/kill.json",how='set {"kill": true} to flatten and stop; {"kill": false} to resume (takes effect next hourly run)'),
      agents=status.get("agents",{}), data=status.get("data",{}),
      schedule=dict(desk_runs="hourly (self-chaining loop; GitHub cron as backup)",researcher="nightly 01:23 UTC (02:23 Warsaw winter)",signal_desk_refresh="05:35 UTC daily, dispatched by the desk loop (GitHub cron as backup)"),
      disclaimer="PAPER TRADING ONLY. No exchange keys, no orders, no real money. Not financial advice.")
    save("brief.json",clean(b))
