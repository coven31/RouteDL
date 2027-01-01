# Заменяем раскладку, архивы и контрольные суммы только после успешной сборки.
param(
    [Parameter(Mandatory)][string]$Work,
    [Parameter(Mandatory)][string]$OutputDir,
    [Parameter(Mandatory)][string[]]$Files
)
$ErrorActionPreference = 'Stop'
# TEMP может содержать короткое имя (например, RUNNER~1). Get-ChildItem
# возвращает длинные имена: для проверки вложенности и относительных путей
# обе стороны должны использовать одинаковые имена каталогов.
$work = (Get-Item -LiteralPath $Work -Force).FullName
$build = Split-Path -Parent $work
$stage = Join-Path $work 'RouteDL'
$app = Join-Path $build 'app'
$out = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDir))
foreach ($dir in $app, $work) {
    if (($out + '\').StartsWith($dir + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Выберите папку выпуска за пределами $dir."
    }
}
if (-not [IO.File]::Exists("$stage\installed.flag") -or -not [IO.File]::Exists("$stage\RouteDL.exe")) {
    throw "Неполная сборка в $stage."
}

function Move-RouteItem($from, $to) {
    # В отличие от Move-Item, не вкладываем файлы в случайно существующую папку.
    if ([IO.Directory]::Exists($from)) { [IO.Directory]::Move($from, $to) }
    else { [IO.File]::Move($from, $to) }
}

$id = [guid]::NewGuid().ToString('N').Substring(0, 10)
$lock = [IO.FileStream]::new("$build\.publish.lock", [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite,
    [IO.FileShare]::None, 4096, [IO.FileOptions]::DeleteOnClose)
try {
    $keepApp = $false
    if (Test-Path -LiteralPath $app) {
        if (-not [IO.File]::Exists("$app\RouteDL.exe") -or
            ((Get-Item -LiteralPath $app -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "В $app неизвестные файлы. Сохраните их и уберите каталог перед сборкой."
        }
        # У старых сборок данные могли лежать рядом с программой. При любом
        # дополнительном файле оставляем прежнюю папку целиком.
        $extra = Get-ChildItem -LiteralPath $app -Recurse -Force | Where-Object {
            ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            (-not $_.PSIsContainer -and -not [IO.File]::Exists($stage + $_.FullName.Substring($app.Length)))
        } | Select-Object -First 1
        $keepApp = $null -ne $extra
    }
    [IO.Directory]::CreateDirectory($out) | Out-Null
    $plan = @(
        @{ Src = $stage; Dest = $app; Keep = $keepApp }
        @{ Src = "$work\uninstall-files.nsh"; Dest = "$build\uninstall-files.nsh" }
    )
    foreach ($name in $Files) {
        if ($name -notin 'RouteDL-Portable.zip', 'RouteDL-Setup.exe', 'SHA256SUMS.txt', 'RouteDL-Portable.zip.sha256') {
            throw "Неизвестный файл выпуска: $name"
        }
        $plan += @{ Src = "$work\$name"; Dest = Join-Path $out $name }
    }
    foreach ($item in $plan) {
        if ($item.Dest -ne $app -and
            (-not [IO.File]::Exists($item.Src) -or [IO.Directory]::Exists($item.Dest))) {
            throw "Не удалось подготовить файл выпуска: $($item.Dest)"
        }
    }
    $undo = [Collections.Stack]::new()
    try {
        foreach ($item in $plan) {
            if (Test-Path -LiteralPath $item.Dest) {
                $item.Backup = "$($item.Dest).previous-$id"
                Move-RouteItem $item.Dest $item.Backup
                $undo.Push(@{ From = $item.Backup; To = $item.Dest })
            }
            Move-RouteItem $item.Src $item.Dest
            $undo.Push(@{ From = $item.Dest; To = $item.Src })
        }
    } catch {
        foreach ($move in $undo) {
            try { Move-RouteItem $move.From $move.To }
            catch { Write-Warning "Не удалось вернуть $($move.From) в $($move.To): $_" }
        }
        throw
    }
    foreach ($item in $plan) {
        if (-not $item.Backup) { continue }
        if ($item.Keep) { Write-Warning "Прежняя сборка с дополнительными файлами сохранена в $($item.Backup)" }
        else { Remove-Item -LiteralPath $item.Backup -Recurse -Force -ErrorAction Continue }
    }
} finally {
    $lock.Dispose()
}
