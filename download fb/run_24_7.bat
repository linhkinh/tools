@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   CHẠY 24/7 - QUÉT THEO CẤU HÌNH (SỐ NGÀY + TẢI TẤT CẢ / TOP N)
echo ========================================
echo.
echo 💡 Cấu hình: --scan-mode (days_all|days_top_n) --scan-days N --top-n M
echo    Ví dụ: days_all + 7 ngày = quét 7 ngày, tải tất cả.
echo 💡 Nhấn Ctrl+C để dừng
echo.

python facebook_video_downloader.py --continuous --check-interval 2.0 --scan-mode days_all --scan-days 7 --top-n 50

pause
