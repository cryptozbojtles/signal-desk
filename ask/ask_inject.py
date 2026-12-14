#!/usr/bin/env python3
"""Ask widget (instant explainer + "Ask Crypto" GitHub-issue form) for Signal Desk and Paper Desk pages.

Used by build_html.py (daily build), paper-desk/assemble_site.py (hourly re-assembly, idempotent) and
paper-desk/build_page.py (desk.html). Everything is injected between <!--ASK-START--> and <!--ASK-END--> markers,
so running it again on an already-injected page replaces the block with fresh data. Stdlib only.
"""
import json, math, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
START, END = "<!--ASK-START-->", "<!--ASK-END-->"
REPO = "cryptozbojtles/signal-desk"

GLOSSARY = [
 {"k": ["near trigger", "near-trigger"], "t": "NEAR TRIGGER",
  "a": "NEAR TRIGGER means the asset is above its SMA200 (uptrend filter) and its price is within 3% of the breakout trigger (the 55-day high), but it has not closed above it yet. In practice: nothing to do yet. The rule only buys after a daily close above the trigger, with the fill at the next open. Many people set a price alert at the trigger and wait."},
 {"k": ["~hold", "hold-in trend", "hold in trend", "hold-in-trend"], "t": "HOLD-IN TREND",
  "a": "HOLD-IN TREND means the Donchian rule is in a position and the entry was more than 5 bars ago. In practice: if you already follow the rule and hold it, keep holding and let the trailing stop do the exit. If you are not in, this is not a fresh entry: the rule would wait for a new breakout."},
 {"k": ["~buy", "buy signal", "what does buy mean", "means buy", "buy mean", "state buy"], "t": "BUY",
  "a": "BUY means the Donchian rule broke out within the last 5 bars (a daily close above the 55-day high) and is still in its position. In practice: this is the fresh-entry state. The rule buys at the next open after the signal close, with the stop 3×ATR(20) below the entry. Check how far the price has already moved from the entry before chasing it."},
 {"k": ["~exit", "exit signal", "what does exit mean", "means exit", "state exit"], "t": "EXIT",
  "a": "EXIT means the rule closed its position within the last 5 bars, either because the trailing 3×ATR stop was hit or because the close fell below the 20-day low. In practice: if you hold it, the rule says it is time to sell; if not, do not buy it now."},
 {"k": ["~wait", "wait signal", "what does wait mean", "means wait", "state wait"], "t": "WAIT",
  "a": "WAIT means the asset is above its SMA200 but still more than 3% below the breakout trigger and not in a position. In practice: do nothing, keep it on a watch list."},
 {"k": ["~avoid", "avoid signal", "what does avoid mean", "means avoid", "state avoid"], "t": "AVOID",
  "a": "AVOID means the price is below its SMA200, so the long-term trend filter is against it. In practice: the rules do not buy it, however cheap it looks."},
 {"k": ["signal states", "what do the signals mean", "signals mean", "signal mean", "what does signal", "states", "buy wait hold"], "t": "The six signal states",
  "a": "BUY = fresh Donchian breakout (within 5 bars) and in position. HOLD-IN TREND = in position, older entry. NEAR TRIGGER = above SMA200 and within 3% of the breakout level. WAIT = above SMA200 but further away. EXIT = the rule exited within the last 5 bars. AVOID = below SMA200. Signals only: nothing here places orders."},
 {"k": ["stop", "stop loss", "stop-loss", "trailing stop"], "t": "Stop",
  "a": "The STOP is the price where the rule says the trade is wrong. It is 3×ATR(20) below the entry at first, then it trails: it rises with the highest close since entry and never goes down. A daily close below it (or below the 20-day low) exits the position."},
 {"k": ["target", "2r", "take profit"], "t": "Target (2R)",
  "a": "TARGET 2R is only a reference: entry plus 2× the initial risk (the distance from entry to the initial stop). The rule itself has no fixed target. It keeps trailing the stop and exits only on a stop or channel exit."},
 {"k": ["entry", "trigger", "breakout", "donchian"], "t": "Entry / trigger",
  "a": "The trigger is the highest high of the previous 55 days (Donchian channel). A daily close above it is the breakout signal, and the rule buys at the next open. Once in a position, ENTRY shows the actual signal close."},
 {"k": ["atr"], "t": "ATR",
  "a": "ATR(20) is the average true range over 20 days, a measure of how much the price typically moves in a day. The stop is placed 3×ATR below the entry, so volatile assets get a wider stop."},
 {"k": ["sma200", "sma 200", "200 day", "200-day", "trend filter"], "t": "SMA200 trend filter",
  "a": "SMA200 is the average close over the last 200 days. Price above it counts as an uptrend. The stock strategy only holds stocks above it, and the signal board shows AVOID when the price is below it."},
 {"k": ["roc", "momentum", "6m", "6 month", "six month"], "t": "6-month momentum (ROC)",
  "a": "6-month ROC is the price change over the last 126 trading days. The stock strategy ranks stocks that are above their SMA200 by this number and keeps the best 5."},
 {"k": ["macd"], "t": "MACD 19/39/9",
  "a": "MACD here is EMA19 minus EMA39 of the close, with a 9-day signal line. The crypto strategy is in the market while MACD is above its signal line and above zero."},
 {"k": ["score"], "t": "Score",
  "a": "Score 0-100 adds points for trend (price above SMA200: 20; SMA50 above SMA200: 15), 6-month momentum (15), MACD above signal (10), Supertrend up (10), breakout proximity (fresh breakout 20, within 3%: 15, within 8%: 8) and volume at least 1.5× average (10). Above 70 is strong alignment, below 35 is weak. It is a ranking aid, not a prediction."},
 {"k": ["position size", "how much", "size", "allocation", "top 5", "top5", "rebalance", "20%", "10%"], "t": "Position size",
  "a": "Stocks: SMA200 + 6-month ROC, top 5. Each of the 5 selected stocks gets 1/5 = 20% of the portfolio; the rest is cash. Crypto: MACD 19/39/9 with at most 10 positions of 10% each (if more than 10 signals are on, the 10 with the strongest 6-month momentum are kept). The backtest rebalances once a month. Never put in more than you can afford to see fall 40-50%."},
 {"k": ["paper", "paper desk", "paper trading", "simulated"], "t": "Paper desk",
  "a": "The Paper Desk is a simulated 10,000 USD account run by 7 agents on crypto. No real orders, no exchange keys. Leverage is capped at 3x, size halves after a -10% drawdown, goes flat at -20%, daily loss halt at -2%, long or flat only. A Validator must approve a strategy before the desk can trade it."},
 {"k": ["kill", "kill switch"], "t": "Kill switch",
  "a": "The kill switch makes the paper desk go flat and stop trading. It is controlled by paper-desk/state/kill.json in the repo."},
 {"k": ["validator", "validated", "accept", "reject"], "t": "Validator",
  "a": "The Validator re-tests each candidate strategy on the most recent 30% of the data (out-of-sample) with costs multiplied by 1.5. ACCEPT needs at least 8 trades, Sharpe above 0.5, max drawdown no worse than -30% and profit factor above 1.05. Only accepted strategies can open paper positions."},
 {"k": ["backtest", "in-sample", "out-of-sample", "oos", "survivorship"], "t": "Backtests",
  "a": "In-sample (IS) is the period used to pick the winning rule; out-of-sample (OOS) is later data never used for the choice. Backtests include survivorship bias (today's top 50 are past winners) and are not forecasts."},
 {"k": ["drawdown", "max dd", "maxdd"], "t": "Drawdown",
  "a": "Max drawdown is the biggest fall from a peak to a later low. A -40% drawdown means a 10,000 account fell to 6,000 at some point."},
 {"k": ["belka", "tax", "xtb", "fx fee", "ike", "ikze", "fees", "costs"], "t": "Costs and tax (Poland)",
  "a": "XTB: 0% commission on real shares up to EUR 100k monthly turnover (check current terms), but a PLN account pays 0.5% currency conversion on each USD-stock trade; check with XTB whether a USD balance is available. Belka tax is 19% on realised gains outside IKE/IKZE; active rules realise gains every year. IKE/IKZE trading is not taxed each year. Crypto cannot be held in IKE/IKZE and is taxed separately at 19%."},
 {"k": ["how to use", "how do i use", "what should i do", "what do i do"], "t": "How to use this",
  "a": "Type a ticker or name above to see its state, levels and what to do. Follow the stock winner (SMA200 + 6-month ROC, top 5) and the crypto MACD rule; start small, paper first, and consider IKE/IKZE. The Signals tab shows charts with ENTRY, STOP and TARGET lines."},
]

