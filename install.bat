@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_env.ps1" %*
if errorlevel 1 (
    echo RouteDL setup failed. See the error above.
    pause
    exit /b 1
)
echo.
echo Done. Start RouteDL.exe
pause
