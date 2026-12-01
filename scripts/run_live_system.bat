@echo off
cd /d "%~dp0.."
echo ====================================================================
echo  Bitcoin AI Trading Agent Room (Localhost Dashboard + Telegram + MT5)
echo  Dashboard : http://127.0.0.1:8788/
echo  MT5 API   : http://127.0.0.1:8788/api/v1/signal/latest
echo ====================================================================
start "" http://127.0.0.1:8788/
.venv\Scripts\python.exe main.py run %*
pause
