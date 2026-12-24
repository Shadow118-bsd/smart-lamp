@echo off
chcp 65001 > nul
title 💡 Smart Lamp AI — 1-Click Local Hub
color 0B

echo ======================================================================
echo          💡 SMART DESK LAMP — 1-CLICK LOCAL SERVER LAUNCHER
echo ======================================================================
echo.
echo [1/3] Đang kiểm tra môi trường Python...

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [LỖI] Không tìm thấy Python trên hệ thống của bạn!
    echo Vui lòng cài đặt Python 3.8+ và tích chọn "Add python.exe to PATH".
    echo Tải Python tại: https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

echo [2/3] Môi trường Python sẵn sàng!
echo [3/3] Đang khởi động Server Mạng LAN & Mở Web Dashboard...
echo.
echo ----------------------------------------------------------------------
echo  Dashboard Web: http://localhost:8080
echo  Để tắt Server, hãy đóng cửa sổ này hoặc nhấn phím Ctrl + C.
echo ----------------------------------------------------------------------
echo.

python "%~dp0app.py"

if %errorlevel% neq 0 (
    echo.
    echo [THÔNG BÁO] Server đã dừng lại.
    pause
)
