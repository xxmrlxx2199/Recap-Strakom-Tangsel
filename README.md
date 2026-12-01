# Recap Strakom Tangsel

Aplikasi lokal berbasis FastAPI + HTML UI untuk menarik daftar postingan dan metrik (`Link`, `Thumbnail`, `Views`, `Likes`, `Comments`, `Tanggal`) dari **Instagram, Facebook, TikTok, YouTube, dan X/Twitter**, lalu mengirimkannya ke **Google Spreadsheet** (tab `Gabungan_Konten` lintas platform + tab terpisah per platform) maupun file `.xlsx`.

## Fitur Utama
- **UI 3 Langkah Sederhana:** Dirancang ramah pengguna baru (`01 Ambil Data` → `02 Cek & Koreksi` → `03 Kirim ke Google Sheets`), lengkap dengan drawer **Panduan** (termasuk langkah ekspor CSV Meta Business Suite) dan **Pengaturan**.
- **YouTube:** YouTube Data API v3 resmi (autentikasi header `X-Goog-Api-Key`, fallback `yt-dlp`).
- **Instagram:** Meta Graph API resmi + **Upload CSV Meta Business Suite** untuk melengkapi angka *Views* semua postingan secara aman & sesuai ToS.
- **Facebook:** Upload CSV resmi dari Meta Business Suite (konversi waktu PST → WIB & pencegahan duplikat `pfbid`).
- **TikTok:** Penarikan postingan video & foto/carousel publik tanpa login via guest browser `/api/post/item_list` (fallback `yt-dlp`).
- **X / Twitter:** Penarikan via profil browser Playwright (disarankan memakai akun *viewer* terpisah, bukan akun resmi kantor) serta fallback `oEmbed`.
- **Sync Langsung ke Google Spreadsheet:** Melalui [Code.gs](apps_script/Code.gs) (Google Apps Script Web App) dengan formula `=HYPERLINK(...)` dan `=IMAGE(...)` serta pencocokan konten lintas platform secara kronologis.

## Cara Instalasi (Laptop Baru)
1. Pastikan **Python 3.11+** dan **Google Chrome / Microsoft Edge** sudah terpasang.
2. Buat virtual environment & pasang dependensi:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Salin `.env.example` menjadi `.env` lalu isi API key sesuai kebutuhan (`YOUTUBE_API_KEY`, `META_ACCESS_TOKEN`, `IG_ACCOUNT_ID`).
4. (Opsional) Pasang [Code.gs](apps_script/Code.gs) di Google Spreadsheet tujuan (*Extensions → Apps Script → Deploy → Web app*) untuk mengaktifkan tombol **Kirim ke Google Spreadsheet**.
5. Jalankan `run_app.bat` lalu buka `http://127.0.0.1:8787`.

## Catatan Keamanan
- Jangan pernah mengunggah `.env`, `browser_profile/`, `data/`, `output/`, maupun file `.xlsx`/`.csv` ke repository publik (semuanya sudah diblokir di `.gitignore`).
- Server berjalan lokal di `127.0.0.1:8787` dengan validasi host lokal, proteksi CSRF lintas situs, proteksi formula injection, serta validasi domain URL.