def clean(x):
    if isinstance(x, float):
        return None if (math.isnan(x) or math.isinf(x)) else x
    if isinstance(x, dict): return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list): return [clean(v) for v in x]
    return x

def extract_data(html):
    """Return the Signal Desk DATA payload from a built index.html, or None."""
    i = html.find("const DATA=")
    if i < 0: return None
    i += len("const DATA="); j = html.find(";<"+"/script>", i)
    if j < 0: return None
    try: return json.loads(html[i:j])
    except Exception: return None

def ema(vals, span):
    a = 2.0 / (span + 1); out = []; e = None
    for v in vals:
        e = v if e is None else a * v + (1 - a) * e
        out.append(e)
    return out

def indicators(asset):
    ch = asset.get("chart") or {}
    nw = ch.get("nw", 0); cs = [c for c in (ch.get("c") or [])[nw:] if c is not None]
    n = len(cs)
    if n < 60: return None
    def sma(k): return sum(cs[-k:]) / k if n >= k else None
    out = {"price": cs[-1], "sma50": sma(50), "sma200": sma(200), "roc6": (cs[-1] / cs[-127] - 1) if n > 126 else None}
    m = [a - b for a, b in zip(ema(cs, 19), ema(cs, 39))]; sg = ema(m, 9)
    out["macd"], out["macds"] = m[-1], sg[-1]
    return out

