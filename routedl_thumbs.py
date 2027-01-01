"""Миниатюры галереи (B2): ядро. Чистая логика, защита адресов, скачивание с лимитами, служба stdin-протокола.
stdout режима --thumbs содержит только строки «[RouteDL-THUMB] {json}», диагностика идёт в stderr."""
import collections
import ipaddress
import itertools
import json
import os
import socket
import sys
import threading
import time
from urllib.parse import urljoin, urlsplit

from routedl_gurl import valid_url

PREFIX = "[RouteDL-THUMB] "
MAX_BYTES = 2 * 2 ** 20  # лимит одного файла
MAX_PARALLEL = 4
MAX_REDIRECTS = 3
FUSE_LIMIT = 3  # сетевых отказов подряд на один хост
FUSE_COOLDOWN = 60  # с, затем хост пробуется снова
TIMEOUT_DIRECT = 8
TIMEOUT_DPI = 20
TMP_MAX_AGE = 3600
ROUTE_TTL = 24 * 3600  # как CACHE_TTL ядра
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
CHUNK = 16384
_names = itertools.count(1)


def format_line(obj):
    return PREFIX + json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def diag(msg):
    print(msg, file=sys.stderr, flush=True)


# ---------- защита адресов ----------

def is_public_ip(text):
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _resolve(host):
    return list({ai[4][0] for ai in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)})


def check_url(url, resolve=None, allow_local=False):
    """None, если адрес можно запрашивать; иначе причина: «blocked» (схема, хост, непубличный адрес) или «net» (имя не разрешилось).
    Проверка по локальному разрешению имён: прокси может разрешить имя иначе, а между проверкой и соединением остаётся окно подмены."""
    if not valid_url(url):
        return "blocked"
    host = urlsplit(url).hostname
    if allow_local:
        return None
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        try:
            ips = (resolve or _resolve)(host)
        except (OSError, UnicodeError):
            return "net"
        if not ips:
            return "net"
    return None if all(is_public_ip(ip) for ip in ips) else "blocked"


# ---------- сопоставление с --info ----------

def parse_j(text):
    """Сообщения типа 3 из вывода gallery-dl -j: [(адрес файла, метаданные)]. Мусор и чужие типы отбрасываются."""
    data, dec, pos = None, json.JSONDecoder(), 0
    while data is None:
        pos = text.find("[", pos)
        if pos < 0:
            return []
        try:
            data = dec.raw_decode(text[pos:])[0]
        except (ValueError, RecursionError):
            pos += 1
    out = []
    if isinstance(data, list):
        for m in data:
            if isinstance(m, list) and len(m) > 2 and m[0] == 3 and isinstance(m[1], str) and isinstance(m[2], dict):
                out.append((m[1], m[2]))
    return out


def _http(u):
    return isinstance(u, str) and u.lower().startswith(("http://", "https://"))


def map_thumbs(items, nested, msgs):
    """Список адресов миниатюр той же длины, что items (адрес или None), либо None, если миниатюр нет.
    Плоская: thumb_url из -j, только если адреса сообщений побайтно равны items. Вложенная: сами файлы (items[i])."""
    if not items:
        return None
    if nested:
        return list(items)
    if [m[0] for m in msgs] != list(items):
        return None
    out = [m[1].get("thumb_url") if _http(m[1].get("thumb_url")) else None for m in msgs]
    return out if any(out) else None


def attach_thumbs(info, msgs):
    """Добавляет в сведения галереи поле thumbs. Остальные поля (items, sig, entries) не меняются."""
    if info.get("granularity") == "file" and info.get("items"):
        t = map_thumbs(info["items"], info.get("select") == "child-range", msgs)
        if t:
            info["thumbs"] = t
    return info


# ---------- маршрут ----------

def choose_route(cache, dpi_cache, domain, now, ttl=ROUTE_TTL):
    """По кэшам ядра (без лестницы маршрутов): ("direct", None) | ("dpi", стратегия) | ("off", причина).
    Нет записи или она просрочена: прямое соединение (оно в кэше не хранится)."""
    entry = cache.get(domain) if isinstance(cache, dict) else None
    if not isinstance(entry, dict) or entry.get("route") not in ("dpi", "proxy"):
        return "direct", None
    ts = entry.get("ts")
    if type(ts) not in (int, float) or not 0 <= now - ts < ttl:
        return "direct", None
    if entry["route"] == "proxy":
        return "off", "route"
    strategy = dpi_cache.get(domain) if isinstance(dpi_cache, dict) else None
    return ("dpi", strategy) if isinstance(strategy, str) and strategy else ("off", "strategy")


