#!/usr/bin/env python3
"""Build desk.html (self-contained) from paper-desk/state. Stdlib only. Usage: build_page.py OUT.html"""
import json, os, re, sys, csv
H=os.path.dirname(os.path.abspath(__file__)); ST=os.environ.get("PAPER_STATE_DIR",os.path.join(H,"state"))
def j(n):
    try: return json.load(open(os.path.join(ST,n)))
    except Exception: return None
def rows(n):
    try: return list(csv.DictReader(open(os.path.join(ST,n))))
    except Exception: return []
tpl=open(os.path.join(H,"..","template.html"),encoding="utf-8").read()
css=re.search(r"<style>(.*?)</style>",tpl,re.S).group(1)
eq=rows("equity.csv")
D=dict(brief=j("brief.json"),scout=j("scout.json"),research=j("research.json"),validated=j("validated.json"),portfolio=j("portfolio.json"),risk=j("risk.json"),
       agents=j("agents.json"),trades=rows("trades.csv")[-300:],equity=[[r["time_utc"],float(r["equity"])] for r in eq][-5000:],kill=j("kill.json"))
html=r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Paper Desk - 7 agents</title><style>"""+css+r"""
.banner{background:#3a1020;border:1px solid var(--r);color:#ffd6e0;text-align:center;padding:8px;font:700 13px var(--mono);letter-spacing:.5px}
.ag{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px}.agc{background:var(--p2);border-radius:8px;padding:9px;border-left:3px solid var(--g)}.agc.err{border-left-color:var(--r)}
.agc b{font-size:12.5px}.agc .s{color:var(--mu);font-size:11px;margin:3px 0}.agc .o{font:11.5px var(--mono);color:#cfd5de}
.g2{display:grid;grid-template-columns:1.4fr 1fr;gap:12px}@media(max-width:1000px){.g2{grid-template-columns:1fr}}
.gauge{margin:6px 0}.gauge .bar{height:8px;background:var(--p2);border-radius:5px;overflow:hidden}.gauge .bar i{display:block;height:100%}
td{padding:4px 6px;border-bottom:1px solid var(--ln);text-align:right;font-family:var(--mono)}td:first-child,th:first-child{text-align:left}
a{color:var(--bl)}
</style></head><body>
<div class="banner">PAPER TRADING &ndash; simulated money only &bull; no exchange keys, no orders &bull; not financial advice</div>
<nav><div class="logo">&#9881; Paper Desk <span class="m" style="font-weight:400;font-size:12px">7-agent simulated trading desk</span></div>
<div class="right"><a href="index.html">&larr; Signal Desk</a><a href="brief.json">brief.json</a><span class="mono" id="asof"></span></div></nav>
<div class="wrap">
<div class="pan"><h3>Agent status board</h3><div class="ag" id="ag"></div></div>
<div class="g2"><div class="pan"><h3>Paper equity (virtual 10,000 USD start)</h3><div class="kp" id="kp"></div><canvas id="cv" style="height:260px"></canvas><div class="st" id="eqn"></div></div>
<div class="pan"><h3>Risk Officer gauges</h3><div id="risk"></div></div></div>
<div class="g2"><div class="pan"><h3>Open paper positions</h3><div class="tw" id="pos"></div></div><div class="pan"><h3>Validator verdicts (out-of-sample, 1.5x costs)</h3><div class="tw" id="val"></div></div></div>
<div class="pan"><h3>Strategy leaderboard (in-sample, net of 0.05% fee + 2bp slippage per side) &amp; 7-test gate</h3><div class="st" id="rsn"></div><div class="tw" id="lead"></div></div>
<div class="g2"><div class="pan"><h3>Market Scout (describes, never recommends)</h3><div class="tw" id="sc"></div></div><div class="pan"><h3>Paper trade log</h3><div class="tw" id="tl"></div></div></div>
<div class="pan st">All times UTC. Data: Binance public market data (1h bars, crypto), Yahoo (daily, SPY/QQQ). Simulated fills at the latest public price. Backtests and paper results are not predictions. Not financial advice.</div>
</div>
<script>const D=/*__DATA__*/null;</script><script>
"use strict";var $=function(i){return document.getElementById(i)};
function f(x,d){return x==null||!isFinite(x)?"–":(+x).toLocaleString("en-US",{maximumFractionDigits:d==null?2:d,minimumFractionDigits:d==null?2:0})}
function pc(x,d){return x==null||!isFinite(x)?"–":(x*100).toFixed(d==null?1:d)+"%"}
function e(s){return String(s==null?"–":s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})}
function tbl(h,r){return"<table><tr>"+h.map(function(x){return"<th>"+x+"</th>"}).join("")+"</tr>"+(r.length?r.map(function(x){return"<tr>"+x.map(function(c){return"<td>"+c+"</td>"}).join("")+"</tr>"}).join(""):'<tr><td colspan="'+h.length+'" class="m">none</td></tr>')+"</table>"}
var B=D.brief||{},A=(D.agents||{}).agents||{};$("asof").textContent="updated "+(B.generated_utc||"–");
var codes=["00","01","02","03","04","05","06"];
$("ag").innerHTML=codes.map(function(c){var a=A[c]||{name:"(not run yet)",role:"",status:"–",output:"waiting for first run"};return'<div class="agc'+(a.status==="error"?" err":"")+'"><b>'+c+" / "+e(a.name)+'</b><div class="s">'+e(a.role)+'</div><div class="s">last run: '+e(a.last_run_utc)+" &bull; "+e(a.status)+'</div><div class="o">'+e(a.output)+"</div></div>"}).join("");
var ac=B.account||{};$("kp").innerHTML=[["Equity",f(ac.equity_usd)+" $"],["Total P/L",f(ac.total_pl_usd)+" $ ("+f(ac.total_pl_pct,3)+"%)"],["Day P/L",f(ac.day_pl_usd)+" $"],["Cash",f(ac.cash_usd)+" $"],["Open positions",(B.open_positions||[]).length],["Paper trades",B.total_trades||0]].map(function(k){return'<div class="k"><div class="l">'+k[0]+'</div><div class="v">'+k[1]+"</div></div>"}).join("");
$("eqn").textContent=B.headline||"";
(function(){var c=$("cv"),p=D.equity||[],r=c.getBoundingClientRect(),dp=window.devicePixelRatio||1;c.width=r.width*dp;c.height=r.height*dp;var x=c.getContext("2d");x.scale(dp,dp);var W=r.width,H=r.height;
 if(p.length<2){x.fillStyle="#8a93a3";x.fillText("Equity curve appears after the second hourly run ("+p.length+" point so far: "+(p[0]?f(p[0][1]):"–")+" $)",10,20);return}
 var v=p.map(function(q){return q[1]}),mn=Math.min.apply(0,v.concat([10000])),mx=Math.max.apply(0,v.concat([10000]));if(mx-mn<1){mx+=50;mn-=50}
 function Y(y){return H-20-(y-mn)/(mx-mn)*(H-30)}x.strokeStyle="#262b33";x.beginPath();x.moveTo(40,Y(10000));x.lineTo(W,Y(10000));x.stroke();x.fillStyle="#8a93a3";x.font="11px monospace";x.fillText(f(mx,0),2,12);x.fillText(f(mn,0),2,H-22);
 x.strokeStyle=v[v.length-1]>=10000?"#19e68c":"#ff3d71";x.lineWidth=2;x.beginPath();v.forEach(function(y,i){var X=40+i/(v.length-1)*(W-44);i?x.lineTo(X,Y(y)):x.moveTo(X,Y(y))});x.stroke();
 x.fillText(p[0][0].slice(0,16),40,H-4);x.fillText(p[p.length-1][0].slice(0,16),W-120,H-4)})();
var R=B.risk||{};function g(l,val,lim,txt,bad){var w=Math.min(100,Math.abs(val/lim)*100);return'<div class="gauge"><div class="row"><span>'+l+'</span><span class="sp"></span><span class="mono '+(bad?"r":"g")+'">'+txt+'</span></div><div class="bar"><i style="width:'+w+'%;background:'+(bad?"#ff3d71":w>60?"#ff9f1c":"#19e68c")+'"></i></div></div>'}
$("risk").innerHTML='<div class="k" style="margin-bottom:8px"><div class="l">Kill switch</div><div class="v '+(R.kill?"r":"g")+'">'+(R.kill?"ON - flat, no trading":"off")+"</div></div>"+
 g("Drawdown (halve at -10%, flat at -20%)",R.drawdown_pct||0,-20,f(R.drawdown_pct)+"%",(R.drawdown_pct||0)<=-10)+g("Day P/L (halt at -2%)",Math.min(0,R.day_pl_pct||0),-2,f(R.day_pl_pct,3)+"%",R.daily_halt)+
 g("Gross leverage (hard max 3x)",R.approved_gross||0,3,f(R.approved_gross)+"x",(R.approved_gross||0)>3)+'<div class="st">Size multiplier: '+e(R.size_multiplier)+"<br>Flags: "+e((R.flags||[]).join("; ")||"none")+"<br>Vetoes: "+e((R.vetoes||[]).join("; ")||"none")+"</div>";
$("pos").innerHTML=tbl(["Symbol","Qty","Entry","Last","Value $","Unreal. $","Stop","Strategy"],(B.open_positions||[]).map(function(p){return[p.symbol,f(p.qty,6),f(p.avg_entry,4),f(p.last_price,4),f(p.value_usd),'<span class="'+(p.unrealized_pnl_usd>=0?"g":"r")+'">'+f(p.unrealized_pnl_usd)+"</span>",f(p.stop,4),e(p.strategy)]}));
var V=D.validated||{};$("val").innerHTML='<div class="st">'+e(V.generated_utc)+"</div>"+tbl(["Strategy","Verdict","OOS trades","OOS Sharpe","OOS return","OOS max DD","Failed"],(V.verdicts||[]).map(function(v){var o=v.oos||{};return[e(v.id),'<span class="pill '+(v.verdict==="ACCEPT"?"BUY":"EXIT")+'">'+v.verdict+"</span>",o.trades,f(o.sharpe),pc(o.total_return),pc(o.max_dd),e((v.reasons||[]).join(", "))]}));
var Rs=D.research||{};$("rsn").textContent="Run "+(Rs.generated_utc||"–")+": "+(Rs.tested||0)+" tested, "+(Rs.passed_gate||0)+" passed the gate. In-sample "+((Rs.in_sample||[]).join(" to "))+"; out-of-sample "+((Rs.out_of_sample||[]).join(" to "))+". Gate: trades>=30, expectancy>0, Sharpe>0.8, max DD>-35%, profit factor>1.1, profitable without best trade, both halves profitable.";
$("lead").innerHTML=tbl(["Strategy","Gate","Trades","Sharpe","Return","Max DD","PF","Win%","Failed tests"],(Rs.leaderboard||[]).map(function(s){return[e(s.id),'<span class="pill '+(s.passed?"BUY":"WAIT")+'">'+(s.passed?"PASS":"FAIL")+"</span>",s.trades,f(s.sharpe),pc(s.total_return),pc(s.max_dd),f(s.profit_factor),pc(s.win_rate,0),e((s.failed_tests||[]).join(", "))]}));
var S=D.scout||{};$("sc").innerHTML='<div class="st">BTC regime: <b>'+e(S.btc_regime)+"</b> &bull; changes: "+e((S.changes||[]).join("; ")||"none")+"</div>"+tbl(["Market","Price","Trend (D)","Vol regime","ATR pct","Hurst","RSI14"],(S.markets||[]).map(function(m){return[m.symbol+' <span class="m">'+m.bar+"</span>",f(m.price,4),'<span class="'+(m.trend==="uptrend"?"g":m.trend==="downtrend"?"r":"o")+'">'+m.trend+"</span>",m.vol_regime,f(m.atr_percentile,0),f(m.hurst,2)+" "+m.hurst_label,f(m.rsi14,1)]}));
$("tl").innerHTML=tbl(["Time UTC","Sym","Side","Qty","Price","Fee $","Slip $","P/L $","Reason"],(D.trades||[]).slice().reverse().map(function(t){return[e(t.time_utc),t.symbol,'<span class="'+(t.side==="BUY"?"g":"r")+'">'+t.side+"</span>",f(+t.qty,6),f(+t.price,4),f(+t.fee,2),f(+t.slippage_cost,2),t.realized_pnl===""?"–":f(+t.realized_pnl),e(t.reason)]}));
</script></body></html>"""
out=sys.argv[1] if len(sys.argv)>1 else os.path.join(H,"desk.html")
open(out,"w",encoding="utf-8").write(html.replace("/*__DATA__*/null",json.dumps(D,separators=(",",":")).replace("</","<\\/")))
print("wrote",out,os.path.getsize(out),"bytes")
