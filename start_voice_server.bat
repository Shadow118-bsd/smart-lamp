@echo off
title Smart Desk Lamp - Local Voice Server (Port 8080)
cd /d "%~dp0"

echo =======================================================
echo   SMART DESK LAMP - VOICE & LAN HUB SERVER (PORT 8080)
echo =======================================================
echo.

echo [1/3] Don dep tien trinh cu tren Port 8080 (neu co)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8080 ^| findstr LISTENING') do (
    taskkill /F /PID %%a >nul 2>&1
)

echo [2/3] Dang mo giao dien Web Dashboard: http://localhost:8080
start "" "http://localhost:8080"

echo [3/3] Dang chay server\app.py (Dung cua so nay de tat server)...
echo.
python -u server\app.py

if errorlevel 1 (
    echo.
    echo [LOI] Server bi dung. Nhan phim bat ky de dong...
    pause > nul
)
