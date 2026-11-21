"""B2.2: приём ссылок без схемы. Чистая функция без Qt (тесты tests/test_gurl.py).

Строка без схемы, без пробелов, чей хост выглядит как домен (метки через точку, буквенная зона от 2 знаков,
необязательный порт), получает https://. Всё остальное возвращается без изменений (после strip)."""
import re

_HOST = re.compile(r"^(?:[^\W_](?:[\w-]*[^\W_])?\.)+(?:[^\W\d_]{2,}|xn--[a-z0-9-]+)(?::\d{1,5})?$", re.I)


def normalize_url(text):
    """Адрес с https:// для «голого» домена; иначе строка как есть; не строка даёт пустую строку."""
    if not isinstance(text, str):
        return ""
    t = text.strip()
    if not t or any(c.isspace() for c in t) or "://" in t:
        return t
    rest = t[2:] if t.startswith("//") else t
    host = re.split(r"[/?#]", rest, 1)[0]
    if "@" in host or not _HOST.match(host):
        return t
    return "https://" + rest
