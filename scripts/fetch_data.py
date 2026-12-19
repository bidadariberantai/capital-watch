"""Tarik data gratis -> data/*.json. Tiap blok berdiri sendiri: satu gagal, yang lain tetap jalan."""
import io, json, os, re, traceback
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
import pandas as pd, requests, yfinance as yf

OUT = Path(__file__).resolve().parent.parent / "data"
START = "2015-01-01"
CORR_WINDOW = 60
UA = {"User-Agent": "Mozilla/5.0 (xau-dashboard; personal project)"}
INFO = {}  # catatan sumber yang dipakai, ditulis ke meta.json

def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, separators=(",", ":")))

def clean(s):
    s = s.copy(); s.index = pd.to_datetime(s.index)
    if s.index.tz is not None: s.index = s.index.tz_localize(None)
    return s.sort_index().dropna()

def fred(series):
    key = os.getenv("FRED_API_KEY")
    if not key: raise RuntimeError("FRED_API_KEY belum diset (Settings > Secrets > Actions)")
    r = requests.get("https://api.stlouisfed.org/fred/series/observations", timeout=60,
        params={"series_id": series, "api_key": key, "file_type": "json", "observation_start": START})
    r.raise_for_status()
    d = pd.DataFrame(r.json()["observations"])
    return clean(pd.Series(pd.to_numeric(d["value"], errors="coerce").values, index=pd.to_datetime(d["date"])))

def yahoo(ticker):
    c = yf.download(ticker, start=START, progress=False, auto_adjust=True)["Close"]
    return clean(c.iloc[:, 0] if isinstance(c, pd.DataFrame) else c)

def twelve(symbol, size=3500):
    key = os.getenv("TWELVEDATA_API_KEY")
    if not key: raise RuntimeError("TWELVEDATA_API_KEY belum diset")
    j = requests.get("https://api.twelvedata.com/time_series", timeout=60,
        params={"symbol": symbol, "interval": "1day", "outputsize": size, "apikey": key}).json()
    if j.get("status") == "error" or "values" not in j: raise RuntimeError(f"Twelve Data: {j.get('message', j)}")
    d = pd.DataFrame(j["values"])
    return clean(pd.Series(pd.to_numeric(d["close"]).values, index=pd.to_datetime(d["datetime"])))

def gold():
    try:
        s = yahoo("GC=F")
        if len(s) > 200: INFO["gold_source"] = "Yahoo Finance GC=F (futures)"; return s
        print("Yahoo: data emas terlalu sedikit, pindah ke Twelve Data")
    except Exception:
        traceback.print_exc()
    s = twelve("XAU/USD"); INFO["gold_source"] = "Twelve Data XAU/USD (spot)"; return s

def probe_twelve():
    """Uji apakah XAU/USD tersedia di paket gratis; hasilnya muncul di log dan meta.json."""
    if not os.getenv("TWELVEDATA_API_KEY"): return "tidak diuji (tanpa kunci)"
    try: twelve("XAU/USD", 5); return "ok: XAU/USD tersedia di paket ini"
    except Exception as e: return f"gagal: {e}"

def market():
    df = pd.DataFrame({"gold": gold(), "ry": fred("DFII10"), "usd": fred("DTWEXBGS")}).ffill().dropna()
    chg = pd.DataFrame({"gold": df.gold.pct_change(), "ry": df.ry.diff(), "usd": df.usd.pct_change()}).dropna()
    c_ry = chg.gold.rolling(CORR_WINDOW).corr(chg.ry); c_us = chg.gold.rolling(CORR_WINDOW).corr(chg.usd)
    yearly = chg.groupby(chg.index.year).apply(lambda g: pd.Series({"ry": g.gold.corr(g.ry), "usd": g.gold.corr(g.usd), "n": len(g)}))
    r = lambda s, n=2: [None if pd.isna(v) else round(float(v), n) for v in s]
    ds = lambda i: [d.strftime("%Y-%m-%d") for d in i]
    save("market.json", {"dates": ds(df.index), "gold": r(df.gold), "ry": r(df.ry), "usd": r(df.usd, 3),
        "corr": {"dates": ds(chg.index), "ry": r(c_ry), "usd": r(c_us), "window": CORR_WINDOW},
        "yearly": [{"year": int(y), "ry": round(float(v.ry), 2), "usd": round(float(v.usd), 2), "n": int(v.n)} for y, v in yearly.iterrows()]})

