"""B2: миниатюры галереи в окне, чистая логика без Qt (тесты tests/test_gthumb.py).
Ключ и чистка дискового кэша, LRU для картинок в памяти, видимый диапазон, разбор строк ядра, обрезка 4:3, лимиты декодирования
и контроллер плиток: решает, что взять из кэша, что запросить у ядра, что снять. Qt-часть (процесс, декодирование): routedl_gthumbmgr.py."""
import collections
import hashlib
import json
import os

PREFIX = "[RouteDL-THUMB] "
CACHE_TTL = 7 * 86400
CACHE_MAX = 200 * 2 ** 20
THUMB_W = 320
JPEG_Q = 85
MAX_PIXELS = 40_000_000
MARGIN_ROWS = 1  # запас: ряд выше и ниже видимой области
MEM_MAX = 300  # картинок в памяти; вытесненные возвращаются из дискового кэша


def enabled(cfg):
    """Миниатюры включены, пока tile_size не «off» и thumbs не false (9.3: режим выкл)."""
    if not isinstance(cfg, dict):
        return True
    if cfg.get("thumbs") is False:
        return False
    return cfg.get("tile_size") != "off"


def tile_size(cfg):
    """Режим мини-галереи: off/s/m/l из routedl.json; по умолчанию мелкие (s)."""
    k = cfg.get("tile_size") if isinstance(cfg, dict) else None
    return k if k in ("off", "s", "m", "l") else "s"


# ---------- дисковый кэш ----------

def cache_key(img_url, gallery_url):
    return hashlib.sha1((img_url + "\n" + gallery_url).encode("utf-8")).hexdigest()[:16]


def cache_file(folder, key):
    return os.path.join(folder, key + ".jpg")


def scan_cache(folder):
    """[(путь, mtime, размер)] файлов .jpg кэша."""
    out = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    if entry.name.endswith(".jpg") and entry.is_file(follow_symlinks=False):
                        st = entry.stat(follow_symlinks=False)
                        out.append((entry.path, st.st_mtime, st.st_size))
                except OSError:
                    continue
    except OSError:
        pass
    return out


def purge_plan(entries, now, ttl=CACHE_TTL, max_bytes=CACHE_MAX):
    """Какие файлы удалить: просроченные, затем самые старые, пока общий размер больше max_bytes."""
    dead = [e for e in entries if now - e[1] > ttl]
    live = sorted((e for e in entries if now - e[1] <= ttl), key=lambda e: e[1])
    total = sum(e[2] for e in live)
    out = [e[0] for e in dead]
    for e in live:
        if total <= max_bytes:
            break
        out.append(e[0])
        total -= e[2]
    return out


class LruCache:
    def __init__(self, capacity=MEM_MAX):
        self.cap, self.d = capacity, collections.OrderedDict()

    def __len__(self):
        return len(self.d)

    def __contains__(self, k):
        return k in self.d

    def get(self, k):
        if k not in self.d:
            return None
        self.d.move_to_end(k)
        return self.d[k]

    def put(self, k, v):
        """Кладёт значение, возвращает вытесненные ключи."""
        self.d[k] = v
        self.d.move_to_end(k)
        out = []
        while len(self.d) > self.cap:
            out.append(self.d.popitem(last=False)[0])
        return out


# ---------- геометрия ----------

def visible_range(scroll_px, view_h, row_h, cols, total, margin_rows=MARGIN_ROWS):
    """Индексы плиток [lo, hi) в видимой области плюс запас. Область не измерена или список пуст: (0, 0)."""
    if total <= 0 or cols < 1 or row_h <= 0 or view_h <= 0:
        return 0, 0
    top = max(0, scroll_px)
    first, last = top // row_h, (top + view_h - 1) // row_h
    lo = max(0, (first - margin_rows) * cols)
    hi = min(total, (last + 1 + margin_rows) * cols)
    return min(lo, total), hi


