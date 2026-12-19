# Dashboard XAU

Situs statis + data otomatis dari sumber gratis (FRED, Yahoo Finance, CFTC). WGC diinput manual di `data/wgc.json`.

## Pasang
1. Buat repo GitHub baru, upload semua isi folder ini (termasuk folder `.github`).
2. Settings → Pages → Source: `Deploy from a branch`, branch `main`, folder `/ (root)`.
3. Tab Actions → `update-data` → Run workflow. Tunggu hijau, lalu buka alamat Pages.
4. (Opsional) Settings → Secrets → Actions → tambah `FRED_API_KEY` bila kamu punya; tanpa itu skrip memakai unduhan CSV FRED.

## Belum teruji langsung
Skrip ini ditulis tanpa akses internet, jadi run pertama adalah ujiannya. Kalau Actions merah, salin log-nya ke chat dan kita perbaiki.
