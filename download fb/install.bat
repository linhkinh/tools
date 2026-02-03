@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   CÀI ĐẶT DEPENDENCIES
echo ========================================
echo.

echo 📦 Đang cài đặt Python packages...
pip install -r requirements.txt

echo.
echo 🌐 Đang cài đặt Playwright browsers...
playwright install chromium

echo.
echo ✅ Hoàn tất cài đặt!
echo.
pause