def cover_rect(iw, ih, tw, th):
    """Прямоугольник источника (x, y, w, h): обрезка по центру под пропорции tw:th."""
    if min(iw, ih, tw, th) <= 0:
        return 0, 0, 0, 0
    if iw * th > ih * tw:  # источник шире
        w = max(1, ih * tw // th)
        return (iw - w) // 2, 0, w, ih
    h = max(1, iw * th // tw)
    return 0, (ih - h) // 2, iw, h


def decode_size(w, h, max_w=THUMB_W):
    """Размер для QImageReader.setScaledSize или None, если изображение слишком большое (больше MAX_PIXELS) или пустое."""
    if w <= 0 or h <= 0 or w * h > MAX_PIXELS:
        return None
    longest = max(w, h)
    if longest <= max_w:
        return w, h
    return max(1, round(w * max_w / longest)), max(1, round(h * max_w / longest))


# ---------- строки ядра ----------

def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def parse_line(line):
    """«[RouteDL-THUMB] {json}» -> {"kind": ready|off|result|fail, ...} или None (чужая или битая строка)."""
    if not isinstance(line, str) or not line.startswith(PREFIX):
        return None
    try:
        d = json.loads(line[len(PREFIX):])
    except (ValueError, RecursionError):
        return None
    if not isinstance(d, dict):
        return None
    if d.get("ready") is True:
        return {"kind": "ready", "route": d.get("route")}
    if isinstance(d.get("off"), str):
        return {"kind": "off", "why": d["off"]}
    if _int(d.get("i")) and isinstance(d.get("ok"), bool):
        if d["ok"]:
            if isinstance(d.get("path"), str):
                return {"kind": "result", "i": d["i"], "ok": True, "path": d["path"], "bytes": d.get("bytes", 0)}
            return None
        return {"kind": "fail", "i": d["i"], "why": d.get("why")}
    return None


Plan = collections.namedtuple("Plan", "load get drop")


def request_lines(plan):
    """JSON-строки для stdin ядра (без перевода строки): get по плану и drop."""
    out = []
    if plan.get:
        out.append(json.dumps({"get": [{"i": i, "url": u} for i, u in plan.get]}))
    if plan.drop:
        out.append(json.dumps({"drop": list(plan.drop)}))
    return out


class Controller:
    """Решения по плиткам одной галереи без Qt. urls[i] адрес миниатюры (None: нет). Окно выполняет план и сообщает исходы."""

    def __init__(self, urls, gallery_url, cache_dir, exists=os.path.isfile):
        self.urls, self.gallery, self.dir, self.exists = list(urls), gallery_url, cache_dir, exists
        self.ready, self.failed, self.loading, self.nocache = set(), set(), set(), set()
        self.pending = {}
        self.off = self.paused = False
        self.range = (0, 0)

    def cache_path(self, i):
        u = self.urls[i] if 0 <= i < len(self.urls) else None
        return cache_file(self.dir, cache_key(u, self.gallery)) if u else None

    def set_range(self, lo, hi):
        lo, hi = max(0, lo), min(len(self.urls), hi)
        self.range = (lo, hi)
        load, want = [], []
        for i in range(lo, hi):
            if not self.urls[i] or i in self.ready or i in self.failed or i in self.loading:
                continue
            path = self.cache_path(i)
            if i not in self.nocache and self.exists(path):
                load.append((i, path))
                self.loading.add(i)
            else:
                want.append((i, self.urls[i]))
        if self.off or self.paused:
            return Plan(load, [], [])
        wanted = {i for i, _ in want}
        drop = sorted(i for i in self.pending if i not in wanted and not (lo <= i < hi))
        for i in drop:
            del self.pending[i]
        get = [(i, u) for i, u in want if i not in self.pending]
        self.pending.update(get)
        return Plan(load, get, drop)

    def on_event(self, ev):
        k = ev.get("kind")
        if k == "off":
            self.off = True
            self.pending.clear()
            return [("compact",)]
        i = ev.get("i")
        if k == "result":
            if i in self.pending and 0 <= i < len(self.urls):
                del self.pending[i]
                return [("decode", i, ev["path"])]
            return [("discard", ev["path"])]
        if k == "fail" and i in self.pending:
            del self.pending[i]
            self.failed.add(i)
        return []

    def loaded(self, i, ok):
        self.loading.discard(i)
        if ok:
            self.ready.add(i)
        else:
            self.nocache.add(i)

    def decoded(self, i, ok):
        (self.ready if ok else self.failed).add(i)

    def pause(self):
        self.paused = True
        self.pending.clear()

    def resume(self):
        self.paused = False
        self.failed.clear()

    def process_died(self):
        self.pending.clear()
