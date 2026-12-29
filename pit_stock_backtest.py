#!/usr/bin/env python3
"""Point-in-time US top-50 stock backtest (anti-survivorship check for Signal Desk).
Uses historical S&P 500 constituents (fja05680/sp500 on GitHub) + Yahoo Finance daily OHLCV (User-Agent: Mozilla/5.0).
At each month-end, restricts the universe to that date's S&P 500 constituents with >=200 trading days of history,
picks the top 50 by trailing 60-day median dollar volume (close * volume, 100% point-in-time), and runs the exact
same trendmom top-K monthly-rebalanced backtest engine as backtest_sd.py (signals at close t, fills at open t+1, 10bp cost/side).
Saves results to data/pit_stocks_backtest.json."""
import csv, json, os, time, urllib.request, urllib.error, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
WORK_DIR = os.environ.get("PIT_WORK_DIR", "/workspace/pit-work")
PRICE_DIR = os.path.join(WORK_DIR, "prices")
SP500_CSV = os.path.join(WORK_DIR, "sp500_hist.csv")
SP500_URL = "https://raw.githubusercontent.com/fja05680/sp500/master/S%26P%20500%20Historical%20Components.csv"
UA = {"User-Agent": "Mozilla/5.0"}
COST = 0.0010
ANN = 252
START = "2010-01-04"
IS_END = "2021-12-31"
TOP_N = 50

