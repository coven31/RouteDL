"""Подписи плиток галереи (этап A редизайна): чистые функции без Qt и без сети, тесты tests/test_gname.py.

Имя берётся только из текста адреса (последний сегмент пути), ядро и формат `--info` не затрагиваются."""
import posixpath
import re
from urllib.parse import unquote, urlsplit

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_SEP = re.compile(r"[\\/]")
DEFAULT_FALLBACK = "Изображение {}"


def url_filename(url):
    """Имя файла из пути адреса (без запроса и фрагмента, с раскодированием %XX); пустая строка, если имени нет."""
    if not isinstance(url, str):
        return ""
    try:
        path = urlsplit(url.strip()).path
    except ValueError:
        return ""
    raw = path.rsplit("/", 1)[-1]
    name = unquote(raw)
    if "�" in name:  # не UTF-8: показываем как есть, без «ромбиков»
        name = raw
    name = _SEP.split(name)[-1]  # %2F и %5C не должны давать составной путь
    name = _CTRL.sub("", name).strip()
    return "" if not name.strip(".") else name


def _suffixed(name, n):
    stem, ext = posixpath.splitext(name)
    return f"{stem} ({n}){ext}"


def display_names(urls, fallback=DEFAULT_FALLBACK):
    """Подписи плиток по порядку адресов. Нет имени: fallback.format(позиция с 1).
    Повторы (без учёта регистра) получают « (2)», « (3)» перед расширением; первое вхождение не меняется."""
    used, last, out = set(), {}, []
    for i, u in enumerate(urls or (), 1):
        name = url_filename(u) or fallback.format(i)
        key = name.casefold()
        if key in used:
            n = last.get(key, 1)
            while True:
                n += 1
                cand = _suffixed(name, n)
                if cand.casefold() not in used:
                    break
            last[key] = n
            name = cand
            key = cand.casefold()
        used.add(key)
        out.append(name)
    return out
