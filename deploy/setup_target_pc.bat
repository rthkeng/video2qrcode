@echo off
REM ===========================================================================
REM  Double-click launcher for setup_target_pc.ps1
REM  Runs the prerequisite check (read-only), then asks before applying changes.
REM  Extra arguments are passed straight through, e.g.:
REM      setup_target_pc.bat -CheckOnly
REM      setup_target_pc.bat -TrustCert -AutoStart
REM ===========================================================================
cd /d "%~dp0"

if "%~1"=="" (
    echo ========================================
    echo  Frame.io QR Uploader - target PC setup
    echo ========================================
    echo.
    echo  [1] Check only (no changes)          - default
    echo  [2] Apply everything (elevates)
    echo  [3] Apply + trust cert + autostart
    echo.
    set /p CHOICE=  Choice [1/2/3]:
    if "%CHOICE%"=="2" set ARGS=
    if "%CHOICE%"=="3" set ARGS=-TrustCert -AutoStart
    if not defined CHOICE set CHOICE=1
    if "%CHOICE%"=="1" set ARGS=-CheckOnly
) else (
    set ARGS=%*
)

echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_target_pc.ps1" %ARGS%
echo.
pause
