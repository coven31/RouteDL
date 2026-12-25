; RouteDL Installer (NSIS)
; Компиляция: makensis installer.nsi
; Результат: RouteDL-Setup.exe

!define APP_NAME "RouteDL"
!define APP_VERSION "0.2.0"
!define APP_PUBLISHER "RouteDL"
!define APP_EXE "routedl_gui.py"
!define INSTALL_DIR "$PROGRAMFILES64\RouteDL"

Name "${APP_NAME}"
OutFile "RouteDL-Setup.exe"
InstallDir "${INSTALL_DIR}"
RequestExecutionLevel admin

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section "Install" SEC_MAIN
    SetOutPath "${INSTALL_DIR}"
    ; Копировать исходники приложения (исключаем runtime, bin, данные)
    File /r /x runtime /x bin /x downloads /x cache /x "*.json" /x "*.jsonl" /x "__pycache__" /x "*.pyc" "..\*.py"
    File /r /x runtime /x bin /x downloads /x cache /x "__pycache__" "..\bin"
    File /r /x __pycache__ "..\tests"
    File "..\requirements.txt"
    File "..\routedl.ico"
    File "..\RouteDL.bat"
    File "..\install.bat"
    
    ; Python portable + зависимости
    SetOutPath "$INSTDIR\runtime"
    ; runtime скачивается install.bat при первом запуске
    
    ; Ярлыки
    CreateShortcut "$DESKTOP\RouteDL.lnk" "$INSTDIR\RouteDL.bat" "" "$INSTDIR\routedl.ico" 0
    CreateDirectory "$SMPROGRAMS\RouteDL"
    CreateShortcut "$SMPROGRAMS\RouteDL\RouteDL.lnk" "$INSTDIR\RouteDL.bat" "" "$INSTDIR\routedl.ico" 0
    CreateShortcut "$SMPROGRAMS\RouteDL\Удалить RouteDL.lnk" "$INSTDIR\Uninstall.exe" "" "$INSTDIR\routedl.ico" 0
    
    ; Deinstall
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL" "DisplayName" "${APP_NAME}"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL" "DisplayVersion" "${APP_VERSION}"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL" "UninstallString" "$INSTDIR\Uninstall.exe"
SectionEnd

Section "Uninstall"
    Delete "$DESKTOP\RouteDL.lnk"
    Delete "$SMPROGRAMS\RouteDL\RouteDL.lnk"
    Delete "$SMPROGRAMS\RouteDL\Удалить RouteDL.lnk"
    RMDir "$SMPROGRAMS\RouteDL"
    ; Данные в %LOCALAPPDATA% не удаляем (пользовательские файлы)
    RMDir /r "$INSTDIR"
    DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL"
SectionEnd
