@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0.."

echo ====================================================================
echo   BITCOIN AI MULTI-ROBOT - WINDOWS VPS 1-CLICK SETUP
echo ====================================================================
echo.

REM 1. Siapkan .venv (prioritas uv jika ada, fallback ke python -m venv)
where uv >nul 2>nul
if %ERRORLEVEL%==0 (
    echo [1/4] Membuat virtual environment dengan uv...
    if not exist ".venv\Scripts\python.exe" (
        uv venv .venv --python 3.12
    )
    echo [2/4] Menginstal dependensi Python...
    uv pip install --python .venv\Scripts\python.exe -r requirements.txt
) else (
    echo [1/4] Membuat virtual environment dengan python...
    if not exist ".venv\Scripts\python.exe" (
        python -m venv .venv
    )
    echo [2/4] Menginstal dependensi Python...
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\python.exe -m pip install -r requirements.txt
)

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Gagal membuat .venv. Pastikan Python 3.10-3.12 atau uv sudah terinstal di VPS.
    pause
    exit /b 1
)

REM 2. Salin .env.example menjadi .env jika belum ada
if not exist ".env" (
    echo [3/4] Membuat file .env dari .env.example...
    copy /Y ".env.example" ".env" >nul
    echo       PENTING: Edit file .env untuk mengisi TELEGRAM_BOT_TOKEN ^& TELEGRAM_CHAT_ID!
) else (
    echo [3/4] File .env sudah ada, dilewati agar pengaturan Anda tidak tertimpa.
)

REM 3. Otomatis salin EA .mq5 ke semua instalasi Terminal MT5 yang ditemukan di AppData
echo [4/4] Mencari folder MQL5\Experts MetaTrader 5 di VPS...
set FOUND_MT5=0
for /d %%D in ("%APPDATA%\MetaQuotes\Terminal\*") do (
    if exist "%%D\MQL5\Experts" (
        copy /Y "mt5_ea\BitcoinAI_MasterBridge_EA.mq5" "%%D\MQL5\Experts\" >nul
        echo       Disalin ke: %%D\MQL5\Experts\BitcoinAI_MasterBridge_EA.mq5
        set FOUND_MT5=1
    )
)
if "!FOUND_MT5!"=="0" (
    echo       Folder MT5 tidak terdeteksi otomatis. Salin manual file mt5_ea\BitcoinAI_MasterBridge_EA.mq5 ke MQL5\Experts.
)

echo.
echo ====================================================================
echo   SETUP VPS SELESAI! Langkah berikutnya:
echo   1. Edit file .env (isi TELEGRAM_ENABLED=true, TOKEN bot BTC, CHAT_ID)
echo   2. Jalankan scripts\train_ai.bat (latih model AI dengan data BTC live)
echo   3. Buka MetaEditor di MT5, Compile BitcoinAI_MasterBridge_EA.mq5
echo   4. Jalankan scripts\vps_run_watchdog.bat untuk mode 24/7 auto-restart
echo ====================================================================
pause
