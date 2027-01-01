"""R3a: модель выбора файлов галереи (чистая логика, без Qt; тесты tests/test_gsel.py).

Источник данных это только ответ `--info` (поля items, sig, granularity, count, truncated).
Режим «all» (нет items или подписи, список обрезан лимитом): выбора нет, ядро качает всю галерею."""
import json
import re

import routedl_sel as sel
import routedl_sig as sg

PROGRESS_PREFIX = "[RouteDL-PROGRESS] "
RESULT_PREFIX = "[RouteDL-RESULT] "
HINT_ZERO = "Выберите хотя бы один файл"
HINT_TRUNC = "Индивидуальный выбор недоступен из-за ограничения списка: загрузка охватит всю галерею"
HINT_ALL = "Выбор отдельных файлов для этой галереи недоступен: загрузка охватит всю галерею"


def name_warning(warnings):
    """Показываем только известное предупреждение о совпадениях во всей галерее."""
    if isinstance(warnings, list):
        for value in warnings:
            match = isinstance(value, str) and re.fullmatch(r"names_collide:([1-9][0-9]{0,9})", value)
            if match:
                return f"В галерее совпадают имена. Возможное число пропущенных файлов: {match[1]}."
    return ""


def files_word(n):
    """«1 файл», «2 файла», «5 файлов», «11 файлов», «21 файл»."""
    if n % 100 in range(11, 15):
        w = "файлов"
    else:
        w = {1: "файл", 2: "файла", 3: "файла", 4: "файла"}.get(n % 10, "файлов")
    return f"{n} {w}"


class GallerySel:
    def __init__(self, count, items, sig, truncated):
        self.count = count or 0
        self.items = list(items) if items else []
        self.sig = sig
        self.truncated = bool(truncated)
        self._on = set(range(len(self.items))) if self.selectable else set()

    @classmethod
    def from_info(cls, d):
        if not isinstance(d, dict) or d.get("tool") != "gallery":
            raise ValueError("не сведения о галерее")
        items, sig, count = d.get("items"), d.get("sig"), d.get("count")
        if count is not None and (type(count) is not int or not 0 <= count < 2 ** 31):
            raise ValueError("некорректное число файлов")
        ok = (not d.get("truncated") and d.get("granularity") == "file" and isinstance(items, list) and items
              and len(items) <= sel.MAX_ITEMS and all(isinstance(item, str) for item in items)
              and sg.valid_sig(sig) and (count is None or len(items) == count))
        return cls(count or (len(items) if ok else 0), items if ok else None, sig if ok else None, d.get("truncated"))

    @property
    def selectable(self):
        return bool(self.items) and self.sig is not None

    @property
    def total(self):
        return len(self.items) if self.selectable else self.count

    @property
    def n_selected(self):
        return len(self._on)

    def is_selected(self, i):
        return i in self._on

    def selected(self):
        return sorted(self._on)

    def toggle(self, i):
        if not self.selectable or not 0 <= i < len(self.items):
            return
        self._on ^= {i}

    def select_all(self):
        if self.selectable:
            self._on = set(range(len(self.items)))

    def clear(self):
        if self.selectable:
            self._on = set()

    def invert(self):
        """9.11: инвертировать выбор отдельных файлов."""
        if self.selectable:
            self._on = set(range(len(self.items))) - self._on

    def counter_text(self):
        if self.selectable:
            return f"Выбрано {self.n_selected} из {self.total}"
        return f"Вся галерея: {files_word(self.count)}" if self.count else "Вся галерея"

    def button_enabled(self):
        return not self.selectable or self.n_selected > 0

    def button_text(self):
        n = self.n_selected if self.selectable else self.count
        return f"Скачать {files_word(n)}" if n else "Скачать"

    def hint(self):
        if not self.selectable:
            return HINT_TRUNC if self.truncated else HINT_ALL
        return "" if self.n_selected else HINT_ZERO

    def cli_args(self):
        """Аргументы ядра. Подпись шлётся и при выборе всех файлов: защита от изменения галереи работает всегда."""
        if not self.selectable:
            return []
        if not self.n_selected:
            raise ValueError("ничего не выбрано")
        return ["--select", sel.compress_ranges(i + 1 for i in self._on), "--expect-sig", self.sig]


def _json_after(line, prefix):
    if not isinstance(line, str) or not line.startswith(prefix):
        return None
    try:
        d = json.loads(line[len(prefix):])
    except (ValueError, RecursionError):
        return None
    return d if isinstance(d, dict) else None


def _num(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def parse_progress(line):
    """(done, of|None) или None."""
    d = _json_after(line, PROGRESS_PREFIX)
    if d is None or not _num(d.get("done")) or not (d.get("of") is None or _num(d.get("of"))):
        return None
    return d["done"], d.get("of")


def progress_text(done, of):
    return f"Получено сведений о файлах: {done}" + (f" из {of}" if of else "")


def progress_pct(done, of):
    return min(100, done * 100 // of) if of else None


def parse_result(line):
    return _json_after(line, RESULT_PREFIX)


def result_text(r):
    saved = r.get("saved") or 0
    head = f"Сохранено {saved}" + (f" из {r['selected']}" if r.get("selected") else "")
    parts = [f"{label}: {r[k]}" for k, label in (("skipped_existing", "уже были"), ("skipped_collision", "совпали имена"),
                                                  ("failed", "не удалось"), ("unconfirmed", "не подтверждено"))
             if r.get(k)]
    return "; ".join([head] + parts)
