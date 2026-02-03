@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   TẢI VIDEO FACEBOOK REELS
echo ========================================
echo.

python facebook_video_downloader.py

pause
