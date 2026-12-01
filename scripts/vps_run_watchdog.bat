@echo off
cd /d "%~dp0.."
title Bitcoin AI Multi-Robot VPS 24/7 Watchdog (Port 8788)

echo ====================================================================
echo   BITCOIN AI MULTI-ROBOT - VPS 24/7 WATCHDOG MODE
echo   Dashboard Lokal : http://127.0.0.1:8788/
echo   MT5 Bridge API  : http://127.0.0.1:8788/api/v1/signal/latest
echo   Tekan Ctrl+C untuk berhenti.
echo ====================================================================

:loop
echo.
echo [%date% %time%] Memulai Bitcoin AI Multi-Robot Engine...
.venv\Scripts\python.exe main.py run %*
echo [%date% %time%] Proses berhenti (exit code %ERRORLEVEL%). Restart otomatis dalam 5 detik...
timeout /t 5 /nobreak >nul
goto loop