def cot():
    # Disaggregated Futures Only; emas COMEX = kode 088691
    r = requests.get("https://publicreporting.cftc.gov/resource/72hh-3qpy.json", timeout=60,
        params={"cftc_contract_market_code": "088691", "$order": "report_date_as_yyyy_mm_dd DESC", "$limit": 520})
    r.raise_for_status()
    d = pd.DataFrame(r.json()); d["date"] = pd.to_datetime(d["report_date_as_yyyy_mm_dd"])
    for c in ["open_interest_all", "m_money_positions_long_all", "m_money_positions_short_all"]: d[c] = pd.to_numeric(d[c])
    d = d.sort_values("date"); d["net"] = d.m_money_positions_long_all - d.m_money_positions_short_all
    lo, hi = d.net.rolling(156, min_periods=52).min(), d.net.rolling(156, min_periods=52).max()
    d["idx"] = (d.net - lo) / (hi - lo) * 100
    save("cot.json", {"rows": [{"date": x.date.strftime("%Y-%m-%d"), "net": int(x.net), "oi": int(x.open_interest_all),
        "pct_oi": round(x.net / x.open_interest_all * 100, 1), "idx": None if pd.isna(x.idx) else round(float(x.idx))} for x in d.itertuples()]})

def gld():
    # Cari tautan arsip XLSX di halaman resmi SPDR, lalu baca kolom Date dan Tonnes.
    page = requests.get("https://www.spdrgoldshares.com/usa/historical-data/", headers=UA, timeout=60); page.raise_for_status()
    links = re.findall(r'href="([^"]+\.xlsx[^"]*)"', page.text, flags=re.I)
    if not links: raise RuntimeError("Tautan XLSX arsip GLD tidak ada di HTML halaman (mungkin dirender JavaScript)")
    pick = next((l for l in links if re.search("archive|histor", l, re.I)), links[0])
    f = requests.get(urljoin(page.url, pick), headers=UA, timeout=120); f.raise_for_status()
    for name, raw in pd.read_excel(io.BytesIO(f.content), sheet_name=None, header=None).items():
        for i in range(min(15, len(raw))):
            row = raw.iloc[i].astype(str).str.lower()
            t = [j for j, v in enumerate(row) if "tonne" in v]; dt = [j for j, v in enumerate(row) if v.strip() == "date"]
            if t and dt:
                b = raw.iloc[i + 1:, [dt[0], t[0]]]; b.columns = ["date", "t"]
                b = b.assign(date=pd.to_datetime(b.date, errors="coerce"), t=pd.to_numeric(b.t, errors="coerce")).dropna()
                b = b[b.date >= START].sort_values("date")
                save("gld.json", {"dates": [d.strftime("%Y-%m-%d") for d in b.date], "tonnes": [round(float(v), 2) for v in b.t]}); return
    raise RuntimeError("Kolom Date/Tonnes tidak ditemukan di XLSX; kirim log ini ke Claude")

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    status = {}
    for name, fn in [("market", market), ("cot", cot), ("gld", gld)]:
        try: fn(); status[name] = "ok"
        except Exception as e: traceback.print_exc(); status[name] = f"gagal: {e}"
    status["twelvedata_xauusd"] = probe_twelve()
    save("meta.json", {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "status": status, **INFO})
    print(json.dumps(status, indent=1, ensure_ascii=False))
