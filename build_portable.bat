@echo off
chcp 65001 >nul
rem Сборка портативной версии RouteDL (ZIP) — обёртка над build_release.ps1
rem Портативная версия самодостаточна: свой Python в runtime, запуск RouteDL.exe
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_release.ps1" -PortableOnly
if errorlevel 1 (
    echo Portable build failed. See the error above.
    pause
    exit /b 1
)
pause
