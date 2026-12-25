@echo off
chcp 65001 >nul
rem Сборка портативной версии RouteDL (ZIP)
rem Портативная версия: все данные рядом с программой (portable.flag)
rem Исключаются: runtime, данные, кэш, __pycache__, артефакты, большие бинарники

set "SRC=%~dp0"
set "OUT=%SRC%RouteDL-Portable.zip"
set "STAGE=%TEMP%\routedl_portable"

if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%\RouteDL"

rem Копируем только необходимые .py файлы (корневой уровень, без поддиректорий)
copy /y "%SRC%*.py" "%STAGE%\RouteDL\" >nul
rem Удаляем служебные скрипты
 del /q "%STAGE%\RouteDL\diag_*.py" 2>nul
 del /q "%STAGE%\RouteDL\patch*.py" 2>nul
 del /q "%STAGE%\RouteDL\apply_patch*.py" 2>nul
 del /q "%STAGE%\RouteDL\probe_nodes.py" 2>nul

rem Тесты
xcopy /s /i /e /y /q /exclude:NUL "%SRC%tests\" "%STAGE%\RouteDL\tests\" >nul
for /d /r "%STAGE%\RouteDL\tests" %%d in (__pycache__) do rmdir /s /q "%%d"

rem Бинарники (только необходимые, без больших архивов)
mkdir "%STAGE%\RouteDL\bin"
copy /y "%SRC%bin\ciadpi.exe" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%bin\ffmpeg.exe" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%bin\ffprobe.exe" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%bin\deno.exe" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%bin\xray.exe" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%bin\xray_no_window.cmd" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%bin\README.md" "%STAGE%\RouteDL\bin\" >nul
copy /y "%SRC%bin\LICENSE*" "%STAGE%\RouteDL\bin\" >nul

rem Остальные файлы
copy /y "%SRC%requirements.txt" "%STAGE%\RouteDL\" >nul
copy /y "%SRC%routedl.ico" "%STAGE%\RouteDL\" >nul
copy /y "%SRC%routedl.png" "%STAGE%\RouteDL\" >nul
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
