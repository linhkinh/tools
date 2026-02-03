@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   CẬP NHẬT CAPTION CHO VIDEO ĐÃ TẢI
echo ========================================
echo.

python facebook_caption_copier.py

pause
