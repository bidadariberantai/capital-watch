"""Penjelajah API IMF (SDMX 3.0) untuk cadangan emas bank sentral. Hanya mencetak ke log; belum menulis data."""
import requests
BASE = "https://api.imf.org/external/sdmx/3.0"
def show(path, params=None):
    try:
        r = requests.get(BASE + path, params=params, headers={"Accept": "application/json"}, timeout=60)
        print(">>", r.status_code, r.url); print(r.text[:2500]); print()
    except Exception as e: print(">> error", path, e)
show("/structure/dataflow/IMF.STA/IRFCL/+", {"references": "descendants", "detail": "full"})
show("/data/dataflow/IMF.STA/IRFCL/+/*", {"lastNObservations": 1})
