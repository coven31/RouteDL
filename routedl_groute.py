"""C1: модель маршрута для бейджа и popover шапки (чистые функции без Qt; тесты tests/test_ghead.py).

Состояние строится по строкам лога ядра; протокол ядра не меняется. Тексты русские, перевод делает окно через tr()."""
import re

START_SIZE = (1000, 720)
BTN, LOGO, FIELD_H = 34, 28, 42

ROUTE_RE = re.compile(r"\[RouteDL[^\]]*\]\s*маршрут:\s*(.+?)\s*$")
_HOST_RE = re.compile(r"хост (.+) недоступен напрямую")
_STRAT_RE = re.compile(r"стратегия(?: из кэша)?: (.+?)(?: \(подошло|$)")
_ROUTES = (("напрямую", "direct"), ("локальный DPI", "dpi"), ("через узлы", "nodes"))
_BADGE = {
    "idle": ("маршрут не выбран", "#475569"),
    "checking": ("подбор маршрута", "#1D4ED8"),
    "direct": ("Напрямую", "#15803D"),
    "dpi": ("Обход DPI", "#1D4ED8"),
    "nodes": ("Резервные узлы", "#B45309"),
    "error": ("Ошибка подключения", "#B91C1C"),
    "cancel": ("отменено", "#475569"),
}
_TITLE = {
    "idle": "Маршрут не выбран", "checking": "Проверяется", "direct": "Прямое соединение",
    "dpi": "Локальный обход", "nodes": "Резервные узлы", "error": "Не удалось подключиться", "cancel": "Отменено",
}


def badge_of(kind):
    """(короткая подпись бейджа, цвет фона) по виду маршрута; неизвестный вид это «маршрут не выбран»."""
    return _BADGE.get(kind, _BADGE["idle"])


def title_of(kind):
    """Длинное название маршрута для popover."""
    return _TITLE.get(kind, _TITLE["idle"])


class RouteInfo:
    """Что известно о маршруте текущей загрузки: вид, причина выбора, стратегия обхода."""

    def __init__(self):
        self.kind, self.reason, self.strategy = "idle", "", ""

    def start(self):
        self.kind, self.reason, self.strategy = "checking", "", ""

    def cancel(self):
        self.kind = "cancel"

    def feed(self, line):
        """Учитывает строку лога ядра; True, если состояние изменилось."""
        before = (self.kind, self.reason, self.strategy)
        m = ROUTE_RE.search(line or "")
        if m:
            for key, kind in _ROUTES:
                if m.group(1).startswith(key):
                    self.kind = kind
                    break
        else:
            line = line or ""
            mh, ms = _HOST_RE.search(line), _STRAT_RE.search(line)
            if mh:
                self.reason = "Прямое соединение не прошло проверку: недоступен хост %s" % mh.group(1)
            elif "напрямую: нет соединения с сайтом" in line:
                self.reason = "Сайт не открылся напрямую"
            elif "сайт отказал по IP или стране" in line:
                self.reason = "Сайт отказал по IP или стране"
            elif "Cloudflare challenge" in line:
                self.reason = "Сайт требует проверку Cloudflare"
            elif "ни одна стратегия не сработала" in line:
                self.reason = "Ни одна стратегия обхода не открыла сайт"
            elif "сайт не открывается ни одним из маршрутов" in line:
                self.kind, self.reason = "error", "Сайт не открывается ни одним из маршрутов"
            elif ms:
                self.strategy = ms.group(1)
        return (self.kind, self.reason, self.strategy) != before


def details_of(info):
    """[(поле, текст)] для popover: маршрут всегда, причина и стратегия если известны."""
    out = [("route", title_of(info.kind))]
    if info.reason:
        out.append(("reason", info.reason))
    if info.strategy:
        out.append(("strategy", info.strategy))
    return out
