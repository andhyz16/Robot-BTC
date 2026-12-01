@echo off
cd /d "%~dp0.."
set "TASK_NAME=BitcoinAI_MultiRobot_24x7"
set "WATCHDOG=%~dp0vps_run_watchdog.bat"

echo Mendaftarkan Windows Task Scheduler "%TASK_NAME%" agar otomatis jalan saat VPS login/reboot...
schtasks /Create /TN "%TASK_NAME%" /TR "\"%WATCHDOG%\"" /SC ONLOGON /RL HIGHEST /F
if %ERRORLEVEL%==0 (
    echo [SUKSES] Task "%TASK_NAME%" terdaftar!
    echo Untuk menghapus autostart nanti, jalankan: schtasks /Delete /TN "%TASK_NAME%" /F
) else (
    echo [ERROR] Gagal mendaftarkan Task Scheduler. Klik kanan file ini lalu pilih "Run as administrator".
)
pause
