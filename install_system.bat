@echo off
chcp 65001 >nul
rem RouteDL Installer (bat version)
rem Устанавливает RouteDL в Program Files, данные — в %LOCALAPPDATA%\RouteDL

set "SRC=%~dp0"
set "INSTALL=%ProgramFiles%\RouteDL"
set "DATA=%LOCALAPPDATA%\RouteDL"

echo Installing RouteDL to %INSTALL%...
echo Data will be stored in %DATA%
echo.

rem Копируем исходники
if not exist "%INSTALL%" mkdir "%INSTALL%"
xcopy /s /i /e /y /q "%SRC%*.py" "%INSTALL%\" >nul
xcopy /s /i /e /y /q "%SRC%tests\" "%INSTALL%\tests\" >nul
xcopy /s /i /e /y /q "%SRC%bin\" "%INSTALL%\bin\" >nul
copy /y "%SRC%requirements.txt" "%INSTALL%\" >nul
copy /y "%SRC%routedl.ico" "%INSTALL%\" >nul
copy /y "%SRC%RouteDL.bat" "%INSTALL%\" >nul
copy /y "%SRC%install.bat" "%INSTALL%\" >nul
copy /y "%SRC%README.md" "%INSTALL%\" >nul
copy /y "%SRC%LICENSE" "%INSTALL%\" >nul

rem Создаём data dir
-if not exist "%DATA%" mkdir "%DATA%"

rem Ярлыки
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%USERPROFILE%\Desktop\RouteDL.lnk'); $s.TargetPath = '%INSTALL%\RouteDL.bat'; $s.IconLocation = '%INSTALL%\routedl.ico'; $s.Save()"

rem Deinstall entry
reg add "HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL" /v DisplayName /t REG_SZ /d "RouteDL" /f >nul
reg add "HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL" /v UninstallString /t REG_SZ /d "%INSTALL%\uninstall.bat" /f >nul

rem Deinstall script
> "%INSTALL%\uninstall.bat" echo @echo off
>> "%INSTALL%\uninstall.bat" echo rmdir /s /q "%INSTALL%"
>> "%INSTALL%\uninstall.bat" echo reg delete "HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL" /f
>> "%INSTALL%\uninstall.bat" echo del "%USERPROFILE%\Desktop\RouteDL.lnk"

echo.
echo RouteDL installed successfully!
echo Run install.bat in %INSTALL% to set up Python and dependencies.
pause
