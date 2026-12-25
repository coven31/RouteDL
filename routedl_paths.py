"""Определение директорий данных RouteDL для установленного и портативного режимов.

Портативный режим: рядом с программой есть файл portable.flag — все данные
хранятся рядом со скриптами (как сейчас).

Установленный режим: программа в Program Files — данные в %LOCALAPPDATA%/RouteDL.
"""
import os

APP_NAME = "RouteDL"


def get_base_dir():
    """Директория с исполняемыми скриптами (рядом с routedl_gui.py)."""
    return os.path.dirname(os.path.abspath(__file__))


def get_data_dir():
    """Директория для пользовательских данных (config, queue, cache, history)."""
    base = get_base_dir()
    # Портативный режим: флаг рядом с программой
    if os.path.exists(os.path.join(base, "portable.flag")):
        return base
    # Установленный режим: в Program Files → %LOCALAPPDATA%\RouteDL
    if "Program Files" in base:
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            return os.path.join(local, APP_NAME)
    # По умолчанию — портативный (рядом со скриптами)
    return base


def ensure_data_dir():
    """Создаёт директорию данных, если её нет."""
    d = get_data_dir()
    os.makedirs(d, exist_ok=True)
    return d


def data_path(*parts):
    """Путь к файлу в директории данных."""
    return os.path.join(get_data_dir(), *parts)
