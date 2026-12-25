; RouteDL Installer (Inno Setup)
; Компиляция: "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss

#define AppName "RouteDL"
#define AppVersion "0.2.0"
#define AppPublisher "RouteDL"

[Setup]
AppId={{ RouteDL-App-GUID
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=release
OutputBaseFilename=RouteDL-Setup
SetupIconFile=routedl.ico
Compression=lzma
SolidCompression=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
; Исходники приложения (только .py, исключая служебные скрипты)
Source: "*.py"; DestDir: "{app}"; Flags: ignoreversion; Excludes: "diag_*.py,patch*.py,apply_patch*.py"
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "routedl.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "routedl.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "RouteDL.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "install.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
; Бинарники
Source: "bin\ciadpi.exe"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "bin\ffmpeg.exe"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "bin\ffprobe.exe"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "bin\deno.exe"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "bin\xray.exe"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "bin\xray_no_window.cmd"; DestDir: "{app}\bin"; Flags: ignoreversion
Source: "bin\README.md"; DestDir: "{app}\bin"; Flags: ignoreversion
; Тесты
Source: "tests\*.py"; DestDir: "{app}\tests"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\RouteDL.bat"; IconFilename: "{app}\routedl.ico"
Name: "{autoprograms}\{#AppName}\{#AppName}"; Filename: "{app}\RouteDL.bat"; IconFilename: "{app}\routedl.ico"
Name: "{autoprograms}\{#AppName}\Uninstall"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\install.bat"; Description: "Setup Python and dependencies"; Flags: postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  DataDir: String;
begin
  if CurStep = ssPostInstall then
  begin
    DataDir := ExpandConstant('{userappdata}\RouteDL');
    if not DirExists(DataDir) then
      CreateDir(DataDir);
  end;
end;
