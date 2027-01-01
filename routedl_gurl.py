"""Проверка одной ссылки для CLI, окна, истории и восстановленной очереди. Без сети."""
import re
from urllib.parse import urlsplit

_HOST = re.compile(r"^(?:[^\W_](?:[\w-]*[^\W_])?\.)+(?:[^\W\d_]{2,}|xn--[a-z0-9-]+)(?::\d{1,5})?$", re.I)
_INVALID = re.compile(r"[\s\x00-\x1f\x7f\ud800-\udfff\\]")
_LINK = re.compile(r"""https?://[^\s<>"']+""", re.I)
MAX_URL = 16384


def valid_url(text):
    """URL с http(s), без логина и пароля. Обращение к port также проверяет его диапазон."""
    if not isinstance(text, str) or not text or len(text) > MAX_URL or _INVALID.search(text):
        return False
    try:
        u = urlsplit(text)
        if (u.scheme not in ("http", "https") or not u.hostname or u.username is not None
                or u.netloc.endswith(":") or u.port == 0):
            return False
        if ":" in u.hostname:  # urlsplit проверяет литерал IPv6 в скобках
            return u.netloc.startswith("[") and u.netloc.partition("]")[2] in ("", f":{u.port}")
        host = u.hostname.encode("idna").decode("ascii").rstrip(".")
        return bool(host and len(host) <= 253 and re.fullmatch(r"[a-z0-9._-]+", host, re.I))
    except (ValueError, UnicodeError):
        return False


def display_url(url):
    """Для списка заданий: параметры и фрагмент могут содержать личные данные."""
    try:
        u = urlsplit(url)
        return f"{u.hostname or ''}{u.path}"
    except ValueError:
        return ""


def redact_links(text):
    """Диагностика не должна показывать запросы и фрагменты ссылок."""
    return _LINK.sub(lambda m: display_url(m.group()) or "…", text)


def normalize_url(text):
    """Адрес с https:// для «голого» домена; иначе строка как есть; не строка даёт пустую строку."""
    if not isinstance(text, str):
        return ""
    t = text.strip()
    if not t or len(t) > MAX_URL or _INVALID.search(t) or "://" in t:
        return t
    rest = t[2:] if t.startswith("//") else t
    host = re.split(r"[/?#]", rest, maxsplit=1)[0]
    if "@" in host or not _HOST.match(host):
        return t
    return "https://" + rest
