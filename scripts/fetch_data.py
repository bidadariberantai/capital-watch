"""Tarik data gratis -> data/*.json. Tiap blok berdiri sendiri: kalau satu gagal, yang lain tetap jalan."""
import io, json, os, traceback
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd, requests, yfinance as yf

OUT = Path(__file__).resolve().parent.parent / "data"
START = "2015-01-01"
CORR_WINDOW = 60  # hari kerja

def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, separators=(",", ":")))

def fred(series):
    key = os.getenv("FRED_API_KEY")
    if key:  # jalur API resmi
        r = requests.get("https://api.stlouisfed.org/fred/series/observations", timeout=60,
            params={"series_id": series, "api_key": key, "file_type": "json", "observation_start": START})
        r.raise_for_status()
        d = pd.DataFrame(r.json()["observations"])
        return pd.Series(pd.to_numeric(d["value"], errors="coerce").values, index=pd.to_datetime(d["date"])).dropna()
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series, "cosd": START}, timeout=60)
    r.raise_for_status()
    d = pd.read_csv(io.StringIO(r.text), index_col=0, parse_dates=True)
    return pd.to_numeric(d.iloc[:, 0], errors="coerce").dropna()

def px(ticker):
    c = yf.download(ticker, start=START, progress=False, auto_adjust=True)["Close"]
    return (c.iloc[:, 0] if isinstance(c, pd.DataFrame) else c).dropna()

def market():
    df = pd.DataFrame({"gold": px("GC=F"), "ry": fred("DFII10"), "dxy": px("DX-Y.NYB")}).ffill().dropna()
    chg = pd.DataFrame({"gold": df.gold.pct_change(), "ry": df.ry.diff(), "dxy": df.dxy.pct_change()}).dropna()
    c_ry = chg.gold.rolling(CORR_WINDOW).corr(chg.ry)
    c_dx = chg.gold.rolling(CORR_WINDOW).corr(chg.dxy)
    yearly = chg.groupby(chg.index.year).apply(lambda g: pd.Series({"ry": g.gold.corr(g.ry), "dxy": g.gold.corr(g.dxy), "n": len(g)}))
    r = lambda s, n=2: [None if pd.isna(v) else round(float(v), n) for v in s]
    save("market.json", {
        "dates": [d.strftime("%Y-%m-%d") for d in df.index],
        "gold": r(df.gold), "ry": r(df.ry), "dxy": r(df.dxy),
        "corr": {"dates": [d.strftime("%Y-%m-%d") for d in chg.index], "ry": r(c_ry), "dxy": r(c_dx), "window": CORR_WINDOW},
        "yearly": [{"year": int(y), "ry": round(float(v.ry), 2), "dxy": round(float(v.dxy), 2), "n": int(v.n)} for y, v in yearly.iterrows()],
    })

def cot():
    # Disaggregated, Futures Only; kode kontrak emas COMEX = 088691
    r = requests.get("https://publicreporting.cftc.gov/resource/72hh-3qpy.json", timeout=60,
        params={"cftc_contract_market_code": "088691", "$order": "report_date_as_yyyy_mm_dd DESC", "$limit": 520})
    r.raise_for_status()
    d = pd.DataFrame(r.json())
    d["date"] = pd.to_datetime(d["report_date_as_yyyy_mm_dd"])
    for c in ["open_interest_all", "m_money_positions_long_all", "m_money_positions_short_all"]:
        d[c] = pd.to_numeric(d[c])
    d = d.sort_values("date")
    d["net"] = d.m_money_positions_long_all - d.m_money_positions_short_all
    lo, hi = d.net.rolling(156, min_periods=52).min(), d.net.rolling(156, min_periods=52).max()
    d["idx"] = (d.net - lo) / (hi - lo) * 100
    save("cot.json", {"rows": [{"date": x.date.strftime("%Y-%m-%d"), "net": int(x.net), "oi": int(x.open_interest_all),
        "pct_oi": round(x.net / x.open_interest_all * 100, 1), "idx": None if pd.isna(x.idx) else round(float(x.idx))}
        for x in d.itertuples()]})

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    status = {}
    for name, fn in [("market", market), ("cot", cot)]:
        try:
            fn(); status[name] = "ok"
        except Exception:
            traceback.print_exc(); status[name] = "gagal"
    save("meta.json", {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "status": status})
    print(status)
