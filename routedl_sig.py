"""P3: подпись списка галереи (чистые функции, без сети и Qt; тесты tests/test_sig.py).

Подпись = префикс режима и 12 hex SHA-1 от нормализованного списка адресов:
  c:<hex>  список элементов страницы (gallery-dl -g), выбор ключом --child-range (вложенные галереи)
  r:<hex>  список файлов (gallery-dl -G), выбор ключом --range (плоские галереи)
Подпись обнаруживает изменение галереи, но не защищает от ручной подделки режима: подпись вида c: для плоской галереи
ядро примет, если она посчитана по тому же списку. Источник подписей это только --info.
"""
import hashlib
import re
from urllib.parse import urlsplit

_SIG = re.compile(r"[cr]:[0-9a-f]{12}")
_DEFAULT_PORT = {"http": 80, "https": 443}


def norm_url(url):
    """Схема и хост в нижнем регистре, без userinfo и стандартного порта, пустой путь это «/», без запроса и фрагмента."""
    url = url.strip()
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower()
        port = p.port
    except ValueError:
        return url
    scheme = p.scheme.lower()
    if ":" in host:
        host = f"[{host}]"
    if port and port != _DEFAULT_PORT.get(scheme):
        host += f":{port}"
    return f"{scheme}://{host}{p.path or '/'}"


def make_sig(mode, urls):
    if mode not in ("c", "r"):
        raise ValueError(f"режим подписи: c или r, получено {mode!r}")
    urls = list(urls)
    if not urls:
        raise ValueError("подпись пустого списка не считается")
    body = "\n".join(norm_url(u) for u in urls)
    return f"{mode}:{hashlib.sha1(body.encode('utf-8')).hexdigest()[:12]}"


def parse_sig(s):
    """('c'|'r', 12 hex) или None. Строго: нижний регистр, без пробелов и перевода строки."""
    if isinstance(s, str) and _SIG.fullmatch(s):
        return s[0], s[2:]
    return None


def valid_sig(s):
    return parse_sig(s) is not None


def mode_flag(sig):
    p = parse_sig(sig)
    if p is None:
        raise ValueError(f"неверная подпись: {sig!r}")
    return "--child-range" if p[0] == "c" else "--range"


def list_flag(mode):
    if mode not in ("c", "r"):
        raise ValueError(f"режим подписи: c или r, получено {mode!r}")
    return "-g" if mode == "c" else "-G"
