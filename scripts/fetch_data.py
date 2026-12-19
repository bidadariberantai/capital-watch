"""Tarik data gratis -> data/*.json. Tiap blok berdiri sendiri: satu gagal, yang lain tetap jalan."""
import io, json, os, re, traceback
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
import pandas as pd, requests, yfinance as yf

OUT = Path(__file__).resolve().parent.parent / "data"
START = "2015-01-01"
CORR_WINDOW = 60
UA = {"User-Agent": "Mozilla/5.0 (xau-dashboard; personal project)"}
STATE = {}  # hasil antar-blok, dipakai untuk ringkasan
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
    STATE["m"] = dict(date=df.index[-1].strftime("%Y-%m-%d"), g=float(df.gold.pct_change().iloc[-1]*100), ry=float(df.ry.iloc[-1]), dry=float(df.ry.diff().iloc[-1]*100),
        u=float(df.usd.pct_change().iloc[-1]*100), cr=float(c_ry.iloc[-1]), cu=float(c_us.iloc[-1]))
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

FEEDS = [("The Fed: kebijakan moneter", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
         ("The Fed: pidato dan kesaksian", "https://www.federalreserve.gov/feeds/speeches_and_testimony.xml")]

def macro():
    """Angka rilis terbaru vs sebelumnya, dihitung dari seri FRED (data bisa sudah direvisi BLS)."""
    mm = lambda x: (x.pct_change() * 100).dropna()
    yy = lambda x: (x.pct_change(12) * 100).dropna()
    ff = fred("DFEDTARU")
    series = [("nfp", "Nonfarm payrolls (ribu)", fred("PAYEMS").diff().dropna(), 0, "k"),
              ("unrate", "Tingkat pengangguran", fred("UNRATE"), 1, "%"),
              ("cpi_mm", "CPI bulanan", mm(fred("CPIAUCSL")), 1, "%"),
              ("cpi_yy", "CPI tahunan (dari indeks SA)", yy(fred("CPIAUCSL")), 1, "%"),
              ("core_mm", "Core CPI bulanan", mm(fred("CPILFESL")), 1, "%"),
              ("ppi_mm", "PPI bulanan (final demand)", mm(fred("PPIFIS")), 1, "%")]
    rows = [{"id": i, "label": l, "d": d, "u": u, "cur": round(float(x.iloc[-1]), 3), "prev": round(float(x.iloc[-2]), 3),
             "cd": x.index[-1].strftime("%Y-%m"), "pd": x.index[-2].strftime("%Y-%m")} for i, l, x, d, u in series]
    cur = ff.iloc[-1]; old = ff[ff != cur]
    rows.append({"id": "fed", "label": "Batas atas suku bunga The Fed", "d": 2, "u": "%", "cur": float(cur), "prev": float(old.iloc[-1]),
                 "cd": ff.index[-1].strftime("%Y-%m-%d"), "pd": old.index[-1].strftime("%Y-%m-%d")})
    STATE["macro"] = rows; save("macro.json", {"rows": rows})

def news():
    items = []
    for src, url in FEEDS:
        r = requests.get(url, headers=UA, timeout=60); r.raise_for_status()
        for it in ET.fromstring(r.content.lstrip(b"\xef\xbb\xbf")).iter("item"):
            g = lambda t: (it.findtext(t) or "").strip()
            try: d = parsedate_to_datetime(g("pubDate"))
            except Exception: continue
            items.append({"t": g("title"), "u": g("link"), "d": d.strftime("%Y-%m-%d"), "s": src})
    items.sort(key=lambda x: x["d"], reverse=True); save("news.json", {"items": items[:20]})

def calendar():
    r = requests.get("https://www.bls.gov/schedule/news_release/bls.ics", headers=UA, timeout=60); r.raise_for_status()
    today, ev = datetime.now(timezone.utc).strftime("%Y%m%d"), []
    for b in r.text.split("BEGIN:VEVENT")[1:]:
        s_, d_ = re.search(r"SUMMARY:(.*)", b), re.search(r"DTSTART[^:]*:(\d{8})", b)
        if s_ and d_ and re.search("Employment Situation|Consumer Price Index|Producer Price Index", s_.group(1)) and d_.group(1) >= today:
            x = d_.group(1); ev.append({"d": f"{x[:4]}-{x[4:6]}-{x[6:]}", "t": s_.group(1).strip()})
    if not ev: raise RuntimeError("Tidak ada rilis NFP/CPI/PPI di kalender BLS (format .ics mungkin berubah)")
    ev.sort(key=lambda x: x["d"]); save("calendar.json", {"items": ev[:8]})

def summary():
    """Ringkasan otomatis berbasis aturan: hanya angka yang sudah ada, tanpa karangan."""
    m, a = STATE["m"], {r["id"]: r for r in STATE["macro"]}
    ud = lambda v: "naik" if v >= 0 else "turun"
    L = [f"Pada {m['date']}, emas {ud(m['g'])} {abs(m['g']):.1f}%, yield riil 10 tahun {ud(m['dry'])} {abs(m['dry']):.0f} bps ke {m['ry']:.2f}%, dan indeks dolar {ud(m['u'])} {abs(m['u']):.1f}%.",
         "Arah emas dan yield hari itu " + ("sesuai" if m["g"] * m["dry"] < 0 else "berlawanan dengan") + " pola klasik (emas melawan yield).",
         f"Korelasi 60 hari: emas–yield {m['cr']:.2f}, emas–dolar {m['cu']:.2f}."]
    n, u, c, k, f = a["nfp"], a["unrate"], a["cpi_mm"], a["core_mm"], a["fed"]
    L += [f"NFP {n['cd']}: {n['cur']:+.0f} ribu, sebelumnya {n['prev']:+.0f} ribu. Pengangguran {u['cur']:.1f}% (sebelumnya {u['prev']:.1f}%).",
          f"CPI {c['cd']}: {c['cur']:+.1f}% bulanan (sebelumnya {c['prev']:+.1f}%); core {k['cur']:+.1f}% (sebelumnya {k['prev']:+.1f}%).",
          f"Batas atas suku bunga The Fed: {f['cur']:.2f}%, sebelumnya {f['prev']:.2f}%."]
    save("summary.json", {"lines": L})

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    status = {}
    for name, fn in [("market", market), ("macro", macro), ("cot", cot), ("gld", gld), ("news", news), ("calendar", calendar), ("summary", summary)]:
        try: fn(); status[name] = "ok"
        except Exception as e: traceback.print_exc(); status[name] = f"gagal: {e}"
    status["twelvedata_xauusd"] = probe_twelve()
    save("meta.json", {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "status": status, **INFO})
    print(json.dumps(status, indent=1, ensure_ascii=False))
