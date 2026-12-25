"""Атомарное чтение/запись JSON для настроек и очереди RouteDL.

Используется GUI и ядром, чтобы избежать дублирования и повреждения файлов
при аварийном завершении в момент записи.
"""
import json
import os
import tempfile
import time
import threading

_write_lock = threading.Lock()


def load_json(path, default):
    """Читает JSON, возвращает default при любой ошибке или неверном типе."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def save_json(path, data, retries=5):
    """Атомарная запись JSON: временный файл + os.replace с повторными попытками.
    Параллельные процессы не портят файл, но последняя запись wins."""
    with _write_lock:
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            for _ in range(retries):
                try:
                    os.replace(tmp, path)
                    return True
                except OSError:
                    time.sleep(0.1)
        except OSError:
            pass
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def save_json_atomic(path, data):
    """Атомарная запись через NamedTemporaryFile в той же директории.
    Гарантирует, что файл никогда не будет пустым или повреждённым."""
    with _write_lock:
        directory = os.path.dirname(os.path.abspath(path)) or "."
        os.makedirs(directory, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=directory, delete=False, suffix=".tmp"
            ) as f:
                tmp = f.name
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            return True
        except OSError:
            if tmp is not None:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            return False
