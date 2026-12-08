@echo off
cd /d "%~dp0.."
.venv\Scripts\python.exe main.py train --bars 5000 --epochs 28 %*
pause
