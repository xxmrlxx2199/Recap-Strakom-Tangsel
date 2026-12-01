@echo off
cd /d "%~dp0"
echo Menjalankan Aplikasi Laporan Strakom Kantah Tangsel...
start "" "http://127.0.0.1:8787"
".\.venv\Scripts\python.exe" -m uvicorn app.server:app --host 127.0.0.1 --port 8787 --reload --reload-dir app
pause
