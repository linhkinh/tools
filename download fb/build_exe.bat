@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   BUILD DOWNLOAD FB -> EXE
echo ========================================
echo.

python -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo [INFO] Cai dat PyInstaller...
    pip install pyinstaller
    if errorlevel 1 (
        echo [ERROR] Khong the cai PyInstaller.
        pause
        exit /b 1
    )
)

echo.
echo [INFO] Dang build launcher -> DownloadFB.exe ...
echo.

pyinstaller --noconfirm --onefile --console ^
    --name "DownloadFB" ^
    launcher.py

if errorlevel 1 (
    echo [ERROR] Build that bai.
    pause
    exit /b 1
)

echo.
echo ========================================
echo   BUILD THANH CONG
echo ========================================
echo.
echo   Exe: dist\DownloadFB.exe
copy /Y "dist\DownloadFB.exe" "DownloadFB.exe" >nul 2>&1 && echo   Da copy: DownloadFB.exe (trong thu muc download fb)
echo.
echo   Chay DownloadFB.exe cung thu muc voi:
echo     - gui_app.py, facebook_video_downloader.py, facebook_caption_copier.py
echo.
echo   Lan dau: DownloadFB.exe --install-deps  (cai dependencies + Chromium)
echo   Sau do:  DownloadFB.exe
echo.
pause
