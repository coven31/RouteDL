"""Запуск движков одинаково в системном и во встроенном Python.

Дистрибутив python-embed с ._pth игнорирует PYTHONPATH. При наличии обновлений
нужно явно добавить каталог перед запуском модуля в каждом новом процессе.
"""
import os
import runpy
import shutil
import subprocess
import sys
import tempfile

from routedl_paths import engines_dir, ensure_data_dir

_OPTIONS = {
    "yt_dlp": ["--ignore-config", "--no-plugin-dirs", "--no-colors"],
    "gallery_dl": ["--config-ignore", "--cache-file", ":memory:", "--option", "extractor.proxy-env=false"],
}
_SCRIPT = os.path.abspath(__file__)


def engine_command(module, directory=None):
    """Не загружаем настройки, авторизацию или параметры вывода из других установок."""
    opts = _OPTIONS[module]
    directory = directory or engines_dir()
    cmd = [sys.executable, "-B", "-X", "utf8"]
    if os.path.isdir(directory):
        cmd += [_SCRIPT, "--run", directory, module]
    else:
        cmd += ["-m", module]
    return cmd + opts


def install_update():
    """Установить в чистый каталог, проверить обе команды и только потом переключить."""
    work = tempfile.mkdtemp(prefix="engines-", dir=ensure_data_dir())
    fresh = os.path.join(work, "new")
    previous = os.path.join(work, "previous")
    target = engines_dir()
    switched = False
    try:
        subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "pip", "--isolated", "install", "--no-input",
             "--disable-pip-version-check", "--no-compile", "--only-binary=:all:", "--no-warn-script-location",
             "--target", fresh,
             "yt-dlp[default]", "yt-dlp-ejs", "gallery-dl"], check=True, timeout=600,
        )
        for module in _OPTIONS:
            if not os.path.isfile(os.path.join(fresh, module, "__main__.py")):
                raise OSError(f"{module} missing from update")
            subprocess.run(engine_command(module, fresh) + ["--version"], check=True, timeout=30)
        if os.path.isdir(target):
            os.replace(target, previous)
        try:
            os.replace(fresh, target)
            switched = True
        except OSError:
            if os.path.isdir(previous):
                os.replace(previous, target)
            raise
    finally:
        # При ошибке отката оставляем предыдущую установку для восстановления.
        if switched or not os.path.exists(previous):
            shutil.rmtree(work, ignore_errors=True)


def main(argv):
    if argv == ["--update"]:
        try:
            install_update()
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Engine update failed: {exc}", file=sys.stderr)
            return 1
        return 0
    if len(argv) < 3 or argv[0] != "--run" or argv[2] not in _OPTIONS:
        return 2
    sys.path.insert(0, argv[1])
    sys.argv = argv[2:]
    runpy.run_module(argv[2], run_name="__main__", alter_sys=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
