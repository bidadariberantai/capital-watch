# Dashboard XAU

Situs statis + data otomatis dari sumber gratis. Sumber: FRED (yield riil DFII10, dolar broad DTWEXBGS), CFTC (COT), situs SPDR (tonase GLD), harga emas dari Yahoo Finance dengan cadangan Twelve Data. WGC diinput manual di `data/wgc.json` tiap kuartal.

## Pasang
1. Buat repo GitHub, upload semua isi folder ini (termasuk folder `.github`).
2. Settings → Secrets and variables → Actions → New repository secret:
   - `FRED_API_KEY` (wajib; gratis di fred.stlouisfed.org setelah daftar akun)
   - `TWELVEDATA_API_KEY` (opsional; gratis di twelvedata.com, dipakai sebagai cadangan harga emas)
3. Settings → Pages → Source: `Deploy from a branch`, branch `main`, folder `/ (root)`.
4. Tab Actions → `update-data` → Run workflow.
5. Buka `data/meta.json` di repo: isinya status tiap sumber dan hasil uji XAU/USD di Twelve Data.

## Belum teruji langsung
Skrip ditulis tanpa akses internet. Tiga hal paling mungkin perlu penyesuaian di run pertama: tautan XLSX arsip GLD, nama kolom file itu, dan kunci data IMF (`scripts/imf_probe.py` hanya mencetak struktur ke log). Kirim isi `meta.json` dan log Actions ke chat, kita perbaiki bersama.
