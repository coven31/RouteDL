# Общие для установки и сборки проверенные архивы и файлы Windows x64.
$RouteArchives = @(
    @{
        Name = 'xray'
        Uri = 'https://github.com/XTLS/Xray-core/releases/download/v26.10.21/Xray-windows-64.zip'
        SHA256 = 'FC58C39EE2F2717B4C54D28D374362389E5319B20AE44AEA76EA45A5243EC827'
        Files = @{
            'xray.exe' = 'C77A00EB84FB93AE044C2D771A1CABCC033B81E487253FBC35B12DF6879C1E15'
            'wintun.dll' = 'E5DA8447DC2C320EDC0FC52FA01885C103DE8C118481F683643CACC3220DAFCE'
            'LICENSE' = '1F256ECAD192880510E84AD60474EAB7589218784B9A50BC7CEEE34C2B91F1D5'
            'LICENSE-Wintun' = '183ADAC21E7D96C508C8FD34D394B7B6708BC81564AD1BAD61AB66143A008CD2'
            'README.md' = '0D098928CF19C756A8C956C0B5CA736B75F9EAFF0765FD71C26A3DCB413A3DDE'
        }
    },
    @{
        Name = 'byedpi'
        Uri = 'https://github.com/hufrea/byedpi/releases/download/v0.17.3/byedpi-17.3-x86_64-w64.zip'
        SHA256 = '70D2C94147193CB915F9C6EB5144B8D404DACBCFA90BDA2383B6B211AFAFA456'
        Files = @{ 'ciadpi.exe' = 'EB53CEEEB981CC6735AC24BB1E51E725280B86630E80FDF19DDC4EE4A5B54EF4' }
    },
    @{
        Name = 'ffmpeg'
        Uri = 'https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.0.2-essentials_build.zip'
        SHA256 = '60F467265B1E312373DBCD92200C2618A74850F98D3D078E94296BB3FA2047BA'
        Files = @{
            'ffmpeg.exe' = '3256173F3F8BFFD7DF12227C68ADF68025EDB1832273A9530688A7BB1ED8EDEC'
            'ffprobe.exe' = 'F0D36ECBBDD3BCFAC3EFA078C96C7271C2E68B3810595552AC3B7F17E9A65C52'
        }
    },
    @{
        Name = 'deno'
        Uri = 'https://github.com/denoland/deno/releases/download/v2.9.8/deno-x86_64-pc-windows-msvc.zip'
        SHA256 = 'CBA84B26E0DF5AE7F74FC66B86A95B866872A86292EBD84FA1E959927EDD93BF'
        # Официальный ZIP 2.9.8 и подписанная Deno Land Inc. сборка LTS из старого окружения.
        Files = @{ 'deno.exe' = @('924397800533D3EB0ED0C889B20AD70E18B970D93ACD8135BC043F425E528266',
                                   '84BA64A0EEEBDC921CDEA57D5780AF7C1E512BE19F7C024C0C27C3D583BAD502') }
    }
)

function Get-RouteHash([string]$Path) {
    $stream = [IO.File]::OpenRead((Resolve-Path -LiteralPath $Path).ProviderPath)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
    } finally {
        $sha.Dispose()
        $stream.Dispose()
    }
}

function Assert-RouteHash([string]$Path, [string[]]$Expected) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Нет файла: $Path" }
    $actual = Get-RouteHash $Path
    if ($actual -notin $Expected) {
        throw "SHA-256 не совпадает: $Path. Получено $actual, ожидалось $Expected. Проверьте происхождение файла."
    }
}

function Test-RouteBin([string]$Directory) {
    foreach ($archive in $RouteArchives) {
        foreach ($name in $archive.Files.Keys) {
            Assert-RouteHash (Join-Path $Directory $name) $archive.Files[$name]
        }
    }
}

function New-RouteLauncher([string]$Root, [string]$Destination) {
    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $ico = Join-Path $Root 'routedl.ico'
    $cs = Join-Path $Root 'launcher.cs'
    & $csc /nologo /target:winexe /platform:x64 /optimize+ "/out:$Destination" "/win32icon:$ico" /r:System.Windows.Forms.dll /r:System.Drawing.dll $cs
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось собрать RouteDL.exe' }
}

function Set-RouteShortcut([string]$Folder, [string]$Root) {
    $dir = [IO.Path]::GetFullPath($Folder)
    $path = Join-Path $dir 'RouteDL.lnk'
    $exe = [IO.Path]::GetFullPath((Join-Path $Root 'RouteDL.exe'))
    # WScript.Shell переводит пути в системную кодировку. Shell.Application
    # работает с Unicode, но для GetLink файл ярлыка уже должен существовать.
    $new = -not [IO.File]::Exists($path)
    if ($new) { [IO.File]::Open($path, [IO.FileMode]::CreateNew).Dispose() }
    try {
        $shell = New-Object -ComObject Shell.Application
        $link = $shell.NameSpace($dir).ParseName('RouteDL.lnk').GetLink
        $link.Path = $exe
        $link.Arguments = ''  # У прежнего ярлыка pythonw.exe здесь был routedl_gui.py.
        $link.WorkingDirectory = [IO.Path]::GetDirectoryName($exe)
        $link.SetIconLocation($exe, 0)
        $link.Description = 'RouteDL'
        $link.Save()
    } catch {
        if ($new) { [IO.File]::Delete($path) }
        throw
    }
}
