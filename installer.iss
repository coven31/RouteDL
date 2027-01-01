; RouteDL Installer (Inno Setup 6)
; Полная сборка релиза: build_release.ps1 (готовит build\app и вызывает ISCC).
; Только установщик: "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
; Программа самодостаточная: свой Python в runtime, системный Python не нужен.

#define AppName "RouteDL"
#define AppVersion "1.0"
#define AppPublisher "RouteDL"
#ifndef Stage
  #define Stage "build\app"
#endif
#if !FileExists(Stage + "\installed.flag") || FileExists(Stage + "\portable.flag")
  #error Run build_release.ps1 to prepare a clean application directory
#endif

[Setup]
; Сохраняем идентификатор ранних установщиков для обновления на месте.
AppId={{ RouteDL-App-GUID
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://github.com/coven31/RouteDL
AppSupportURL=https://github.com/coven31/RouteDL/issues
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableDirPage=auto
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
VersionInfoVersion=1.0.0.0
CloseApplications=yes
RestartApplications=no
OutputDir=release
OutputBaseFilename=RouteDL-Setup
SetupIconFile=routedl.ico
UninstallDisplayIcon={app}\RouteDL.exe
Compression=lzma
SolidCompression=yes
WizardStyle=modern
#ifdef TestInstall
; Изолированная проверка распаковки и удаления без регистрации приложения и ярлыков.
CreateUninstallRegKey=no
UsePreviousAppDir=no
UsePreviousTasks=no
#endif

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Excludes: "__pycache__,*.pyc,*.tmp,.routedl.lock"; Flags: ignoreversion recursesubdirs

[InstallDelete]
; Наследие старых версий (до 1.0 ставились скрипты и требовался системный Python)
Type: files; Name: "{app}\RouteDL.bat"
Type: files; Name: "{app}\install.bat"
Type: files; Name: "{app}\portable.flag"

#ifndef TestInstall
[Icons]
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\RouteDL.exe"; Tasks: desktopicon
Name: "{group}\{#AppName}"; Filename: "{app}\RouteDL.exe"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
#endif
