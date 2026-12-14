(function(){
"use strict";
var REPO="cryptozbojtles/signal-desk";
function fp(x){if(x==null||!isFinite(x))return"-";var a=Math.abs(x);return a>=1000?x.toLocaleString("en-US",{maximumFractionDigits:2}):a>=1?x.toFixed(2):a>=0.01?x.toFixed(4):x.toPrecision(4);}
function pc(x,d){return x==null||!isFinite(x)?"-":(x*100).toFixed(d==null?1:d)+"%";}
function sp(x,d){return x==null||!isFinite(x)?"-":(x>=0?"+":"")+(x*100).toFixed(d==null?1:d)+"%";}
function f2(x){return x==null||!isFinite(x)?"-":x.toFixed(2);}
var ENGLISH={near:1,night:1,link:1,meta:1,cake:1,all:1,now:1,hold:1};
var STATE={
"BUY":{means:"Fresh breakout. The Donchian rule bought within the last 5 bars (a daily close above the 55-day high) and is still in its position.",todo:function(a,c){var d=c.price/c.trigger-1,sd=1-c.stop/c.price;return "BUY is the fresh-entry state. The rule buys at the next open after the signal close, with the stop 3x ATR(20) below the entry. Price is now "+sp(d)+" versus the entry level "+fp(c.trigger)+", and the stop sits "+pc(sd)+" below the current price. If the price has already run far above the entry, a late entry means a wider stop; waiting for the next signal is also valid.";}},
"HOLD-IN TREND":{means:"In a position for more than 5 bars. The Donchian rule is still long and has not hit its trailing stop.",todo:function(a,c){return "If you already hold it under this rule: keep holding and let the trailing stop ("+fp(c.stop)+") decide the exit. If you do not hold it: this is not a fresh entry, so the rule says wait for a new breakout.";}},
"NEAR TRIGGER":{means:"Above the SMA200 and within 3% of the breakout trigger, but no close above it yet.",todo:function(a,c){return "Wait. The rule buys only after a daily close above "+fp(c.trigger)+" ("+pc(c.dist)+" above the current price), filled at the next open. A price alert at the trigger is the practical way to follow it.";}},
"WAIT":{means:"Above the SMA200 but more than 3% below the breakout trigger, and not in a position.",todo:function(a,c){return "Nothing to do now. Keep it on a watch list; it needs about "+pc(c.dist)+" more to reach the trigger at "+fp(c.trigger)+".";}},
"EXIT":{means:"The rule closed its position within the last 5 bars (trailing 3x ATR stop hit, or a close below the 20-day low).",todo:function(a,c){return "If you hold it, the rule says the position should be closed. If you do not hold it, do not buy it now.";}},
"AVOID":{means:"The price is below its SMA200, so the long-term trend filter is against it.",todo:function(a,c){return "Do not buy. The rules do not open positions below the SMA200, however cheap the price looks. The levels below only show what a breakout would look like.";}}
};
function Engine(AD){
 var assets=AD.assets||[],bySym={},desk=AD.desk||null,deskSyms=desk?Object.keys(desk.markets||{}):[],deskSet={};
 assets.forEach(function(a){bySym[a.sym.toUpperCase()]=a;});deskSyms.forEach(function(s){deskSet[s.toUpperCase()]=s;});
 function words(s){return (s.match(/[A-Za-z0-9][A-Za-z0-9\-\.]*/g)||[]);}
 function rx(k){return new RegExp("(^|[^a-z0-9])"+k.replace(/[.*+?^$|(){}\[\]\\]/g,"\\$&").replace(/\s+/g,"\\s+")+"(?=$|[^a-z0-9])","i");}
 function glossaryHits(q){
  var low=q.toLowerCase(),nw=words(q).length,hits=[],rest=low;
  var cand=[];(AD.glossary||[]).forEach(function(g){g.k.forEach(function(k){var bare=k.charAt(0)==="~";var kk=bare?k.slice(1):k;if(bare&&nw>3)return;cand.push({g:g,k:kk,len:kk.length});});});
  cand.sort(function(a,b){return b.len-a.len;});
  cand.forEach(function(c){var m=rx(c.k).exec(rest);if(!m)return;if(hits.some(function(h){return h.g===c.g;}))return;hits.push({g:c.g,k:c.k});var s=m.index+m[1].length;var e=m.index+m[0].length;rest=rest.slice(0,s)+new Array(e-s+1).join(" ")+rest.slice(e);});
  return {hits:hits,rest:rest};
 }
 function findAssets(orig,rest){
  var whole=words(orig).length===1,found=[],seen={};
  var toks=orig.match(/[A-Za-z0-9][A-Za-z0-9\-\.]*/g)||[];
  var idx=0,ol=orig.toLowerCase();
  toks.forEach(function(t){var p=ol.indexOf(t.toLowerCase(),idx);idx=p+t.length;if(!whole&&rest.substr(p,t.length).trim()==="")return;
   var up=t.toUpperCase().replace(/\.+$/,""),isUp=(t===t.toUpperCase());
   var ok=bySym[up]||deskSet[up];if(!ok)return;
   if(!whole){if(up.length<=2&&!isUp)return;if(ENGLISH[t.toLowerCase()]&&!isUp)return;}
   if(!seen[up]){seen[up]=1;found.push({sym:up,pos:p});}});
  var low=rest.toLowerCase(),names=[];
  assets.forEach(function(a){var n=a.name.toLowerCase().replace(/[^a-z0-9 ]/g," ").replace(/\s+/g," ").trim();if(n.length<3)return;
   var first=n.split(" ")[0],hit=null;
   if(rx(n).test(low))hit=n;else if(first.length>=4&&rx(first).test(low))hit=first;
   if(hit&&!seen[a.sym.toUpperCase()])names.push({sym:a.sym.toUpperCase(),hit:hit});});
  names=names.filter(function(x){return !names.some(function(y){return y!==x&&y.hit.length>x.hit.length&&y.hit.indexOf(x.hit)>=0;});});
  names.forEach(function(x){if(!seen[x.sym]){seen[x.sym]=1;found.push({sym:x.sym,pos:low.indexOf(x.hit)});}});
  found.sort(function(a,b){return a.pos-b.pos;});return found.map(function(x){return x.sym;});
 }
 function deskBlock(sym){
  if(!desk)return null;var s=deskSet[sym.toUpperCase()];var L=[];
  var m=s&&desk.markets[s];
  if(!m){return {h:"Paper desk",items:["The paper desk does not track "+sym+" (it only trades the coins in its Market Scout), so it holds no position in it."]};}
  L.push("Tracked by the paper desk on "+(m.bar||"1h")+" bars: price "+fp(m.price)+", daily trend "+m.trend+" (SMA50 "+fp(m.sma50_d)+" vs SMA200 "+fp(m.sma200_d)+"), volatility "+m.vol_regime+", RSI14 "+f2(m.rsi14)+" (daily RSI "+f2(m.rsi14_daily)+"). Overall BTC regime: "+desk.btc_regime+".");
  var op=(desk.open||[]).filter(function(p){return String(p.symbol).toUpperCase()===sym.toUpperCase();});
  if(op.length){op.forEach(function(p){L.push("The paper desk HOLDS "+sym+": qty "+p.qty+", entry "+fp(p.avg_entry)+", last "+fp(p.last_price)+", stop "+fp(p.stop)+", strategy "+p.strategy+".");});}
  else L.push("The paper desk does not hold "+sym+" right now (simulated money only).");
  var ap=(desk.approved||[]).filter(function(id){return id.split(":").pop().toUpperCase()===sym.toUpperCase();});
  var vs=desk.verdicts&&desk.verdicts[s]||[];
  if(ap.length){ap.forEach(function(id){var v=vs.filter(function(x){return x.id===id;})[0];L.push("Approved strategy: "+id+(v?" (Validator ACCEPT, out-of-sample "+v.trades+" trades, Sharpe "+f2(v.sharpe)+", return "+sp(v.ret)+", max drawdown "+pc(v.maxdd)+")":"")+".");});
   var t=desk.targets&&desk.targets[s];if(t)L.push("Target weight now "+pc(t.weight)+(t.weight_if_in!=null?"; it would be "+pc(t.weight_if_in)+" of equity if the strategy signals an entry":"")+".");
   if(!op.length)L.push("The desk is waiting for that strategy to signal an entry.");}
  else if(vs.length){vs.forEach(function(v){L.push("No approved strategy. "+v.id+" was "+v.verdict+" by the Validator"+((v.reasons||[]).length?" (failed: "+v.reasons.join(", ")+")":"")+".");});}
  else L.push("No approved strategy covers "+sym+": none was approved or tested for it in the latest Validator run, so the desk cannot open a position in it.");
  if(desk.kill)L.push("Kill switch is ON: the desk is flat and not trading.");
  L.push("Paper desk data as of "+desk.generated+" UTC.");
  return {h:"Paper desk",items:L};
 }
 function pfBlock(a){
  var I=a.ind,P=a.pf||{},L=[],S=AD.strat||{};
  if(!a.inbt)return {h:"Portfolio strategy",items:["Less than 3 years of history: scanner only, not part of the portfolio backtest, so no portfolio position size applies."]};
  if(!I||I.sma200==null)return {h:"Portfolio strategy",items:["Not enough price history in the page data to compute the portfolio rule."]};
  if(a.cls==="stocks"){
   var above=I.price>I.sma200,pos=I.roc6!=null&&I.roc6>0;
   L.push("Stock strategy: "+(S.stocks?S.stocks.name:"SMA200 + 6m ROC, top 5")+" (20% each for the 5 best).");
   L.push((above?"MET":"NOT MET")+": price "+fp(I.price)+" is "+(above?"above":"below")+" its SMA200 "+fp(I.sma200)+".");
   L.push((pos?"MET":"NOT MET")+": 6-month return is "+sp(I.roc6)+" (needs to be above 0%).");
   if(above&&pos){var top=P.rank<=5;L.push("Ranked #"+P.rank+" of "+P.n+" qualifying stocks by 6-month return"+(top?" -> in the top 5, so the rule would hold it at 20% of the portfolio.":" -> outside the top 5, so the rule holds none of it (0%)."));}
   else L.push("-> fails the filter, so the position size is 0%.");
  }else{
   var on=I.macd>I.macds&&I.macd>0;
   L.push("Crypto strategy: "+(S.crypto?S.crypto.name:"MACD 19/39/9")+" (10% each, at most 10 positions).");
   L.push((I.macd>I.macds?"MET":"NOT MET")+": MACD "+I.macd.toPrecision(4)+" is "+(I.macd>I.macds?"above":"below")+" its signal line "+I.macds.toPrecision(4)+".");
   L.push((I.macd>0?"MET":"NOT MET")+": MACD is "+(I.macd>0?"above":"below")+" zero.");
   if(on){var kept=P.rank<=10;L.push("Rule is ON. "+P.n+" crypto assets are on; this one ranks #"+P.rank+" by 6-month momentum"+(kept?" -> within the 10-position cap, so 10% of the portfolio.":" -> outside the cap of 10, so it would not be held."));}
   else L.push("Rule is OFF -> position size 0%.");
  }
  if(P.held_since)L.push("The backtest portfolio currently holds it (open since "+P.held_since+"). The backtest rebalances monthly, so today's ranking can differ from its holdings.");
  else L.push("The backtest portfolio does not currently hold it."+(P.last?" Last closed trade: in "+P.last.entry+", out "+P.last.exit+" ("+sp(P.last.ret)+").":""));
  return {h:"Portfolio strategy check",items:L};
 }
 function pfSummary(a){
  var I=a.ind,P=a.pf||{},S=AD.strat||{};if(!a.inbt||!I||I.sma200==null)return [];
  if(a.cls==="stocks"){var ok=I.price>I.sma200&&I.roc6!=null&&I.roc6>0;
   if(ok&&P.rank<=5)return ["Portfolio rule (SMA200 + 6m ROC, top 5): qualifies today, ranked #"+P.rank+", so it would be held at 20%."];
   if(ok)return ["Portfolio rule (SMA200 + 6m ROC, top 5): qualifies but ranks #"+P.rank+", outside the top 5, so it would not be held (0%)."];
   return ["Portfolio rule (SMA200 + 6m ROC, top 5): not held today (0%) because "+(I.price<=I.sma200?"price is below SMA200":"its 6-month return is "+sp(I.roc6)+", not above 0%")+(a.cur.signal==="BUY"||a.cur.signal==="HOLD-IN TREND"?". The two rules disagree here: the per-asset breakout signal is long, the portfolio rule is not.":".")];}
  var on=I.macd>I.macds&&I.macd>0;
  if(on&&P.rank<=10)return ["Portfolio rule (MACD 19/39/9, max 10 x 10%): ON today, so it would be held at 10%."];
  if(on)return ["Portfolio rule (MACD 19/39/9, max 10 x 10%): ON but outside the 10-position cap, so not held."];
  return ["Portfolio rule (MACD 19/39/9, max 10 x 10%): OFF today (0%)"+(a.cur.signal==="BUY"||a.cur.signal==="HOLD-IN TREND"?". The two rules disagree here: the per-asset breakout signal is long, the MACD rule is not.":".")];
 }
 function assetAnswer(a){
  var c=a.cur,I=a.ind,B=[],st=STATE[c.signal]||{means:"",todo:function(){return "";}};
  var kind=a.cls==="stocks"?"stock":"crypto";
  B.push({t:a.sym+" - "+a.name+" ("+kind+"): "+c.signal+", score "+c.score+"/100. Data as of "+c.date+"."});
  B.push({h:"What the state means",items:[st.means]});
  B.push({h:"What to do now",items:[st.todo(a,c)].concat(pfSummary(a))});
  var lv=[];
  lv.push("Price: "+fp(c.price)+" ("+sp(c.chg1,2)+" 1d, "+sp(c.chg30)+" 30d).");
  lv.push((c.inpos?"Entry (signal close): ":"Trigger (buy on a close above): ")+fp(c.trigger)+(c.inpos?"":" ("+pc(c.dist)+" above price)")+".");
  if(c.inpos){lv.push("Stop (trailing): "+fp(c.stop)+" ("+pc(1-c.stop/c.price)+" below price). Risk from entry to stop: "+pc(c.risk)+".");
  lv.push("Target (2R reference, the rule has no fixed target): "+fp(c.target)+" ("+sp(c.target/c.price-1)+" from price).");}
  else{lv.push("Stop if it breaks out: "+fp(c.stop)+" (3x ATR below the trigger; hypothetical, no position yet). Risk from entry to stop: "+pc(c.risk)+".");
  lv.push("Target if it breaks out (2R reference): "+fp(c.target)+" (hypothetical).");}
  lv.push("Position size: under the "+kind+" strategy it is "+(a.cls==="stocks"?"20% of the portfolio if the stock is in the top 5 (see the check below)":"10% of the portfolio if the MACD rule is on and it is within the 10-position cap (see the check below)")+". The per-asset Donchian signal itself does not set a size.");
  B.push({h:"Levels",items:lv});
  var ev=a.events||[],lastEv=ev.filter(function(e){return e[1]==="LONG"||e[1]==="STOP"||e[1]==="EXIT";})[0];
  var ls=[];
  if(lastEv)ls.push("Last Donchian signal in the page's 30-day log: "+lastEv[1]+" on "+lastEv[0]+" - "+lastEv[2]+".");
  else ls.push("No breakout, stop or exit event for "+a.sym+" in the page's last ~30 days of logs.");
  if(a.pf&&a.pf.last&&!a.pf.held_since)ls.push("Last trade of the winning portfolio strategy: in "+a.pf.last.entry+", out "+a.pf.last.exit+" ("+sp(a.pf.last.ret)+").");
  ev.filter(function(e){return e!==lastEv;}).slice(0,2).forEach(function(e){ls.push("Other recent event: "+e[0]+" "+e[1]+" - "+e[2]+".");});
  B.push({h:"Last signal date",items:ls});
  var w=[];
  w.push("Rule: Donchian 55/20/3x ATR. Price "+fp(c.price)+" vs trigger (55-day high) "+fp(c.trigger)+": "+(c.inpos?"in position since the breakout.":(c.price>c.trigger?"above it.":"below it, "+pc(c.dist)+" to go."))+(c.inpos?"":" Needs a daily close above the trigger."));
  if(I&&I.sma200!=null)w.push("Trend filter: price "+fp(c.price)+" is "+(c.price>I.sma200?"above":"below")+" SMA200 "+fp(I.sma200)+(I.sma50!=null?"; SMA50 is "+fp(I.sma50)+" ("+(I.sma50>I.sma200?"above":"below")+" SMA200)":"")+". Regime: "+c.regime+".");
  else w.push("Regime: "+c.regime+".");
  w.push("ATR(20) "+fp(c.atr)+"; RSI(14) "+(c.rsi==null?"-":c.rsi)+"; volume "+(c.vol==null?"-":c.vol+"x its 20-day average")+(I&&I.roc6!=null?"; 6-month return "+sp(I.roc6):"")+".");
  B.push({h:"Why this state",items:w});
  B.push(pfBlock(a));
  if(a.best_m&&a.bh)B.push({h:"History of this asset alone",items:["Best single-asset rule in the backtest ("+String(a.best||"").split("|").pop()+"): CAGR "+pc(a.best_m.cagr)+", Sharpe "+f2(a.best_m.sharpe)+", max drawdown "+pc(a.best_m.maxdd)+"; out-of-sample CAGR "+pc(a.best_oos&&a.best_oos.cagr)+". Buy and hold: CAGR "+pc(a.bh.cagr)+", max drawdown "+pc(a.bh.maxdd)+". Backtests are not forecasts."]});
  if(a.cls==="crypto"){var d=deskBlock(a.sym);if(d)B.push(d);}
  return B;
 }
 function answer(q){
  q=String(q||"").trim();
  var out={q:q,blocks:[],syms:[],kind:"none"};
  if(!q){out.blocks.push({t:"Type a ticker or a name (for example CSCO, cisco, LEO, BTC) or a question like \"what does near trigger mean\"."});return out;}
  var g=glossaryHits(q),syms=findAssets(q,g.rest);
  if(syms.length){
   out.kind="asset";syms.slice(0,3).forEach(function(s){
    out.syms.push(s);var a=bySym[s];
    if(a){out.blocks=out.blocks.concat(assetAnswer(a));}
    else{out.blocks.push({t:s+" (paper desk coin, not in the Signal Desk top 50)"});var d=deskBlock(s);if(d)out.blocks.push(d);}
   });
   if(syms.length>3)out.blocks.push({t:"Showing the first 3 of "+syms.length+" matches. Ask about the others one at a time."});
   g.hits.slice(0,2).forEach(function(h){out.blocks.push({h:"About: "+h.g.t,items:[h.g.a]});});
  }else if(g.hits.length){
   out.kind="glossary";g.hits.slice(0,2).forEach(function(h){out.blocks.push({t:h.g.t});out.blocks.push({items:[h.g.a]});});
  }else{
   out.kind="unknown";
   out.blocks.push({t:"I could not match \""+q.slice(0,60)+"\" to anything I cover."});
   out.blocks.push({items:["Coverage: the 50 stocks and 50 crypto assets of the Signal Desk"+(deskSyms.length?" plus the paper desk coins ("+deskSyms.join(", ")+")":"")+". If your asset is not in that list, there is no data here and I will not guess.","Try a ticker such as CSCO or LEO, a name such as cisco or bitcoin, or a question such as \"what is a stop\", \"what does near trigger mean\" or \"how much do I put in each position\". For anything else use the Ask Crypto form."]});
  }
  out.blocks.push({na:"Not financial advice."});
  return out;
 }
 function context(sym){
  var s=(sym||"").toUpperCase(),a=bySym[s];if(!s)return "";
  if(!a){return deskSet[s]?"Ticker: "+s+" (paper desk coin)\nPaper desk data: "+(desk&&desk.generated):"Ticker: "+s+" (not in the page data)";}
  var c=a.cur;
  return "Ticker: "+a.sym+" ("+a.name+", "+(a.cls==="stocks"?"stock":"crypto")+")\nSignal: "+c.signal+" (score "+c.score+"/100)\nPrice: "+fp(c.price)+" | "+(c.inpos?"Entry ":"Trigger ")+fp(c.trigger)+" | Stop "+fp(c.stop)+" | Target "+fp(c.target)+"\nData date: "+c.date;
 }
 function options(){var o=assets.map(function(a){return {v:a.sym,l:a.name+" ("+(a.cls==="stocks"?"stock":"crypto")+")"};});deskSyms.forEach(function(s){if(!bySym[s.toUpperCase()])o.push({v:s,l:"paper desk coin"});});return o;}
 return {answer:answer,context:context,options:options,bySym:bySym};
}
function flat(r){var o=[];r.blocks.forEach(function(b){if(b.t)o.push(b.t);if(b.na)o.push(b.na);if(b.h)o.push("["+b.h+"]");(b.items||[]).forEach(function(i){o.push("- "+i);});});return o.join("\n");}
function issueUrl(question,ctx,page){
 var q=String(question||"").replace(/\s+/g," ").trim(),title="[Ask Crypto] "+q.slice(0,60);
 var body=String(question||"").trim().slice(0,2500)+"\n\n---\nContext (auto-filled from the page, data may be up to a day old)\n"+(ctx?ctx+"\n":"")+(page?"Page: "+page+"\n":"");
 return "https://github.com/"+REPO+"/issues/new?title="+encodeURIComponent(title)+"&body="+encodeURIComponent(body)+"&labels=question&assignees=cryptozbojtles";
}
if(typeof module!=="undefined"&&module.exports){module.exports={Engine:Engine,flat:flat,issueUrl:issueUrl};}
if(typeof document==="undefined"||!document.getElementById("ask-data"))return;

/* ---------- UI ---------- */
var AD;try{AD=JSON.parse(document.getElementById("ask-data").textContent);}catch(e){return;}
var E=Engine(AD),MODE=window.ASK_MODE||"main",UID=0,LAST_SYM="";
function h(tag,attrs,kids){var el=document.createElement(tag);if(attrs)for(var k in attrs){if(k==="class")el.className=attrs[k];else if(k==="text")el.textContent=attrs[k];else el.setAttribute(k,attrs[k]);}(kids||[]).forEach(function(c){if(c)el.appendChild(c);});return el;}
function renderAnswer(box,r){
 box.textContent="";
 r.blocks.forEach(function(b){
  if(b.t)box.appendChild(h("div",{class:"ask-t",text:b.t}));
  if(b.na)box.appendChild(h("div",{class:"ask-na",text:b.na}));
  if(b.h)box.appendChild(h("div",{class:"ask-h",text:b.h}));
  if(b.items){var ul=h("ul");b.items.forEach(function(i){ul.appendChild(h("li",{text:i}));});box.appendChild(ul);}
 });
}
function loadRecent(listEl,force){
 function draw(items){listEl.textContent="";if(!items.length){listEl.appendChild(h("div",{class:"ask-small",text:"No questions yet."}));return;}
  items.forEach(function(i){var done=i.state==="closed"||i.comments>0||(i.labels||[]).some(function(l){return l.name==="answered";});
   var row=h("div",{class:"ask-q"});var a=h("a",{href:i.html_url,target:"_blank",rel:"noopener",text:"#"+i.number+" "+String(i.title||"").replace(/^\[Ask Crypto\]\s*/,"")});
   row.appendChild(a);row.appendChild(h("span",{class:"s "+(done?"a":"w"),text:done?"answered":"waiting"}));listEl.appendChild(row);});}
 function fail(){listEl.textContent="";var d=h("div",{class:"ask-small"});d.appendChild(document.createTextNode("Could not load the latest questions (GitHub may be rate-limiting or offline). "));d.appendChild(h("a",{href:"https://github.com/"+REPO+"/issues?q=label%3Aquestion",target:"_blank",rel:"noopener",text:"See them on GitHub"}));listEl.appendChild(d);}
 try{var c=sessionStorage.getItem("ask_recent");if(c&&!force){var o=JSON.parse(c);if(Date.now()-o.t<300000){draw(o.items);return;}}}catch(e){}
 listEl.textContent="Loading...";
 var ctl=typeof AbortController!=="undefined"?new AbortController():null,to=setTimeout(function(){if(ctl)ctl.abort();},8000);
 fetch("https://api.github.com/repos/"+REPO+"/issues?labels=question&state=all&per_page=15&sort=created&direction=desc",{headers:{Accept:"application/vnd.github+json"},signal:ctl?ctl.signal:undefined})
 .then(function(r){clearTimeout(to);if(!r.ok)throw new Error("HTTP "+r.status);return r.json();})
 .then(function(j){var items=(j||[]).filter(function(i){return !i.pull_request;}).slice(0,5).map(function(i){return {number:i.number,title:i.title,html_url:i.html_url,state:i.state,comments:i.comments,labels:i.labels};});try{sessionStorage.setItem("ask_recent",JSON.stringify({t:Date.now(),items:items}));}catch(e){}draw(items);})
 .catch(function(){clearTimeout(to);fail();});
}
function build(host,opts){
 var id=++UID,dl="ask-dl-"+id;
 var wrap=h("div",{class:"ask"});
 if(opts.title)wrap.appendChild(h("h3",{text:opts.title}));
 var t1=h("button",{class:"on",type:"button",text:"Explain a signal"}),t2=h("button",{type:"button",text:"Ask Crypto (answered within ~1 hour)"});
 wrap.appendChild(h("div",{class:"ask-tabs"},[t1,t2]));
 var datalist=h("datalist",{id:dl});E.options().forEach(function(o){var op=h("option",{value:o.v});op.label=o.l;op.textContent=o.l;datalist.appendChild(op);});wrap.appendChild(datalist);
 var p1=h("div");var inp=h("input",{type:"text",list:dl,placeholder:"Ticker, name or question: CSCO, cisco, LEO, BTC, what is a stop",autocomplete:"off","aria-label":"Ticker, name or question"});
 var go=h("button",{class:"ask-btn",type:"button",text:"Explain"});p1.appendChild(h("div",{class:"ask-row"},[inp,go]));
 var chips=h("div",{class:"ask-chips"});["CSCO","LEO","BTC","what does near trigger mean","what is a stop"].forEach(function(c){var b=h("button",{class:"ask-chip",type:"button",text:c});b.onclick=function(){inp.value=c;run();};chips.appendChild(b);});p1.appendChild(chips);
 var out=h("div",{class:"ask-out","aria-live":"polite"});p1.appendChild(out);var more=h("div",{style:"display:none;margin-top:8px"});var mb=h("button",{class:"ask-btn g",type:"button",text:"Still unsure? Ask Crypto about this"});more.appendChild(mb);p1.appendChild(more);
 var p2=h("div",{style:"display:none"});
 var tk=h("input",{type:"text",list:dl,placeholder:"optional, e.g. CSCO",autocomplete:"off","aria-label":"Ticker"});
 var ta=h("textarea",{placeholder:"Your question, e.g. I hold CSCO. Do I keep it, or does the stop mean I should sell?","aria-label":"Your question"});
 var ctx=h("div",{class:"ask-ctx"});var send=h("button",{class:"ask-btn g",type:"button",text:"Open on GitHub to send"});
 p2.appendChild(h("label",{text:"Ticker (adds its signal context)"}));p2.appendChild(tk);p2.appendChild(h("label",{text:"Question"}));p2.appendChild(ta);p2.appendChild(ctx);
 p2.appendChild(h("div",{class:"ask-note",text:"Opens GitHub (you need to be signed in as cryptozbojtles). The repo is public, so questions and answers are public. Don't include personal or account details."}));
 p2.appendChild(h("div",{class:"ask-row"},[send]));var sentMsg=h("div",{class:"ask-small",style:"margin-top:6px"});p2.appendChild(sentMsg);
 var rh=h("div",{class:"ask-row",style:"margin-top:12px"});rh.appendChild(h("b",{text:"Latest 5 questions",style:"font-size:13px"}));var rf=h("button",{class:"ask-chip",type:"button",text:"refresh"});rh.appendChild(rf);p2.appendChild(rh);
 var list=h("div");p2.appendChild(list);p2.appendChild(h("div",{class:"ask-small",style:"margin-top:6px",text:"Answered = closed or has a reply. Answers are posted on GitHub about once an hour."}));
 var disc=h("div",{class:"ask-small",style:"margin-top:10px",text:"Signals only. Not financial advice."});
 wrap.appendChild(p1);wrap.appendChild(p2);wrap.appendChild(disc);host.appendChild(wrap);
 var loaded=false;
 function tab(n){t1.className=n===1?"on":"";t2.className=n===2?"on":"";p1.style.display=n===1?"":"none";p2.style.display=n===2?"":"none";if(n===2){if(!loaded){loaded=true;loadRecent(list);}updCtx();}}
 function updCtx(){var s=tk.value.trim();ctx.textContent=s?"Context that will be added:\n"+E.context(s):"";}
 function run(){var r=E.answer(inp.value);renderAnswer(out,r);LAST_SYM=r.syms[0]||"";more.style.display=r.kind==="none"?"none":"";}
 go.onclick=run;inp.onkeydown=function(e){if(e.key==="Enter"){e.preventDefault();run();}};
 inp.addEventListener("change",function(){if(E.bySym[inp.value.trim().toUpperCase()])run();});
 t1.onclick=function(){tab(1);};t2.onclick=function(){tab(2);};
 mb.onclick=function(){tk.value=LAST_SYM||"";tab(2);ta.focus();};tk.oninput=updCtx;tk.onchange=updCtx;rf.onclick=function(){loadRecent(list,true);};
 send.onclick=function(){var q=ta.value.trim();if(!q){sentMsg.textContent="Please type your question first.";ta.focus();return;}
  var url=issueUrl(q,E.context(tk.value.trim()),location.href.split("#")[0]);var a=h("a",{href:url,target:"_blank",rel:"noopener"});a.style.display="none";document.body.appendChild(a);a.click();document.body.removeChild(a);
  sentMsg.textContent="GitHub opened in a new tab. Press 'Submit new issue' there to send it.";};
 return {focus:function(){inp.focus();},setQuery:function(q){inp.value=q;run();},tab:tab};
}
function init(){
 var fab=h("button",{class:"ask-fab",type:"button",text:"Ask",title:"Ask about a signal","aria-label":"Ask about a signal"});
 if(MODE==="desk"){
  var sec=h("div",{class:"pan ask-inline",id:"ask-section"});var ui=build(sec,{title:"Ask about a coin or signal"});
  var anchor=document.getElementById("runpanel");if(anchor&&anchor.parentNode)anchor.parentNode.insertBefore(sec,anchor.nextSibling);else document.body.appendChild(sec);
  fab.onclick=function(){sec.scrollIntoView({behavior:"smooth",block:"start"});ui.focus();};
 }else{
  var dr=h("div",{class:"ask-drawer",id:"ask-drawer",role:"dialog","aria-label":"Ask"});var x=h("button",{class:"ask-close",type:"button",text:"\u00d7","aria-label":"Close"});dr.appendChild(x);var ui2=build(dr,{title:"Ask about a stock or coin"});
  document.body.appendChild(dr);
  fab.onclick=function(){dr.classList.toggle("open");if(dr.classList.contains("open"))ui2.focus();};x.onclick=function(){dr.classList.remove("open");};
 }
 document.body.appendChild(fab);
}
init();
})();
