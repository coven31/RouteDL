; RouteDL Installer (NSIS, альтернатива installer.iss)
; Основной установщик: Inno Setup (installer.iss), сборка через build_release.ps1.
; Компиляция: makensis installer.nsi (раскладка build\app должна быть готова)
; Результат: release\RouteDL-Setup-NSIS.exe

!define APP_NAME "RouteDL"
!define APP_VERSION "1.0"
!define APP_PUBLISHER "RouteDL"
!define APP_EXE "RouteDL.exe"
!define INSTALL_DIR "$LOCALAPPDATA\Programs\RouteDL-NSIS"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\RouteDL-NSIS"
!include "x64.nsh"
!include "LogicLib.nsh"
!include "WinVer.nsh"
!if ! /FileExists "build\app\installed.flag"
    !error "Run build_release.ps1 to prepare build\app first."
!endif
!if /FileExists "build\app\portable.flag"
    !error "Unexpected portable.flag in build\app."
!endif
Unicode true
Icon "routedl.ico"
UninstallIcon "routedl.ico"

Name "${APP_NAME}"
VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "${APP_NAME}"
VIAddVersionKey "ProductVersion" "${APP_VERSION}"
VIAddVersionKey "FileVersion" "1.0.0.0"
VIAddVersionKey "FileDescription" "RouteDL Setup"
VIAddVersionKey "LegalCopyright" "RouteDL contributors"
!ifdef TestInstall
OutFile "${TestOutput}"
!else
OutFile "release\RouteDL-Setup-NSIS.exe"
InstallDirRegKey HKCU "${UNINSTALL_KEY}" "InstallLocation"
!endif
InstallDir "${INSTALL_DIR}"
RequestExecutionLevel user

Page directory
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Function .onInit
    ${IfNot} ${RunningX64}
    ${OrIfNot} ${AtLeastWin10}
    ${OrIfNot} ${AtLeastBuild} 17763
        MessageBox MB_OK|MB_ICONSTOP "RouteDL requires Windows 10 (1809 or later) or 11, x64."
        Abort
    ${EndIf}
FunctionEnd

Section "Install" SEC_MAIN
    SetOutPath "$INSTDIR"
    ; Самодостаточное приложение: лаунчер, модули, свой Python в runtime, бинарники
    File /r /x __pycache__ /x *.pyc "build\app\*"
    Delete "$INSTDIR\portable.flag"
    WriteUninstaller "$INSTDIR\Uninstall.exe"

!ifndef TestInstall
    ; Отдельные ярлыки: не затираем их у Inno Setup и у рабочей копии.
    CreateShortcut "$DESKTOP\RouteDL (NSIS).lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
    CreateDirectory "$SMPROGRAMS\RouteDL (NSIS)"
    CreateShortcut "$SMPROGRAMS\RouteDL (NSIS)\RouteDL.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
    CreateShortcut "$SMPROGRAMS\RouteDL (NSIS)\Удалить RouteDL.lnk" "$INSTDIR\Uninstall.exe" "" "$INSTDIR\${APP_EXE}" 0

    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME} (NSIS)"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP_PUBLISHER}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
!endif
SectionEnd

Section "Uninstall"
!ifndef TestInstall
    Delete "$DESKTOP\RouteDL (NSIS).lnk"
    Delete "$SMPROGRAMS\RouteDL (NSIS)\RouteDL.lnk"
    Delete "$SMPROGRAMS\RouteDL (NSIS)\Удалить RouteDL.lnk"
    RMDir "$SMPROGRAMS\RouteDL (NSIS)"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
!endif
    ; Только файлы из проверенной раскладки. Не удаляем чужие файлы в выбранном каталоге.
    !include "build\uninstall-files.nsh"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
