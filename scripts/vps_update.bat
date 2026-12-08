@echo off
cd /d "%~dp0.."

echo ====================================================================
echo   BITCOIN AI - UPDATE KODE TERBARU DARI GITHUB (VPS)
echo ====================================================================
git pull origin main
if %ERRORLEVEL% NEQ 0 (
    echo [WARNING] git pull gagal. Cek koneksi atau status perubahan lokal.
    pause
    exit /b 1
)

where uv >nul 2>nul
if %ERRORLEVEL%==0 (
    uv pip install --python .venv\Scripts\python.exe -r requirements.txt
) else (
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

for /d %%D in ("%APPDATA%\MetaQuotes\Terminal\*") do (
    if exist "%%D\MQL5\Experts" (
        copy /Y "mt5_ea\BitcoinAI_MasterBridge_EA.mq5" "%%D\MQL5\Experts\" >nul
    )
)

REM Otomatis sinkronkan batas Sniper 70%+ di .env tanpa menyentuh token Telegram / MT5_TERMINAL_PATH
if exist ".env" (
    .venv\Scripts\python.exe scripts\apply_v6_env.py
)

echo.
echo Update selesai! Silakan compile EA di MT5 (klik Reset lalu OK di Inputs EA) dan jalankan scripts\vps_run_watchdog.bat!
pause