# ---------- предохранитель по хосту ----------

class Fuse:
    """После limit сетевых отказов подряд хост закрыт на cooldown секунд; успех сбрасывает счётчик."""

    def __init__(self, limit=FUSE_LIMIT, cooldown=FUSE_COOLDOWN, clock=time.monotonic):
        self.limit, self.cooldown, self.clock = limit, cooldown, clock
        self.fails, self.until = {}, {}
        self.lock = threading.Lock()

    def fail(self, host):
        with self.lock:
            self.fails[host] = self.fails.get(host, 0) + 1
            if self.fails[host] >= self.limit:
                self.until[host] = self.clock() + self.cooldown

    def ok(self, host):
        with self.lock:
            self.fails.pop(host, None)
            self.until.pop(host, None)

    def tripped(self, host):
        with self.lock:
            end = self.until.get(host)
            if end is None:
                return False
            if self.clock() >= end:
                self.until.pop(host, None)
                self.fails.pop(host, None)
                return False
            return True


# ---------- скачивание ----------

def purge_old(folder, max_age=TMP_MAX_AGE, now=None):
    """Удаляет файлы старше max_age секунд (остатки аварийно завершённого процесса). Возвращает число удалённых."""
    now = time.time() if now is None else now
    n = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for name in names:
        p = os.path.join(folder, name)
        try:
            if os.path.isfile(p) and now - os.path.getmtime(p) > max_age:
                os.remove(p)
                n += 1
        except OSError:
            pass
    return n


def _fail(why):
    return {"ok": False, "why": why}


def fetch_thumb(url, referer, out_dir, proxy=None, timeout=TIMEOUT_DIRECT, max_bytes=MAX_BYTES,
                allow_local=False, cancel=None, check=None):
    """Скачивает одно изображение в out_dir. {"ok": True, "path", "bytes"} или {"ok": False, "why": size|type|http|net|blocked|cancel}.
    Переходы проверяются по одному (не более MAX_REDIRECTS), системные прокси не используются (trust_env=False)."""
    import requests
    check = check or (lambda u: check_url(u, allow_local=allow_local))
    cancelled = (lambda: cancel is not None and cancel.is_set())
    if cancelled():
        return _fail("cancel")
    os.makedirs(out_dir, exist_ok=True)
    part = os.path.join(out_dir, f"{os.getpid()}_{next(_names)}_{time.time_ns()}.part")
    headers = {"User-Agent": UA, "Accept": "image/*,*/*;q=0.5"}
    if valid_url(referer):
        # Картинка может храниться на другом сайте. Параметры страницы и
        # фрагмент не нужны для Referer, а в них бывает личная информация.
        clean = urlsplit(referer)._replace(query="", fragment="").geturl()
        headers["Referer"] = requests.utils.requote_uri(clean)
    deadline = time.monotonic() + timeout * 4  # 4.10: монотонные часы для таймаута
    resp = None
    try:
        with requests.Session() as s:
            s.trust_env = False
            proxies = {"http": proxy, "https": proxy} if proxy else None
            for _hop in range(MAX_REDIRECTS + 1):
                why = check(url)
                if why:
                    return _fail(why)
                if cancelled():
                    return _fail("cancel")
                resp = s.get(url, headers=headers, timeout=timeout, stream=True, allow_redirects=False, proxies=proxies)
                if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("Location"):
                    url = urljoin(url, resp.headers["Location"])
                    resp.close()
                    resp = None
                    continue
                break
            else:
                return _fail("http")
            if resp.status_code != 200:
                return _fail("http")
            ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if not ctype.startswith("image/") or ctype.startswith("image/svg"):
                return _fail("type")
            try:
                if int(resp.headers.get("Content-Length", "0")) > max_bytes:
                    return _fail("size")
            except ValueError:
                pass
            n = 0
            with open(part, "wb") as f:
                for chunk in resp.iter_content(CHUNK):
                    if cancelled():
                        return _fail("cancel")
                    if time.monotonic() > deadline:
                        return _fail("net")
                    n += len(chunk)
                    if n > max_bytes:
                        return _fail("size")
                    f.write(chunk)
            if n == 0:
                return _fail("type")
            path = part[:-5] + ".img"
            os.replace(part, path)
            return {"ok": True, "path": path, "bytes": n}
    except requests.exceptions.InvalidURL:
        return _fail("blocked")
    except Exception as e:  # сеть, TLS, обрыв: причина одна
        diag(f"thumb: {type(e).__name__}")
        return _fail("net")
    finally:
        if resp is not None:
            resp.close()
        try:
            os.remove(part)
        except OSError:
            pass


