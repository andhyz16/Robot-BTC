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

echo.
echo Update selesai! Silakan restart scripts\vps_run_watchdog.bat (dan re-compile EA jika ada perubahan .mq5).
pause
