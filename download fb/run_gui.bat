@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   FACEBOOK VIDEO DOWNLOADER - GUI
echo ========================================
echo.

python gui_app.py
pause
