@echo off
title Smart Desk Lamp - Local Voice Server (Port 8080)
cd /d "%~dp0"

echo =======================================================
echo   SMART DESK LAMP - VOICE & LAN HUB SERVER (PORT 8080)
echo =======================================================
echo.

echo [1/4] Kiem tra & khoi dong Ollama Local AI tren o D (Port 11434)...
set "OLLAMA_MODELS=D:\Ollama\models"
set "OLLAMA_TMPDIR=D:\Ollama\tmp"
set "OLLAMA_MAX_LOADED_MODELS=1"
set "OLLAMA_NUM_PARALLEL=1"
set "OLLAMA_FLASH_ATTENTION=1"
netstat -ano | findstr :11434 | findstr LISTENING >nul 2>&1
if errorlevel 1 (
    if exist "D:\Ollama\ollama.exe" (
        start "" /min cmd /c "set OLLAMA_MODELS=D:\Ollama\models&& set OLLAMA_TMPDIR=D:\Ollama\tmp&& set OLLAMA_MAX_LOADED_MODELS=1&& set OLLAMA_NUM_PARALLEL=1&& set OLLAMA_FLASH_ATTENTION=1&& D:\Ollama\ollama.exe serve"
        timeout /t 2 /nobreak >nul
    ) else (
        echo [CANH BAO] Khong tim thay D:\Ollama\ollama.exe - dung che do fallback.
    )
)

echo [2/4] Don dep tien trinh cu tren Port 8080 (neu co)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8080 ^| findstr LISTENING') do (
    taskkill /F /PID %%a >nul 2>&1
)

echo [3/4] Dang mo giao dien Web Dashboard: http://localhost:8080
start "" "http://localhost:8080"

echo [4/4] Dang chay server\app.py (Dung cua so nay de tat server)...
echo.
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=1"
python -u server\app.py

if errorlevel 1 (
    echo.
    echo [LOI] Server bi dung. Nhan phim bat ky de dong...
    pause > nul
)
