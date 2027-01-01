"""Подготовка только что установленного Python для сборки в build/release-*/RouteDL."""
import csv
import importlib.metadata
import os
from pathlib import Path
import re
import shutil
import sys


QT_MODULES = {"Core", "Gui", "Widgets", "Network", "Svg"}
PLUGINS = {
    "platforms": {"qwindows", "qoffscreen"},
    "imageformats": {"qgif", "qico", "qjpeg", "qsvg", "qtiff", "qwebp"},
    "iconengines": {"qsvgicon"},
    "styles": {"qmodernwindowsstyle"},
    "tls": {"qschannelbackend", "qcertonlybackend"},
}


def keep_qt(path):
    """Сохраняем зависимости GUI, включая ресурсы шрифтов и динамические библиотеки MSVC."""
    if path.parts[0] == "plugins":
        return len(path.parts) == 3 and path.stem in PLUGINS.get(path.parts[1], ())
    if path.parts[0] == "translations":
        return path.name in ("qtbase_ru.qm", "qtbase_en.qm")
    if path.parts[0] == "support":
        return True
    if len(path.parts) != 1:
        return False
    if path.suffix == ".pyd":
        return path.stem.removeprefix("Qt") in QT_MODULES
    if path.name.startswith("Qt6"):
        return path.stem[3:] in QT_MODULES
    return (path.suffix == ".py" or path.name == "pyside6.abi3.dll"
            or path.suffix == ".dll" and path.name.startswith(("msvcp", "vcruntime", "concrt")))


def packages(app, site):
    lock = (app / "requirements-windows.lock").read_text(encoding="utf-8")
    expected = dict(re.findall(r"^([\w-]+)(?:\[.*?\])?==(\S+)", lock, re.M))
    expected["pip"] = "26.3"
    actual = {re.sub(r"[-_.]+", "-", d.name).lower(): d.version
              for d in importlib.metadata.distributions(path=[str(site)])}
    if actual != expected:
        raise RuntimeError(f"Unexpected distributions: {actual.items() ^ expected.items()}")


def trim_records(site, removed):
    """Исключаем только файлы, удалённые на этапе упаковки. Хеши оставшихся файлов сохраняем."""
    for record in site.glob("*.dist-info/RECORD"):
        with record.open(encoding="utf-8", newline="") as src:
            rows = list(csv.reader(src))
        # Утилиты pip записаны как ../../Scripts/*.exe относительно site-packages.
        keep = [row for row in rows if Path(os.path.abspath(site / row[0])) not in removed]
        if len(keep) != len(rows):
            with record.open("w", encoding="utf-8", newline="") as dst:
                csv.writer(dst).writerows(keep)


def uninstall_script(app):
    """NSIS удаляет только файлы поставки, пустые папки — от вложенных к корню."""
    lines = []
    for folder, dirs, files in os.walk(app, topdown=False):
        relative = Path(folder).relative_to(app)
        for name in sorted(files):
            path = str(relative / name).replace("$", "$$")
            lines.append(f'Delete "$INSTDIR\\{path}"')
        if relative.parts:
            path = str(relative).replace("$", "$$")
            lines.append(f'RMDir "$INSTDIR\\{path}"')
    lines.append('Delete "$INSTDIR\\installed.flag"')
    (app.parent / "uninstall-files.nsh").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def main(app):
    runtime = app / "runtime/python"
    if (Path(sys.executable).resolve().parent != runtime or app.name != "RouteDL"
            or not app.parent.name.startswith("release-") or app.parent.parent.name != "build"):
        raise SystemExit("Run from build_release.ps1 in a fresh staging directory.")
    site = runtime / "Lib/site-packages"
    packages(app, site)
    qt = site / "PySide6"
    original = {p: p.stat().st_size for p in app.rglob("*") if p.is_file()}
    for path in qt.rglob("*"):
        if path.is_file() and not keep_qt(path.relative_to(qt)):
            path.unlink()
    for subdir in ("Scripts", "share", "Lib/site-packages/shiboken6/include", "Lib/site-packages/shiboken6/lib"):
        path = runtime / subdir
        if path.is_dir():
            shutil.rmtree(path)
    for path in (site / "shiboken6").glob("*"):
        if path.suffix in (".lib", ".pyi"):
            path.unlink()
    for path in app.rglob("__pycache__"):
        shutil.rmtree(path)
    for folder, _, _ in os.walk(qt, topdown=False):
        if not any(Path(folder).iterdir()):
            Path(folder).rmdir()
    trim_records(site, {p for p in original if not p.exists()})
    before = sum(original.values())
    after = sum(p.stat().st_size for p in app.rglob("*") if p.is_file())
    print(f"RouteDL: {after / 2**20:.1f} MiB ({(before - after) / 2**20:.1f} MiB removed)")
    for file in ("platforms/qwindows.dll", "platforms/qoffscreen.dll", "imageformats/qico.dll",
                 "imageformats/qjpeg.dll", "imageformats/qwebp.dll"):
        if not (qt / "plugins" / file).is_file():
            raise RuntimeError(f"Missing Qt plugin: {file}")
    uninstall_script(app)


if __name__ == "__main__":
    # Встроенный Python с ._pth не добавляет каталог скрипта в sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_release import verify_package_records

    root = Path(sys.argv[1]).resolve()
    main(root)
    verify_package_records(root / "runtime/python/Lib/site-packages")
