"""Потоковый разбор вывода загрузчиков и контроль таймаутов без зависимости от Qt."""
import os
import re
import threading
import time
from collections import deque

# yt-dlp: «HTTP Error 404»; gallery-dl: «HttpError: 404» или «404 Not Found».
NOT_FOUND = r"\b(?:HTTP\s*Error:?\s*(?:404|410)|404 Not Found|410 Gone)\b"
RATE_LIMIT = r"\b(?:HTTP\s*Error:?\s*429|Too Many Requests)\b"
HTTP_STOP_RE = re.compile(f"{NOT_FOUND}|{RATE_LIMIT}", re.I)
PERCENT = re.compile(r"^\[download\]\s+(\d+(?:\.\d+)?)%")
_DETAILS = re.compile(
    r"\s+of\s+~?\s*([\d.]+\s*\w+)\s+at\s+([\d.]+\s*\w+/s)(?:\s+ETA\s+(\d+(?::\d+){1,2}))?"
)


def is_error_line(line):
    """У gallery-dl статус HTTP иногда указан лишь в предупреждении перед ошибкой."""
    return ("ERROR" in line or "][error]" in line.lower() or "Got error" in line
            or line.startswith("[downloader.http][warning]") and HTTP_STOP_RE.search(line) is not None)


def progress_fields(line):
    match = PERCENT.match(line)
    if not match:
        return None
    pct = float(match[1])
    if not 0 <= pct <= 100:
        return None
    details = _DETAILS.match(line, match.end())
    total, speed, eta = details.groups() if details else (None, None, None)
    return dict(percent=pct, total=total, speed=speed, eta=eta)


class OutputTail:
    """В памяти нужны только последние сообщения и ошибки, а не все проценты за часы."""

    def __init__(self, budget=512 * 1024):
        self.budget = budget
        self.lines = deque()
        self.size = 0
        self.errors = deque(maxlen=32)
        self.after_error = False

    def append(self, line):
        if self.after_error or is_error_line(line):
            self.errors.append(line[:4096])
        self.after_error = line.strip() == "ERROR:"
        line = line[-self.budget:]
        self.lines.append(line)
        self.size += len(line)
        while self.size > self.budget:
            self.size -= len(self.lines.popleft())

    def text(self):
        tail = "".join(self.lines)
        return "".join(line for line in self.errors if line not in tail) + tail


class EventCounter:
    """Читаем только новые *полные* строки журнала gallery-dl. Файл может ещё не существовать."""

    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.count = 0

    def read(self):
        try:
            with open(self.path, "rb") as f:
                if f.seek(0, os.SEEK_END) < self.offset:
                    self.offset = self.count = 0
                f.seek(self.offset)
                for line in f:
                    if not line.endswith(b"\n"):
                        break
                    if line.startswith((b"A|", b"S|")):
                        self.count += 1
                    self.offset += len(line)
        except OSError:
            pass
        return self.count


class Watchdog:
    """Останавливается вместе с процессом: после выхода таймер уже не может вызвать kill."""

    def __init__(self, proc, kill, *, first, stall, post_stall, events=None, interval=2):
        self.proc, self.kill = proc, kill
        self.first, self.stall, self.post_stall = first, stall, post_stall
        self.counter = EventCounter(events) if events else None
        self.interval = interval
        self.post = self.seen = False
        self.last = time.monotonic()
        self.timed_out = None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._watch, daemon=True, name="RouteDL-watchdog")

    def touch(self, progress):
        self.last = time.monotonic()
        if progress:
            self.seen = True

    def _watch(self):
        while not self.stop.wait(self.interval):
            if self.proc.poll() is not None:
                return
            if self.counter and self.counter.count < self.counter.read():
                self.touch(True)
            limit = self.post_stall if self.post else (self.stall if self.seen or not self.first else self.first)
            if time.monotonic() - self.last > limit and not self.stop.is_set() and self.proc.poll() is None:
                self.timed_out = limit
                self.kill(self.proc)
                return

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stop.set()
        self.thread.join()
        if exc_type is not None and self.proc.poll() is None:
            self.kill(self.proc)
