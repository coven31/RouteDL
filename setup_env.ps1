# RouteDL: проверка и установка локального окружения без изменения системного Python.
param(
    [switch]$NoShortcuts,
    [switch]$VerifyOnly,
    # При сборке работаем только в новом каталоге с проверенной копией bin.
    [string]$StageDirectory
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Требуется Windows x64.' }
$root = $PSScriptRoot
if ($StageDirectory) {
    $root = (Resolve-Path -LiteralPath $StageDirectory).ProviderPath
    if (Test-Path -LiteralPath (Join-Path $root 'runtime')) { throw 'Для сборки нужен чистый каталог.' }
    $NoShortcuts = $true
}
. (Join-Path $PSScriptRoot 'tools\windows.ps1')
Add-Type -AssemblyName System.IO.Compression.FileSystem
$bin = Join-Path $root 'bin'
$pyDir = Join-Path $root 'runtime\python'
$py = Join-Path $pyDir 'python.exe'
$exe = Join-Path $root 'RouteDL.exe'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('RouteDL-setup-' + [guid]::NewGuid().ToString('N'))

function Get-RouteArchive([string]$Name, [string]$Uri, [string]$Hash) {
    $zip = Join-Path $tmp "$Name.zip"
    $dir = Join-Path $tmp $Name
    Write-Host "Получаю $Name..."
    Invoke-WebRequest -Uri $Uri -OutFile $zip -UseBasicParsing -TimeoutSec 300
    Assert-RouteHash $zip $Hash
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $dir)
    return $dir
}

function Install-RouteBin {
    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    foreach ($archive in $RouteArchives) {
        $missing = @()
        foreach ($name in $archive.Files.Keys) {
            $path = Join-Path $bin $name
            if (Test-Path -LiteralPath $path) {
                Assert-RouteHash $path $archive.Files[$name]
            } else {
                $missing += $name
            }
        }
        if (-not $missing.Count) { continue }
        $dir = Get-RouteArchive $archive.Name $archive.Uri $archive.SHA256
        foreach ($name in $missing) {
            $file = Get-ChildItem -LiteralPath $dir -Recurse -File -Filter $name | Select-Object -First 1
            if (-not $file) { throw "В архиве отсутствует $name" }
            Assert-RouteHash $file.FullName $archive.Files[$name]
            Copy-Item -LiteralPath $file.FullName -Destination (Join-Path $bin $name)
        }
    }
}

function Install-RoutePython {
    if (-not (Test-Path -LiteralPath $py -PathType Leaf)) {
        $dir = Get-RouteArchive 'python' 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip' `
            '52B9775FE08EB7344068FB2EA161482CD78FDCCBBE921603271CD60AAAEC5964'
        New-Item -ItemType Directory -Force -Path $pyDir | Out-Null
        Copy-Item -Path (Join-Path $dir '*') -Destination $pyDir -Recurse -Force
    }
    # Существующий runtime 3.12 оставляем: обе версии используют проверенные колёса из lock-файла.
    $pth = Get-ChildItem -LiteralPath $pyDir -File -Filter 'python*._pth' | Select-Object -First 1
    if ($pth.BaseName -notin 'python312', 'python314') { throw 'Нужен встроенный Python 3.12 или 3.14 x64.' }
    Set-Content -LiteralPath $pth.FullName -Encoding ASCII -Value @(
        "$($pth.BaseName).zip", '.', '..\..', 'Lib\site-packages', 'import site'
    )
    $site = Join-Path $pyDir 'Lib\site-packages'
    if (-not (Test-Path -LiteralPath (Join-Path $site 'pip\__main__.py'))) {
        # Устанавливаем pip из проверенного wheel без исполнения удалённого get-pip.py.
        $dir = Get-RouteArchive 'pip' `
            'https://files.pythonhosted.org/packages/07/25/ee8c38ae72d66b844ce8eb9711ba905dba21ca1a8a0c960057c41cd23337/pip-26.3-py3-none-any.whl' `
            'F3B60B20FFAADD4415ED7957212A38AC63FA4C5FA375BD0F4A797777940FAD13'
        New-Item -ItemType Directory -Force -Path $site | Out-Null
        Copy-Item -Path (Join-Path $dir '*') -Destination $site -Recurse -Force
    }
    & $py -B -X utf8 -m pip --isolated install --disable-pip-version-check --no-input --no-warn-script-location `
        --no-compile --only-binary=:all: --require-hashes -r (Join-Path $PSScriptRoot 'requirements-windows.lock')
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить зависимости Python.' }
}

function Test-RouteRuntime {
    Test-RouteBin $bin
    foreach ($name in 'python.exe', 'pythonw.exe') {
        if (-not (Test-Path -LiteralPath (Join-Path $pyDir $name))) { throw "Нет $name. Запустите install.bat." }
    }
    & $py -B -X utf8 -c 'import sys, PySide6.QtSvg, PySide6.QtWidgets, yt_dlp, gallery_dl, requests, socks, routedl_gui; print(sys.version)'
    if ($LASTEXITCODE -ne 0) { throw 'Не прошла проверка импорта модулей.' }
    & $py -B -m pip --isolated check --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw 'Обнаружены несовместимые пакеты.' }
    Write-Host 'Проверка bin и runtime прошла успешно.'
}

if ($VerifyOnly) {
    Test-RouteRuntime
    return
}
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    Install-RouteBin
    Install-RoutePython
    Test-RouteRuntime
    New-RouteLauncher $PSScriptRoot $exe
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not $NoShortcuts) {
    $ws = New-Object -ComObject WScript.Shell
    foreach ($folder in 'Desktop', 'Programs') {
        $s = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath($folder)) 'RouteDL.lnk'))
        $s.TargetPath = $exe
        $s.WorkingDirectory = $root
        $s.IconLocation = "$exe,0"
        $s.Description = 'RouteDL'
        $s.Save()
    }
}
Write-Host "Готово: $exe"