# ---------- служба ----------

class _Job:
    def __init__(self, job_id, i, url):
        self.id, self.i, self.url = job_id, i, url
        try:
            self.host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            self.host = ""
        self.cancel = threading.Event()


class ThumbService:
    """Очередь запросов get/drop с ограничением параллельности и предохранителем по хосту.
    fetch(url, cancel_event) -> dict результата; emit(dict) выводит ответ. Ответы по снятым (drop) и закрытым заданиям не выдаются."""

    def __init__(self, fetch, emit, max_parallel=MAX_PARALLEL, fuse=None):
        self.fetch, self.emit, self.max = fetch, emit, max_parallel
        self.fuse = fuse or Fuse()
        self.lock = threading.RLock()
        self.pending = collections.OrderedDict()
        self.running = {}
        self.active = set()  # ранняя отмена и повтор одного индекса ещё занимают два слота
        self.closed = False
        self.ids = itertools.count(1)
        self.idle = threading.Condition(self.lock)

    # --- вход ---
    def handle(self, line):
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        gets = msg.get("get")
        if isinstance(gets, list):
            self.get([(g["i"], g["url"]) for g in gets
                      if isinstance(g, dict) and isinstance(g.get("i"), int) and not isinstance(g.get("i"), bool)
                      and isinstance(g.get("url"), str) and g["url"]])
        drops = msg.get("drop")
        if isinstance(drops, list):
            self.drop([i for i in drops if isinstance(i, int) and not isinstance(i, bool)])

    def get(self, pairs):
        with self.lock:
            if self.closed:
                return
            for i, url in pairs:
                cur = self.running.get(i) or self.pending.get(i)
                if cur is not None and cur.url == url and not cur.cancel.is_set():
                    continue
                if cur is not None:
                    self._cancel(i)
                self.pending[i] = _Job(next(self.ids), i, url)
            self._pump()

    def drop(self, ids):
        with self.lock:
            for i in ids:
                self._cancel(i)
            self._notify()

    def _cancel(self, i):
        self.pending.pop(i, None)
        job = self.running.get(i)
        if job is not None:
            job.cancel.set()  # слот освобождается только после реального завершения _work()

    # --- выполнение ---
    def _pump(self):
        for i in [i for i, j in self.pending.items() if self.fuse.tripped(j.host)]:
            self.emit({"i": i, "ok": False, "why": "host"})
            del self.pending[i]
        while self.pending and len(self.active) < self.max:
            i, job = self.pending.popitem(last=False)
            self.running[i] = job
            self.active.add(job)
            threading.Thread(target=self._work, args=(job,), daemon=True).start()
        self._notify()

    def _work(self, job):
        try:
            res = self.fetch(job.url, job.cancel)
        except Exception as e:
            diag(f"thumb: {type(e).__name__}")
            res = {"ok": False, "why": "net"}
        with self.lock:
            self.active.discard(job)
            live = self.running.get(job.i) is job
            if live:
                del self.running[job.i]
            why = res.get("why")
            if live and not job.cancel.is_set() and why != "cancel":
                if res.get("ok") or why in ("http", "size", "type"):
                    self.fuse.ok(job.host)
                elif why == "net":
                    self.fuse.fail(job.host)
            if live and not self.closed and not job.cancel.is_set() and why != "cancel":
                self.emit(dict(res, i=job.i) if res.get("ok") else {"i": job.i, "ok": False, "why": why})
            if not self.closed:
                self._pump()
            self._notify()

    def _notify(self):
        self.idle.notify_all()

    def wait_idle(self, timeout=5.0):
        end = time.monotonic() + timeout
        with self.idle:
            while self.pending or self.active:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.idle.wait(left)
        return True

    def close(self):
        with self.lock:
            self.closed = True
            self.pending.clear()
            for job in self.running.values():
                job.cancel.set()
            self.running.clear()
            self._notify()
