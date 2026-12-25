@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [GAGAL] Lingkungan Python ^(.venv^) belum dibuat.
    echo Ikuti langkah di bagian "Instalasi" pada README.md, lalu jalankan lagi file ini.
    pause
    exit /b 1
)
echo Memulai Alat Anotasi... Browser akan terbuka otomatis. Tutup jendela ini untuk berhenti.
".venv\Scripts\python.exe" -m alat_anotasi.server --port 8765 %*
if errorlevel 1 (
    echo.
    echo [GAGAL] Server berhenti dengan kesalahan. Baca pesan di atas.
    pause
    exit /b 1
)