def jload(d, n):
    try:
        with open(os.path.join(d, n), encoding="utf-8") as f: return json.load(f)
    except Exception: return None

def desk_data(state_dir):
    if not state_dir: return None
    br, sc, va, po, rk = [jload(state_dir, n) for n in ("brief.json", "scout.json", "validated.json", "portfolio.json", "risk.json")]
    if not (br or sc): return None
    markets = {}
    for m in (sc or {}).get("markets", []):
        markets[m["symbol"]] = {k: m.get(k) for k in ("kind", "bar", "price", "last_bar_utc", "sma50_d", "sma200_d", "trend", "vol_regime", "rsi14", "rsi14_daily", "hurst_label")}
    verdicts = {}
    for v in (va or {}).get("verdicts", []):
        o = v.get("oos") or {}
        verdicts.setdefault(v.get("symbol"), []).append({"id": v.get("id"), "verdict": v.get("verdict"), "reasons": v.get("reasons") or [],
            "trades": o.get("trades"), "sharpe": o.get("sharpe"), "ret": o.get("total_return"), "maxdd": o.get("max_dd")})
    tg = {s: {"weight": t.get("weight"), "strategy": t.get("strategy"), "weight_if_in": t.get("weight_if_in")} for s, t in ((po or {}).get("targets") or {}).items()}
    pos = [{k: p.get(k) for k in ("symbol", "qty", "avg_entry", "last_price", "stop", "strategy", "unrealized_pnl_usd")} for p in ((br or {}).get("open_positions") or [])]
    return {"generated": (br or {}).get("generated_utc"), "btc_regime": (sc or {}).get("btc_regime"), "markets": markets, "verdicts": verdicts,
            "approved": (va or {}).get("approved") or [], "targets": tg, "open": pos, "equity": ((br or {}).get("account") or {}).get("equity_usd"),
            "kill": bool(((rk or {}).get("kill"))), "headline": (br or {}).get("headline")}

