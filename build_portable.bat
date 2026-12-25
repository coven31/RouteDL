@echo off
chcp 65001 >nul
rem Сборка портативной версии RouteDL (ZIP)
rem Портативная версия: все данные рядом с программой (portable.flag)

set "SRC=%~dp0"
set "OUT=%SRC%RouteDL-Portable.zip"
set "STAGE=%TEMP%\routedl_portable"

if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%\RouteDL"

rem Копируем исходники (без runtime, bin, данных, кэша)
xcopy /s /i /e /y /q "%SRC%*.py" "%STAGE%\RouteDL\" >nul
xcopy /s /i /e /y /q "%SRC%tests\" "%STAGE%\RouteDL\tests\" >nul
xcopy /s /i /e /y /q "%SRC%bin\" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%requirements.txt" "%STAGE%\RouteDL\" >nul
copy /y "%SRC%routedl.ico" "%STAGE%\RouteDL\" >nul
copy /y "%SRC%RouteDL.bat" "%STAGE%\RouteDL\" >nul
copy /y "%SRC%install.bat" "%STAGE%\RouteDL\" >nul
copy /y "%SRC%README.md" "%STAGE%\RouteDL\" >nul
copy /y "%SRC%LICENSE" "%STAGE%\RouteDL\" >nul

rem Портативный флаг: все данные будут рядом с программой
type nul > "%STAGE%\RouteDL\portable.flag"

rem Архивируем
powershell -NoProfile -Command "Compress-Archive -Path '%STAGE%\RouteDL' -DestinationPath '%OUT%' -Force"
if exist "%STAGE%" rmdir /s /q "%STAGE%"

echo.
echo Portable version created: %OUT%
pause
