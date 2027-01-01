"""Общее хранилище GUI и CLI. Блокировки нужны только на время изменения данных."""
import json
import os
import tempfile
import time
import threading
from collections import deque
from contextlib import contextmanager

_write_lock = threading.RLock()
_LOCK_TIMEOUT = 2.0
_MAX_RECORD = 1024 * 1024  # повреждённая строка не должна занять всю память при открытии истории


def load_json(path, default):
    """Читает JSON, возвращает default при любой ошибке или неверном типе."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError, RecursionError):
        return default


@contextmanager
def _transaction(path):
    """Не терять чужие изменения между чтением и заменой (окно, --info, загрузка).

    Файл блокировки остаётся на месте: его удаление могло бы разделить ожидающие
    процессы на две независимые группы. ОС снимает блокировку при закрытии файла.
    """
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with _write_lock, open(os.path.join(directory, ".routedl.lock"), "a+b") as lock:
        if os.name == "nt":
            import msvcrt

            def acquire():
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        deadline = time.monotonic() + _LOCK_TIMEOUT
        delay = 0.005
        while True:
            try:
                acquire()
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(delay)
                delay = min(delay * 1.5, 0.05)
        yield


def _replace(path, write, retries=5):
    """Временный файл на том же томе; прежний файл цел при любой ошибке записи."""
    with _write_lock:
        directory = os.path.dirname(os.path.abspath(path))
        tmp = None
        try:
            os.makedirs(directory, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=directory, delete=False, suffix=".tmp"
            ) as f:
                tmp = f.name
                write(f)
                f.flush()
                os.fsync(f.fileno())
            for attempt in range(max(1, retries)):
                try:
                    os.replace(tmp, path)
                    tmp = None
                    return True
                except OSError:
                    if attempt + 1 < retries:
                        time.sleep(0.01 * (attempt + 1))
        except (OSError, ValueError, TypeError, RecursionError):
            return False
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        return False


def save_json(path, data, retries=5):
    return _replace(path, lambda f: json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False), retries)


save_json_atomic = save_json


def update_json(path, changes, remove=()):
    """Изменить только указанные ключи словаря, сохранив остальные."""
    try:
        with _transaction(path):
            current = load_json(path, {})
            updated = current.copy()
            for key in remove:
                updated.pop(key, None)
            updated.update(changes)
            return updated == current or save_json(path, updated)
    except OSError:
        return False


def _reverse_lines(f):
    pos = f.seek(0, os.SEEK_END)
    rest = b""
    skip = False
    while pos:
        size = min(pos, 65536)
        pos -= size
        f.seek(pos)
        parts = f.read(size).split(b"\n")
        if not skip:
            parts[-1] += rest
        else:
            parts[-1] = b""
        if len(parts) > 1:
            skip = False
        rest = parts.pop(0)
        if len(rest) > _MAX_RECORD:
            skip = True
            rest = b""
        yield from reversed(parts)
    if not skip and rest:
        yield rest


def read_records(path, limit, valid=None):
    """Последние корректные записи JSONL в порядке добавления. Читаем с конца."""
    rows = []
    if limit <= 0:
        return rows
    try:
        with open(path, "rb") as f:
            for line in _reverse_lines(f):
                if not line.strip() or len(line) > _MAX_RECORD:
                    continue
                try:
                    record = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(record, dict) and (valid is None or valid(record)):
                    rows.append(record)
                    if len(rows) >= limit:
                        break
    except OSError:
        pass
    return rows[::-1]


def _rotate(path, keep):
    with open(path, encoding="utf-8", errors="replace") as f:
        tail = deque(f, maxlen=keep)
    return _replace(path, lambda out: out.writelines(tail))


def append_record(path, record, *, keep=None, threshold=1024 * 1024):
    """История хранится до ручной очистки, служебный отчёт можно ограничить."""
    try:
        line = json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(line) > _MAX_RECORD:
            return False
        with _transaction(path):
            with open(path, "a+b") as f:
                if f.seek(0, os.SEEK_END):
                    f.seek(-1, os.SEEK_END)
                    if f.read(1) != b"\n":
                        f.write(b"\n")  # после оборванной записи новая должна остаться читаемой
                f.write(line + b"\n")
            if keep and os.path.getsize(path) > threshold:
                _rotate(path, keep)
        return True
    except (OSError, ValueError, TypeError, RecursionError):
        return False
