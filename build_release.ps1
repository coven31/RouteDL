# RouteDL 1.0, Windows x64. Запуск из любого каталога:
# powershell -NoProfile -ExecutionPolicy Bypass -File build_release.ps1 [-PortableOnly]
param(
    [switch]$PortableOnly,
    [string]$OutputDir = (Join-Path $PSScriptRoot 'release')
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = $PSScriptRoot
. (Join-Path $root 'tools\windows.ps1')
Add-Type -AssemblyName System.IO.Compression.FileSystem

if (-not $PortableOnly) {
    $iscc = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $iscc) { throw 'Нужен Inno Setup 6 (winget install JRSoftware.InnoSetup) или -PortableOnly.' }
}

# Пакуем только модули приложения. Локальные копии, вспомогательные скрипты,
# профиль пользователя и посторонние пакеты из рабочего Python сюда не попадают.
$modules = @(
    'art', 'cli', 'config', 'dialogs', 'engine', 'gact', 'ggrid', 'ghead', 'gname', 'groute', 'gsel',
    'gthumb', 'gthumbmgr', 'gtile', 'gui', 'gurl', 'i18n', 'icon', 'jobs', 'names', 'paths', 'qprocess',
    'report', 'sel', 'sig', 'storage', 'stream', 'theme', 'thumbs', 'widgets'
)
$files = @('probe_nodes.py', 'routedl.ico', 'routedl.png', 'README.md', 'README.en.md',
           'LICENSE', 'THIRD_PARTY.md', 'requirements-windows.lock')
$build = Join-Path $root 'build'
$work = Join-Path $build ('release-' + [guid]::NewGuid().ToString('N').Substring(0, 10))
$app = Join-Path $work 'RouteDL'
$bin = Join-Path $app 'bin'
$py = Join-Path $app 'runtime\python\python.exe'
$zip = Join-Path $work 'RouteDL-Portable.zip'
New-Item -ItemType Directory -Path $bin -Force | Out-Null
try {
    foreach ($module in $modules) { $files += "routedl_$module.py" }
    foreach ($name in $files) { Copy-Item -LiteralPath (Join-Path $root $name) -Destination $app }
    $docs = Join-Path $app 'docs'
    New-Item -ItemType Directory -Path $docs | Out-Null
    $docFiles = @('guide.md', 'guide.en.md', 'cli.md', 'cli.en.md', 'build.md', 'build.en.md', 'portable.svg')
    foreach ($lang in 'ru', 'en') {
        $docFiles += @("download-$lang.svg", "demo-$lang.gif", "smartscreen-$lang.png",
                       "home-$lang.png", "light-$lang.png", "queue-$lang.png", "gallery-$lang.png")
    }
    foreach ($name in $docFiles) {
        Copy-Item -LiteralPath (Join-Path $root "docs\$name") -Destination $docs
    }

    foreach ($archive in $RouteArchives) {
        foreach ($name in $archive.Files.Keys) {
            $source = Join-Path $root "bin\$name"
            if (Test-Path -LiteralPath $source -PathType Leaf) {
                Assert-RouteHash $source $archive.Files[$name]
                Copy-Item -LiteralPath $source -Destination $bin
            }
        }
    }
    # В новом каталоге установщик восстановит недостающие bin и соберёт
    # независимый runtime по тем же хэшам, что при чистой установке.
    & (Join-Path $root 'setup_env.ps1') -StageDirectory $app -NoShortcuts
    & $py -B -X utf8 (Join-Path $root 'tools\pack_runtime.py') $app
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось подготовить runtime.' }
    & $py -B -X utf8 (Join-Path $root 'tools\smoke_media.py') $app
    if ($LASTEXITCODE -ne 0) { throw 'Сквозная проверка не пройдена. Сборка остановлена.' }

    Write-Host '== RouteDL-Portable.zip =='
    $flag = Join-Path $app 'portable.flag'
    New-Item -ItemType File -Path $flag | Out-Null
    [IO.Compression.ZipFile]::CreateFromDirectory($app, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
    Rename-Item -LiteralPath $flag -NewName 'installed.flag'
    $artifacts = @('RouteDL-Portable.zip')
    if (-not $PortableOnly) {
        Write-Host '== RouteDL-Setup.exe =='
        & $iscc /Q "/O$work" "/DStage=$app" (Join-Path $root 'installer.iss')
        if ($LASTEXITCODE -ne 0) { throw "ISCC: код $LASTEXITCODE" }
        $artifacts += 'RouteDL-Setup.exe'
    }
    $sums = foreach ($name in $artifacts) {
        $file = Join-Path $work $name
        $sum = (Get-RouteHash $file).ToLowerInvariant()
        Write-Host "$name ($([math]::Round((Get-Item -LiteralPath $file).Length / 1MB, 1)) MiB): $sum"
        "$sum  $name"
    }
    $manifest = if ($PortableOnly) { 'RouteDL-Portable.zip.sha256' } else { 'SHA256SUMS.txt' }
    Set-Content -LiteralPath (Join-Path $work $manifest) -Value $sums -Encoding ASCII
    & (Join-Path $root 'tools\publish_release.ps1') -Work $work -OutputDir $OutputDir -Files ($artifacts + $manifest)
    Write-Host "Готово: $OutputDir"
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
