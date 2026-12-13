
const {JSDOM,VirtualConsole}=require("/workspace/signal-desk/tools/node_modules/jsdom");const fs=require("fs");
const html=fs.readFileSync("/workspace/signal-desk/signal-desk.html","utf8");
const errs=[];const vc=new VirtualConsole();vc.on("error",e=>errs.push("console.error: "+e));vc.on("jsdomError",e=>errs.push("jsdomError: "+e.message));
const dom=new JSDOM(html,{runScripts:"dangerously",pretendToBeVisual:true,virtualConsole:vc,url:"file:///x/signal-desk.html",beforeParse(w){
  const ctx=new Proxy({}, {get:(t,k)=>k==="measureText"?(()=>({width:40})):k==="createLinearGradient"?(()=>({addColorStop(){}})):(()=>{}),set:()=>true});
  w.HTMLCanvasElement.prototype.getContext=()=>ctx;
  Object.defineProperty(w.HTMLElement.prototype,"clientWidth",{get(){return 800}});Object.defineProperty(w.HTMLElement.prototype,"clientHeight",{get(){return 300}});
  w.HTMLElement.prototype.getBoundingClientRect=()=>({left:0,top:0,width:800,height:300,right:800,bottom:300});
  w.addEventListener("error",e=>errs.push("window error: "+e.message));
}});
const w=dom.window,d=w.document;const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ev=(el,t)=>el.dispatchEvent(new w.Event(t,{bubbles:true}));
const n=s=>d.querySelectorAll(s).length;
(async()=>{
  await sleep(500);
  console.log("errors after load:",errs.length);
  console.log("board rows:",n("#board tbody tr"),"log items:",n("#log > *"),"cards:",n("#cards > *"),"nav tabs:",n("#tabs button, #tabs a, #tabs [data-v]"));
  console.log("quick text:",(d.getElementById("quick")||{}).textContent?.replace(/\s+/g," ").slice(0,200));
  console.log("pk text:",(d.getElementById("pk")||{}).textContent?.replace(/\s+/g," ").slice(0,300));
  let clicks=0;
  const groups=["#tabs","#pick","#rng","#pcls","#pper","#pstrat","#fcls","#fsig","#btabs","#lcls","#pera","#board thead"];
  for(const g of groups){const root=d.querySelector(g);if(!root){console.log("missing",g);continue;}
    for(const el of [...root.querySelectorAll("button,th,[data-v],[data-s],[data-c],[data-p],[data-r],[data-b],[data-k],[data-f]")].slice(0,60)){try{ev(el,"click");clicks++;}catch(e){errs.push(g+": "+e.message)} await sleep(5);} }
  for(const id of ["oSma","oDon","oVol","oTr"]){const e=d.getElementById(id);if(e){e.checked=!e.checked;ev(e,"change");ev(e,"click");}}
  for(const id of ["pstrat","fcls","fsig","pcls","pper","lcls"]){const e=d.getElementById(id);if(e&&e.tagName==="SELECT"){for(const o of e.options){e.value=o.value;ev(e,"change");await sleep(5);}}}
  const fq=d.getElementById("fq");if(fq){fq.value="nv";ev(fq,"input");await sleep(20);console.log("board rows after 'nv':",n("#board tbody tr"));fq.value="";ev(fq,"input");}
  const q=d.querySelector("#pick input, input#q, input[type=search]"); if(q){q.value="ETH";ev(q,"input");ev(q,"change");ev(q,"keydown");await sleep(20);}
  // click a few board rows (switch assets)
  for(const r of [...d.querySelectorAll("#board tbody tr")].slice(0,8)){ev(r,"click");await sleep(10);}
  // all tabs views
  for(const el of d.querySelectorAll("#tabs *")){ev(el,"click");await sleep(20);}
  // tooltips
  for(const el of [...d.querySelectorAll("[data-tip]")].slice(0,10)){ev(el,"mouseenter");ev(el,"mouseover");ev(el,"click");}
  const cv=d.getElementById("cv");if(cv){const m=new w.MouseEvent("mousemove",{clientX:400,clientY:100,bubbles:true});cv.dispatchEvent(m);}
  await sleep(300);
  console.log("clicks:",clicks,"guide len:",(d.getElementById("guide")||{}).textContent?.length,"lead rows:",n("#lead tbody tr"),"mk len:",(d.getElementById("mk")||{}).textContent?.length);
  console.log("JS errors:",errs.length?errs.slice(0,15):"none");
  // number check
  const DATA=w.eval("typeof D!=='undefined'?D:(typeof DATA!=='undefined'?DATA:null)");
  const bt=JSON.parse(fs.readFileSync("/workspace/signal-desk/data/backtest.json","utf8").replace(/\bNaN\b/g,"null"));
  if(!DATA){console.log("no global data var found");process.exit(0);}
  let mism=0,checked=0;
  for(const cls of ["stocks","crypto"]){const a=bt.classes[cls],b=DATA.bt.classes[cls];
    const pairs=[["winner",a.winner,b.winner]];for(const k of ["ensemble","ew","bm"])for(const p of ["cagr","sharpe","maxdd"])for(const per of [null,"is","oos"]){const x=per?a[k].m[per][p]:a[k].m[p],y=per?b[k].m[per][p]:b[k].m[p];pairs.push([k+"."+(per||"full")+"."+p,x,y]);}
    a.strategies.forEach((s,i)=>{for(const p of ["cagr","sharpe","maxdd"]){pairs.push([s.key+"."+p,s.m[p],b.strategies[i].m[p]]);pairs.push([s.key+".oos."+p,s.m.oos[p],b.strategies[i].m.oos[p]]);}});
    for(const [k,x,y] of pairs){checked++;if(!(x===y||(typeof x==="number"&&typeof y==="number"&&Math.abs(x-y)<1e-9))){mism++;if(mism<5)console.log("MISMATCH",cls,k,x,y);}}}
  console.log("numbers checked",checked,"mismatches",mism);
  process.exit(0);
})();
