@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   DỌN DẸP FILE TẠM / BUILD
echo ========================================
echo.

if exist "__pycache__" (
    rmdir /s /q "__pycache__"
    echo   Da xoa: __pycache__
)
if exist "build" (
    rmdir /s /q "build"
    echo   Da xoa: build
)
if exist "dist" (
    rmdir /s /q "dist"
    echo   Da xoa: dist
)
del /q *.spec 2>nul && echo   Da xoa: *.spec

echo.
echo   Xong. Thu muc download fb da don dep.
echo.
pause
