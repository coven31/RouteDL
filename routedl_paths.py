"""Пути приложения. Код и данные в установленной версии живут раздельно."""
import os
import sys

APP_NAME = "RouteDL"


def get_base_dir():
    """Директория с исполняемыми скриптами (рядом с routedl_gui.py)."""
    return os.path.dirname(os.path.abspath(__file__))


def get_data_dir():
    """Явный выбор каталога полезен для тестов и независимых профилей."""
    override = os.environ.get("ROUTEDL_DATA_DIR")
    if override:
        return os.path.abspath(override)
    base = get_base_dir()
    if os.path.isfile(os.path.join(base, "portable.flag")):
        return base
    # Старые установщики не ставили installed.flag. Проверяем границу каталога,
    # чтобы «D:\My Program Files Backup» не менял режим исходной копии.
    roots = (os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"))
    installed = os.path.isfile(os.path.join(base, "installed.flag")) or any(
        p and os.path.normcase(base).startswith(os.path.normcase(os.path.join(p, ""))) for p in roots
    )
    if installed and os.environ.get("LOCALAPPDATA"):
        return os.path.join(os.environ["LOCALAPPDATA"], APP_NAME)
    return base


def ensure_data_dir():
    """Создаёт директорию данных, если её нет."""
    d = get_data_dir()
    os.makedirs(d, exist_ok=True)
    return d


def data_path(*parts):
    """Путь к файлу в директории данных."""
    return os.path.join(get_data_dir(), *parts)


def engines_dir():
    """Каталог обновлённых движков (кнопка «Обновить движки»): в data dir, писать можно без админа."""
    return os.path.join(get_data_dir(), "engines")


def apply_engines_path():
    """Встроенный Python с ._pth игнорирует PYTHONPATH. Выполнять и в дочернем процессе."""
    d = engines_dir()
    if os.path.isdir(d) and d not in sys.path:
        sys.path.insert(0, d)
