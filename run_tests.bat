@echo off
chcp 65001 >nul
echo ==========================================
echo   Frame.io QR Uploader - test suite
echo ==========================================
echo.
python -m pytest tests/ -v --tb=short
echo.
if %errorlevel% neq 0 (
    echo [ERROR] Tests failed.
    pause
    exit /b 1
)
echo All tests passed.
pause