def build_ask_data(index_html, state_dir=None):
    D = extract_data(index_html) if index_html else None
    out = {"v": 1, "repo": REPO, "glossary": GLOSSARY, "assets": [], "desk": desk_data(state_dir)}
    if not D: return clean(out)
    bt = D["bt"]; out["asof"] = {"stocks": bt.get("asof_stocks"), "crypto": bt.get("asof_crypto")}
    C = bt["classes"]
    def wname(c):
        w = [s for s in C[c]["strategies"] if s["key"] == C[c]["winner"]]
        return (w[0]["label"] if w else C[c]["winner"])
    out["strat"] = {"stocks": {"name": wname("stocks"), "k": 5, "size": 0.2}, "crypto": {"name": wname("crypto"), "max": 10, "size": 0.1}}
    held = {}; last = {}
    for cls in ("stocks", "crypto"):
        for t in C[cls].get("trades", []):
            key = (cls, t[0])
            if t[3] is None: held[key] = t[1]
            else:
                if key not in last or t[3] >= last[key][1]: last[key] = (t[1], t[3], t[5])
    recs = []
    for a in D["assets"]:
        ind = indicators(a)
        recs.append({"sym": a["sym"], "name": a["name"], "cls": a["cls"], "rank": a["rank"], "years": a.get("years"), "inbt": a.get("inbt"), "cur": a["cur"], "ind": ind,
                     "best": a.get("best"), "best_m": a.get("best_m"), "best_oos": a.get("best_oos"), "bh": a.get("bh")})
    # portfolio-rule check
    st = [r for r in recs if r["cls"] == "stocks" and r["inbt"] and r["ind"] and r["ind"]["sma200"] and r["ind"]["roc6"] is not None]
    el = sorted([r for r in st if r["ind"]["price"] > r["ind"]["sma200"] and r["ind"]["roc6"] > 0], key=lambda r: -r["ind"]["roc6"])
    for i, r in enumerate(el): r["pf"] = {"ok": True, "rank": i + 1, "n": len(el)}
    cr = [r for r in recs if r["cls"] == "crypto" and r["inbt"] and r["ind"]]
    on = sorted([r for r in cr if r["ind"]["macd"] > r["ind"]["macds"] and r["ind"]["macd"] > 0], key=lambda r: -(r["ind"]["roc6"] if r["ind"]["roc6"] is not None else -9))
    for i, r in enumerate(on): r["pf"] = {"ok": True, "rank": i + 1, "n": len(on)}
    ev = {}
    for d0, kind, sym, msg in D.get("log", []):
        ev.setdefault(sym, []).append([d0, kind, msg])
    for r in recs:
        r.setdefault("pf", {"ok": False, "n": len(el) if r["cls"] == "stocks" else len(on)})
        k = (r["cls"], r["sym"]); r["pf"]["held_since"] = held.get(k); lt = last.get(k)
        r["pf"]["last"] = {"entry": lt[0], "exit": lt[1], "ret": lt[2]} if lt else None
        r["events"] = ev.get(r["sym"], [])[:4]
    out["assets"] = recs
    return clean(out)

def render(ask_data, mode):
    css = open(os.path.join(HERE, "ask.css"), encoding="utf-8").read()
    js = open(os.path.join(HERE, "ask.js"), encoding="utf-8").read()
    SE = "<" + "/script>"
    data = json.dumps(ask_data, separators=(",", ":"), allow_nan=False, ensure_ascii=True).replace("</", "<" + chr(92) + "/")
    return (START + "<style>" + css + "</style>" + '<script id="ask-data" type="application/json">' + data + SE
            + '<script>window.ASK_MODE="' + mode + '";' + SE + '<script id="ask-js">' + js.replace("<" + "/script", "<" + chr(92) + "/script") + SE + END)

def inject(html, ask_data, mode="main"):
    """Idempotent: replaces an existing ASK block, else inserts before </body>."""
    block = render(ask_data, mode)
    i = html.find(START)
    if i >= 0:
        j = html.find(END, i)
        if j >= 0: return html[:i] + block + html[j + len(END):]
    k = html.rfind("</body>")
    return (html[:k] + block + html[k:]) if k >= 0 else html + block