os.makedirs(PRICE_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

def http_get(url, timeout=20, tries=4):
    err = None
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()
        except urllib.error.HTTPError as e:
            err = e
            if e.code in (400, 403, 404):
                break
            time.sleep(3 * (k + 1) if e.code != 429 else 8 * (k + 1))
        except Exception as e:
            err = e
            time.sleep(2 * (k + 1))
    raise err

def load_sp500_history():
    if not os.path.exists(SP500_CSV):
        raw = http_get(SP500_URL, timeout=30)
        open(SP500_CSV, "wb").write(raw)
    snaps = []
    with open(SP500_CSV, encoding="utf-8") as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            if len(row) >= 2 and row[0] >= "2008-01-01":
                tks = sorted({t.strip().replace(".", "-") for t in row[1].split(",") if t.strip()})
                snaps.append((pd.Timestamp(row[0]), tks))
    snaps.sort(key=lambda x: x[0])
    return snaps

def fetch_yahoo(sym, start="2009-01-01"):
    cache_p = os.path.join(PRICE_DIR, f"{sym}.csv")
    miss_p = os.path.join(PRICE_DIR, f"{sym}.miss")
    if os.path.exists(cache_p):
        df = pd.read_csv(cache_p, index_col=0, parse_dates=True)
        return df if len(df) >= 50 else None
    if os.path.exists(miss_p):
        return None
    p1 = int(pd.Timestamp(start).timestamp())
    p2 = int(time.time()) + 86400
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1={p1}&period2={p2}&interval=1d&events=div%2Csplit&includeAdjustedClose=true"
    try:
        j = json.loads(http_get(u))["chart"]["result"][0]
        if "timestamp" not in j:
            open(miss_p, "w").write("no_ts")
            return None
        q = j["indicators"]["quote"][0]
        adj = (j["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
        df = pd.DataFrame({
            "open": q["open"], "close_raw": q["close"], "adjclose": adj, "volume": q["volume"]
        }, index=pd.to_datetime(j["timestamp"], unit="s").normalize())
        df = df.dropna(subset=["close_raw", "open"])
        df = df[~df.index.duplicated(keep="last")]
        if len(df) < 50:
            open(miss_p, "w").write("short")
            return None
        f = (df["adjclose"] / df["close_raw"]).fillna(1.0)
        out = pd.DataFrame({
            "open": (df["open"] * f).astype(float),
            "close": df["adjclose"].fillna(df["close_raw"]).astype(float),
            "dvol": (df["close_raw"] * df["volume"].fillna(0)).astype(float),
        })
        out.index.name = "date"
        out.to_csv(cache_p)
        return out
    except Exception as e:
        if isinstance(e, urllib.error.HTTPError) and e.code in (400, 404):
            open(miss_p, "w").write(str(e.code))
        return None

def month_ends(idx):
    k = pd.Series(idx.to_period("M"), index=idx)
    return pd.Series((k != k.shift(-1)).values, index=idx)

def metrics(eq):
    eq = eq.dropna()
    if len(eq) < 20:
        return dict(cagr=None, total=None, vol=None, sharpe=0.0, maxdd=None)
    r = eq.pct_change().dropna()
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1 if yrs > 0 else np.nan
    sd = r.std()
    dd = (eq / eq.cummax() - 1).min()
    return dict(
        cagr=float(cagr),
        total=float(eq.iloc[-1] / eq.iloc[0] - 1),
        vol=float(sd * np.sqrt(ANN)),
        sharpe=float(r.mean() / sd * np.sqrt(ANN)) if sd > 0 else 0.0,
        maxdd=float(dd),
    )

def tstats(tr):
    if not tr:
        return dict(trades=0, win=None, pf=None)
    r = np.array([t[5] for t in tr])
    w = r[r > 0]; l = r[r <= 0]
    return dict(trades=int(len(r)), win=float(len(w) / len(r)), pf=float(w.sum() / abs(l.sum())) if len(l) and l.sum() != 0 else None)

def weekly(eq):
    w = eq.resample("W-FRI").last().dropna()
    ww = w.iloc[::2]
    if len(w) and ww.index[-1] != w.index[-1]:
        ww = pd.concat([ww, w.iloc[-1:]])
    return [[d.strftime("%Y-%m-%d"), float(f"{v:.4g}")] for d, v in ww.items()]

def run_engine(O_df, C_df, T_df, month_s, start, cost=COST):
    """Exact same execution loop as backtest_sd.py run()."""
    O = O_df.ffill().values
    C = C_df.ffill().values
    T = T_df.values
    idx = C_df.index
    N = O.shape[1]
    rb = month_s.values
    first = int(np.searchsorted(idx, pd.Timestamp(start)))
    h = np.zeros(N); cash = 1.0; prevT = np.zeros(N)
    eq = []; ex = []; turn = 0.0
    openp = {}; trades = []
    for i in range(first, len(idx)):
        if i > first:
            g = O[i] / C[i - 1]
            g[~np.isfinite(g)] = 1.0
            h *= g
            tg = T[i - 1]
            E = cash + h.sum()
            sel = np.ones(N, bool) if (rb[i - 1] or i == first + 1) else ((tg > 0) != (prevT > 0))
            prevT = np.where(sel, tg, prevT)
            okO = np.isfinite(O[i])
            sel &= okO
            want = tg * E
            tr = np.where(sel, want - h, 0.0)
            tr[np.abs(tr) < 1e-12] = 0.0
            cash -= tr.sum() + np.abs(tr).sum() * cost
            turn += np.abs(tr).sum() / E
            h = np.where(sel, want, h)
            for j in np.where(sel & (tr != 0))[0]:
                if want[j] > 0 and j not in openp:
                    openp[j] = (i, O[i, j])
                elif want[j] == 0 and j in openp:
                    ei, ep = openp.pop(j)
                    trades.append((j, ei, i, ep, O[i, j], (O[i, j] / ep) * (1 - cost) / (1 + cost) - 1))
            d = C[i] / O[i]
            d[~np.isfinite(d)] = 1.0
            h *= d
        E = cash + h.sum()
        eq.append(E)
        ex.append(h.sum() / E)
    last = len(idx) - 1
    for j, (ei, ep) in openp.items():
        trades.append((j, ei, -1, ep, C[last, j], (C[last, j] / ep) * (1 - cost) - 1))
    return pd.Series(eq, index=idx[first:]), trades, float(np.mean(ex)), turn

def main():
    t0 = time.time()
    snaps = load_sp500_history()
    all_tks = sorted({t for d, tks in snaps if d >= pd.Timestamp("2009-01-01") for t in tks})
    print(f"SP500 history: {len(snaps)} snapshots ({snaps[0][0].date()} to {snaps[-1][0].date()}), {len(all_tks)} unique tickers since 2009", flush=True)

    spy = fetch_yahoo("SPY")
    if spy is None:
        raise RuntimeError("Failed to fetch SPY")
    idx = spy.index[spy.index >= pd.Timestamp("2009-01-01")]
    print(f"SPY calendar: {len(idx)} trading days ({idx[0].date()} to {idx[-1].date()})", flush=True)

    data = {}
    def _one(sym):
        return sym, fetch_yahoo(sym)

    done = 0
    with ThreadPoolExecutor(8) as ex:
        for sym, df in ex.map(_one, all_tks):
            done += 1
            if df is not None:
                data[sym] = df
            if done % 150 == 0:
                print(f"  fetched {done}/{len(all_tks)} ({len(data)} ok) in {time.time()-t0:.1f}s", flush=True)
    missing = [t for t in all_tks if t not in data]
    print(f"Done fetch: {len(data)}/{len(all_tks)} tickers loaded ({len(missing)} missing/delisted) in {time.time()-t0:.1f}s", flush=True)

    cols = sorted(data.keys())
    O_df = pd.DataFrame({s: data[s]["open"].reindex(idx) for s in cols}, index=idx)
    C_df = pd.DataFrame({s: data[s]["close"].reindex(idx) for s in cols}, index=idx)
    DV_df = pd.DataFrame({s: data[s]["dvol"].reindex(idx) for s in cols}, index=idx)

    # Point-in-time indicators
    sma200 = C_df.rolling(200, min_periods=200).mean()
    dvol60 = DV_df.rolling(60, min_periods=20).median()
    cnt = C_df.notna().cumsum()
    mon = month_ends(idx)

    # Build point-in-time S&P 500 membership lookup (last snapshot <= date)
    snap_dates = [d for d, _ in snaps]
    col_set = set(cols)
    def pit_members(d):
        pos = np.searchsorted(snap_dates, d, side="right") - 1
        pos = max(0, min(pos, len(snaps) - 1))
        return [t for t in snaps[pos][1] if t in col_set]

    # Precompute PIT top-50 universe at each month-end (and first bar)
    first_i = int(np.searchsorted(idx, pd.Timestamp(START)))
    pit_top50 = {}
    sample_years = {}
    cov_ratios = []
    for i in range(first_i, len(idx)):
        if mon.iat[i] or i == first_i:
            d = idx[i]
            pos = max(0, np.searchsorted(snap_dates, d, side="right") - 1)
            raw_m = snaps[pos][1]
            avail_m = [t for t in raw_m if t in col_set and cnt.at[d, t] >= 200 and np.isfinite(C_df.at[d, t])]
            cov_ratios.append(len(avail_m) / max(1, len(raw_m)))
            dv = dvol60.loc[d, avail_m].dropna()
            top50 = dv.nlargest(TOP_N).index.tolist()
            pit_top50[i] = top50
            yr = d.year
            if yr in (2010, 2015, 2020, 2025, 2026) and yr not in sample_years:
                sample_years[yr] = dict(date=str(d.date()), sp500_total=len(raw_m), sp500_with_data=len(avail_m), top10=top50[:10])

    print("Sample PIT top-10 (by 60d median dollar volume within S&P 500):")
    for yr in sorted(sample_years):
        s = sample_years[yr]
        print(f"  {s['date']}: {s['sp500_with_data']}/{s['sp500_total']} S&P500 w/ data | top10: {', '.join(s['top10'])}")

    # Run trendmom top-K variants on PIT top-50
    configs = [
        ("trendmom|SMA200 + 6m ROC, top 5", "SMA200 + 6m ROC, top 5", 126, 0, 5),
        ("trendmom|SMA200 + 6m ROC, top 10", "SMA200 + 6m ROC, top 10", 126, 0, 10),
        ("trendmom|SMA200 + 12-1 ROC, top 10", "SMA200 + 12-1 ROC, top 10", 252, 21, 10),
        ("trendmom|SMA200 + 6m ROC, top 15", "SMA200 + 6m ROC, top 15", 126, 0, 15),
    ]

    results = {}
    for key, label, look, skip, K in configs:
        roc = C_df.shift(skip) / C_df.shift(look) - 1
        up = C_df > sma200
        T_df = pd.DataFrame(0.0, index=idx, columns=cols)
        cur = np.zeros(len(cols))
        col_idx = {c: j for j, c in enumerate(cols)}
        for i in range(first_i, len(idx)):
            if i in pit_top50:
                u50 = pit_top50[i]
                d = idx[i]
                r_row = roc.loc[d, u50]
                u_row = up.loc[d, u50]
                ok = u_row & (r_row > 0)
                sel = r_row[ok].nlargest(K).index.tolist()
                cur = np.zeros(len(cols))
                for s in sel:
                    cur[col_idx[s]] = 1.0 / K
            T_df.iloc[i] = cur
        eq, tr, ex, turn = run_engine(O_df, C_df, T_df, mon, START, COST)
        m = metrics(eq)
        m["is"] = metrics(eq[eq.index <= IS_END])
        m["oos"] = metrics(eq[eq.index > IS_END])
        m.update(tstats(tr))
        m["exposure"] = ex
        m["turnover"] = turn / ((eq.index[-1] - eq.index[0]).days / 365.25)
        results[key] = dict(key=key, label=label, m=m, eq=weekly(eq))
        print(f"PIT {key}: FULL CAGR={m['cagr']:.2%} Sharpe={m['sharpe']:.2f} MaxDD={m['maxdd']:.2%} | IS CAGR={m['is']['cagr']:.2%} Sharpe={m['is']['sharpe']:.2f} | OOS CAGR={m['oos']['cagr']:.2%} Sharpe={m['oos']['sharpe']:.2f} MaxDD={m['oos']['maxdd']:.2%}", flush=True)

    # PIT top-50 equal-weight buy & hold (monthly rebalanced)
    T_ew = pd.DataFrame(0.0, index=idx, columns=cols)
    cur = np.zeros(len(cols))
    col_idx = {c: j for j, c in enumerate(cols)}
    for i in range(first_i, len(idx)):
        if i in pit_top50:
            u50 = pit_top50[i]
            cur = np.zeros(len(cols))
            if u50:
                w = 1.0 / len(u50)
                for s in u50:
                    cur[col_idx[s]] = w
        T_ew.iloc[i] = cur
    eq_ew, _, ex_ew, turn_ew = run_engine(O_df, C_df, T_ew, mon, START, COST)
    m_ew = metrics(eq_ew); m_ew["is"] = metrics(eq_ew[eq_ew.index <= IS_END]); m_ew["oos"] = metrics(eq_ew[eq_ew.index > IS_END])
    print(f"PIT EW Top-50: FULL CAGR={m_ew['cagr']:.2%} Sharpe={m_ew['sharpe']:.2f} MaxDD={m_ew['maxdd']:.2%} | OOS CAGR={m_ew['oos']['cagr']:.2%} Sharpe={m_ew['oos']['sharpe']:.2f}", flush=True)

    # SPY buy & hold on exact same calendar
    spy_O = pd.DataFrame({"SPY": spy["open"].reindex(idx)}, index=idx)
    spy_C = pd.DataFrame({"SPY": spy["close"].reindex(idx)}, index=idx)
    spy_T = pd.DataFrame({"SPY": 1.0}, index=idx)
    eq_spy, _, _, _ = run_engine(spy_O, spy_C, spy_T, pd.Series(False, index=idx), START, COST)
    m_spy = metrics(eq_spy); m_spy["is"] = metrics(eq_spy[eq_spy.index <= IS_END]); m_spy["oos"] = metrics(eq_spy[eq_spy.index > IS_END])
    print(f"SPY B&H: FULL CAGR={m_spy['cagr']:.2%} Sharpe={m_spy['sharpe']:.2f} MaxDD={m_spy['maxdd']:.2%} | OOS CAGR={m_spy['oos']['cagr']:.2%} Sharpe={m_spy['oos']['sharpe']:.2f}", flush=True)

    out = dict(
        generated_utc=pd.Timestamp.now("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
        start=str(idx[first_i].date()),
        end=str(idx[-1].date()),
        is_end=IS_END,
        cost=COST,
        universe_source="fja05680/sp500 Historical Components CSV + Yahoo Finance daily OHLCV",
        ranking_proxy="Top 50 S&P 500 constituents each month-end by trailing 60-day median daily dollar volume (close * volume)",
        coverage=dict(
            sp500_unique_since_2009=len(all_tks),
            yahoo_loaded=len(data),
            yahoo_missing_delisted=len(missing),
            avg_monthly_sp500_coverage_pct=round(float(np.mean(cov_ratios) * 100), 1),
            min_monthly_sp500_coverage_pct=round(float(np.min(cov_ratios) * 100), 1),
            max_monthly_sp500_coverage_pct=round(float(np.max(cov_ratios) * 100), 1),
        ),
        limitations=(
            f"Point-in-time S&P 500 membership comes from fja05680/sp500 ({snaps[0][0].date()} to {snaps[-1][0].date()}). "
            f"Two honest limitations remain: (1) Yahoo Finance drops delisted/acquired tickers ({len(missing)} of {len(all_tks)} historical S&P 500 tickers since 2009 had no Yahoo chart data; average monthly S&P 500 coverage was {np.mean(cov_ratios)*100:.1f}%, lower in early years ~{np.min(cov_ratios)*100:.1f}%), so residual survivorship bias exists; "
            f"(2) monthly top-50 selection uses trailing 60-day median dollar volume as a 100% point-in-time size proxy because free historical shares-outstanding series are unavailable."
        ),
        samples=sample_years,
        strategies=results,
        ew_top50=dict(m=m_ew, eq=weekly(eq_ew)),
        spy=dict(m=m_spy, eq=weekly(eq_spy)),
    )
    out_path = os.path.join(DATA_DIR, "pit_stocks_backtest.json")
    json.dump(out, open(out_path, "w"), indent=1, default=float)
    print("Saved", out_path, f"in {time.time()-t0:.1f}s")

if __name__ == "__main__":
    main()
