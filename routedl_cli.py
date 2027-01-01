"""RouteDL: консольный интерфейс и координация загрузок."""
import argparse
import hashlib
import json
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlsplit

import probe_nodes as pn
import routedl_sel as sel
import routedl_names as nm
import routedl_sig as sg
import routedl_thumbs as th
from routedl_config import downloads_dir, load_cfg, number, save_cfg
from routedl_engine import engine_command
from routedl_gurl import normalize_url, valid_url
from routedl_jobs import AUDIO_FORMATS, QUALITIES
from routedl_paths import data_path, apply_engines_path
from routedl_report import format_record, valid_record
from routedl_storage import append_record, load_json, read_records, save_json, update_json
from routedl_stream import HTTP_STOP_RE, EventCounter, OutputTail, Watchdog, is_error_line, progress_fields

T0 = time.monotonic()
BASE = os.path.dirname(os.path.abspath(__file__))
__version__ = "1.0"
BIN = os.path.join(BASE, "bin")
apply_engines_path()
CFG = load_cfg()
DOWNLOADS = downloads_dir(CFG)
CIADPI = os.path.join(BIN, "ciadpi.exe")
CACHE = data_path("route_cache.json")  # 11: data dir
DPI_CACHE = data_path("dpi_strategy.json")  # 11: data dir
REPORT = data_path("report.jsonl")  # 11: data dir
LIST_URLS = CFG.get("list_urls") or [
    "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/main/BLACK_VLESS_RUS.txt",
    "https://cdn.jsdelivr.net/gh/igareck/vpn-configs-for-russia@main/BLACK_VLESS_RUS.txt",
]
pn.XRAY = os.path.join(BIN, "xray.exe")
pn.LIST = data_path("list.txt")  # 11: данные в data dir (Program Files недоступен для записи)
pn.OUT = data_path("alive.json")
# окно сдвигает порты для запроса сведений, чтобы он не мешал идущей загрузке
PORT_OFF = int(number(os.environ.get("ROUTEDL_PORT_OFFSET"), 0, 0, 40000))
pn.BASE_PORT = 21000 + PORT_OFF
DPI_PORT = 10860 + PORT_OFF
DPI_URL = f"socks5h://127.0.0.1:{DPI_PORT}"  # socks5h: DNS-запросы тоже через прокси
NODE_PORT0 = 21700 + PORT_OFF
CACHE_TTL = 24 * 3600
RECHECK = 3 * 3600  # через столько часов не-прямой маршрут перепроверяется с прямого
FIRST_STALL = 45  # с без первого результата на не-последнем маршруте (сайт отвечает, а файлы нет)
ALIVE_TTL = 3600
WANT_ALIVE = 8
TOP_NODES = int(number(CFG.get("top_nodes"), 16, 1, 64))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
CHAIN = {"port": DPI_PORT}

STRATEGIES = [
    "--fake -1 --ttl 8",
    "--fake -1 --ttl 5 --tlsrec 1+s",
    "--split 1 --disorder 3+s --mod-http=h,d --auto=torst --tlsrec 1+s",
    "--disorder 1 --auto=torst --tlsrec 1+s",
    "--tlsrec 1+s --split 1+s",
    "--fake -1 --ttl 4",
    "--oob 1+s --tlsrec 1+s",
]
LABEL = {"direct": "напрямую", "dpi": "локальный DPI-обход (ByeDPI)", "proxy": "через узлы"}

NET_RE = re.compile(
    r"timed out|timeout|connection reset|connection aborted|unable to connect|getaddrinfo|"
    r"name or service not known|temporary failure in name resolution|SSL|EOF occurred|"
    r"certificate_verify|connection refused|failed to establish|max retries exceeded|"
    r"remotedisconnected|incompleteread|unable to download webpage|unable to download video data|"
    r"proxyerror|connectionerror|stalled", re.I)
HTTP_RE = re.compile(r"HTTP Error (403|451)|403 Forbidden|451 Unavailable", re.I)
DISK_RE = re.compile(r"Errno 28|No space left", re.I)
# ошибки самого ролика: смена маршрута не поможет, а повтор только тратит время и портит кэш маршрутов
PERM_RE = re.compile(r"Video unavailable|video is unavailable|has been removed|no longer available|Private video|"
                     r"members.only|Join this channel|age.restricted|confirm your age|Premieres in|live event will begin", re.I)
POST_MARKS = ("[ExtractAudio]", "[Merger]", "[VideoConvertor]", "[FixupM4a]", "[FixupM3u8]", "[FixupM4v]",
              "[Metadata]", "[EmbedThumbnail]", "[ThumbnailsConvertor]")  # ffmpeg работает молча: это не зависание
POST_STALL = 1800  # с без вывода во время конвертации (длинные записи кодируются минутами)
MIN_FREE = int(number(CFG.get("min_free_gb"), 2, 0, 2 ** 20) * 2 ** 30)
FILE_RE = re.compile(r"^[A-Za-z]:\\")

ORIG_BUILD = pn.build_config


def log(msg):
    print(f"[RouteDL +{time.monotonic() - T0:.0f}с] {msg}", flush=True)


EVENT_PREFIX = "[RouteDL-EVENT] "


def emit_event(event_type, **data):
    """6: структурированный протокол событий для GUI (параллельно с текстовым логом)."""
    event = {"version": 1, "type": event_type, **data}
    print(EVENT_PREFIX + json.dumps(event, ensure_ascii=False), flush=True)


def err_lines(text):
    """Строки ошибок. yt-dlp иногда печатает «ERROR:» отдельной строкой, а текст ошибки на следующей."""
    out, prev = [], False
    for l in text.splitlines():
        if prev or is_error_line(l):
            out.append(l)
        prev = l.strip() == "ERROR:"
    return "\n".join(out)


def failure_kind(text):
    """Конкретная причина важнее общего «Unable to download webpage» у yt-dlp."""
    errors = err_lines(text)
    if DISK_RE.search(errors):
        return "disk"
    if HTTP_STOP_RE.search(errors):
        return "stop_http"
    if PERM_RE.search(errors):
        return "unavailable"
    if HTTP_RE.search(errors):
        return "http"
    return "net" if NET_RE.search(errors) else "other"


def wait_port(port, tries=30):
    for _ in range(tries):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
            return True
        except OSError:
            time.sleep(0.15)
    return False


def probe_origin(origin, proxy=None, t=8, *, follow=False):
    """Для проверки связи хватает первого ответа. Для файла проверяем конечный адрес."""
    import requests
    try:
        with requests.Session() as session:
            # Не читать логины из netrc и не менять выбранный маршрут из-за HTTP_PROXY.
            session.trust_env = False
            session.max_redirects = 5
            with session.get(origin, headers={"User-Agent": UA}, timeout=t, allow_redirects=follow,
                             stream=True, proxies={"http": proxy, "https": proxy} if proxy else None) as response:
                return response.status_code
    except (requests.RequestException, OSError, ValueError):
        return None


def probe_country(proxy):
    import requests
    try:
        r = requests.get("https://ipinfo.io/country", timeout=6, headers={"User-Agent": UA},
                         proxies={"http": proxy, "https": proxy})
        cc = r.text.strip()
        return cc if len(cc) == 2 else "?"
    except Exception:
        return "?"


def chained_build(n, port):
    cfg = ORIG_BUILD(n, port)
    if cfg is None:
        return None
    cfg["outbounds"][0]["streamSettings"].setdefault("sockopt", {})["dialerProxy"] = "dpi"
    cfg["outbounds"].append({"tag": "dpi", "protocol": "socks",
                             "settings": {"servers": [{"address": "127.0.0.1", "port": CHAIN["port"]}]}})
    return cfg


def refresh_alive(chain=False, force=False):
    path = data_path("alive_chain.json" if chain else "alive.json")
    if not force and os.path.exists(path) and time.time() - os.path.getmtime(path) < ALIVE_TTL:
        data = load_json(path, [])
        if data:
            return data
    log("обновляю список узлов" + (" (через DPI-обход)" if chain else "") + "...")
    text = None
    for u in LIST_URLS:
        try:
            with urllib.request.urlopen(u, timeout=20) as r:
                text = r.read().decode("utf-8", "replace")
            break
        except Exception as e:
            log(f"список не скачался с {u.split('/')[2]}: {e}")
    if text:
        with open(pn.LIST, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        log("беру локальную копию списка")
        if not os.path.exists(pn.LIST):
            return []
    with open(pn.LIST, encoding="utf-8") as f:
        lines = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    nodes = [n for n in (pn.parse_vless(l) for l in lines) if n]
    random.shuffle(nodes)
    alive = []
    for start in range(0, len(nodes), pn.WORKERS):
        batch = list(enumerate(nodes[start:start + pn.WORKERS], start))
        with ThreadPoolExecutor(pn.WORKERS) as ex:
            res = list(ex.map(pn.probe, batch))
        for (i, n), r in zip(batch, res):
            if r["ok"]:
                kind = f'{n["q"].get("security", "none")}/{n["q"].get("type", "tcp")}'
                alive.append({"ms": r["ms"], "raw": n["raw"], "kind": kind})
        if len(alive) >= WANT_ALIVE * 2:
            break
    alive.sort(key=lambda a: a["ms"])
    save_json(path, alive)
    log(f"живых узлов найдено: {len(alive)}")
    return alive


def pick_node(alive, origin, want_foreign):
    """Параллельно проверяет узлы на нужном сайте. Возвращает ((proc, port, path) | None, число ответивших)."""
    cand = alive[:TOP_NODES]

    def work(arg):
        k, a = arg
        n = pn.parse_vless(a["raw"])
        port = NODE_PORT0 + k
        cfg = pn.build_config(n, port) if n else None
        if cfg is None:
            return None
        path = data_path(f"node_{port}.json")
        if not save_json(path, cfg):
            return None
        p = subprocess.Popen([pn.XRAY, "run", "-c", path], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, creationflags=pn.NO_WINDOW)
        keep = False
        try:
            if not wait_port(port):
                return None
            proxy = f"socks5h://127.0.0.1:{port}"
            t0 = time.monotonic()
            code = probe_origin(origin, proxy, 8)
            if code is None:
                return None
            ms = int((time.monotonic() - t0) * 1000)
            cc = probe_country(proxy) if want_foreign else "?"
            keep = True
            return {"ms": ms, "cc": cc, "p": p, "port": port, "path": path}
        finally:
            if not keep:
                p.kill()
                p.wait()
                try:
                    os.remove(path)
                except OSError:
                    pass

    if not cand:
        return None, 0
    with ThreadPoolExecutor(len(cand)) as ex:
        res = [r for r in ex.map(work, enumerate(cand)) if r]
    good = res
    if want_foreign and res:
        foreign = [r for r in res if r["cc"] not in ("RU", "?")]
        if foreign:
            good = foreign
        else:
            log("иностранных узлов для этого сайта не нашлось, беру любой")
    good = sorted(good, key=lambda r: r["ms"])
    best = good[0] if good else None
    for r in res:
        if r is not best:
            r["p"].kill()
            r["p"].wait()
            try:
                os.remove(r["path"])
            except OSError:
                pass
    if best:
        return (best["p"], best["port"], best["path"], best["cc"]), len(res)
    return None, len(res)


def start_dpi(strategy, port):
    p = subprocess.Popen([CIADPI, "--ip", "127.0.0.1", "--port", str(port)] + strategy.split(),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=pn.NO_WINDOW)
    if wait_port(port) and p.poll() is None:
        return p
    p.kill()
    p.wait()
    return None


HOST_LIMIT = 8
URL_LINE = re.compile(r"^(?:\|\s*)*(https?://\S+)", re.I)


def hosts_from_urls(text, limit=HOST_LIMIT):
    """{хост: первый образец адреса} из вывода gallery-dl -g/-G (префикс «| », повторы и не-http строки отбрасываются)."""
    out = {}
    for line in text.splitlines():
        m = URL_LINE.match(line.strip())
        try:
            host = (urlsplit(m.group(1)).hostname or "").lower() if m else ""
        except ValueError:
            host = ""
        if host and host not in out and len(out) < limit:
            out[host] = m.group(1)
    return out


def choose_strategy(results, domain, hosts):
    """results {стратегия: множество открывшихся ключей (домен и хосты)}, порядок = приоритет.
    Возвращает (стратегия, не открывшиеся хосты): сначала та, что открывает всё, иначе та, что открывает больше хостов."""
    ok = {s: p for s, p in results.items() if domain in p}
    if not ok:
        return None, []
    full = [s for s, p in ok.items() if all(h in p for h in hosts)]
    best = full[0] if full else max(ok, key=lambda s: sum(h in ok[s] for h in hosts))
    return best, [h for h in hosts if h not in ok[best]]


def net_storm(errors, files):
    """Сетевой шторм на галерее: много сетевых ошибок и почти нет скачанных файлов."""
    return errors >= 10 and errors >= 3 * files


def hosts_pass(proxy, hosts):
    """Хосты из {хост: образец адреса}, ответившие через proxy (любой HTTP-код = доступен).
    Одна неудача это шум (TTL-стратегии зависят от IP и маршрута, сайт может ответить медленно): нужны две подряд."""
    items = list(hosts.items())
    if not items:
        return set()
    t = 6 if proxy else 4
    with ThreadPoolExecutor(len(items)) as ex:
        good = list(ex.map(lambda hu: any(probe_origin(hu[1], proxy, t) is not None for _ in range(2)), items))
    return {h for (h, _), g in zip(items, good) if g}


def bad_hosts(hosts, proxy):
    ok = hosts_pass(proxy, hosts)
    return [h for h in hosts if h not in ok]


def gdl_hosts(ctx, proxy, flag):
    """Хосты из вывода gallery-dl с ключом flag (-g: адреса страницы; -G --child-range 1-3: реальные файлы первых трёх)."""
    cmd = engine_command("gallery_dl") + ["--http-timeout", "25" if proxy else "8", "-R", "1"] + flag
    if proxy:
        cmd += ["--proxy", proxy]
    try:
        r = subprocess.run(cmd + [ctx["url"]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, creationflags=pn.NO_WINDOW,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if r.returncode == 0 and flag == ["-g"] and url_list(r.stdout):
        ctx["g_text"] = r.stdout
        ctx["g_proxy"] = proxy
    return hosts_from_urls(r.stdout, HOST_LIMIT)


def find_strategy(domain, origin, hosts=None, miss_out=None):
    """Возвращает (процесс, стратегия, код ответа, порт) или (None, None, None, None).
    hosts {хост: образец адреса}: лучшей считается стратегия, открывающая и сайт, и эти хосты (до 4)."""
    hosts = dict([(h, u) for h, u in (hosts or {}).items() if h != domain][:4])
    cache = load_json(DPI_CACHE, {})
    saved = cache.get(domain)
    last = cache.get("*")  # последняя удачная стратегия для любого домена
    saved = saved if saved in STRATEGIES else None
    last = last if last in STRATEGIES else None
    reuse = False
    if saved:
        p = start_dpi(saved, DPI_PORT)
        if p:
            code = probe_origin(origin, DPI_URL, 6)
            if code is not None:
                miss = bad_hosts(hosts, DPI_URL)
                if not miss:
                    log(f"стратегия из кэша: {saved}")
                    if miss_out is not None:
                        miss_out[:] = []
                    if last != saved:
                        update_json(DPI_CACHE, {"*": saved})
                    return p, saved, code, DPI_PORT
                log(f"стратегия из кэша не открывает: {', '.join(miss)}")
                reuse = True
            p.kill()
            p.wait()
    first = [last] if last and last != saved else []
    cands = first + [s for s in STRATEGIES if (reuse or s != saved) and s not in first]

    def work(arg):
        k, s = arg
        port = DPI_PORT + 1 + k
        p = start_dpi(s, port)
        if not p:
            return None
        url = f"socks5h://127.0.0.1:{port}"
        code = None
        for _ in range(2 if "--auto" in s else 1):
            code = probe_origin(origin, url, 6)
            if code is not None:
                break
        if code is None:
            p.kill()
            p.wait()
            return None
        return {"s": s, "p": p, "port": port, "code": code, "k": k, "ok": {domain} | hosts_pass(url, hosts)}

    log(f"подбираю стратегию DPI-обхода (параллельно, {len(cands)} шт.)...")
    with ThreadPoolExecutor(len(cands)) as ex:
        res = [r for r in ex.map(work, enumerate(cands)) if r]
    if not res:
        return None, None, None, None
    res.sort(key=lambda r: r["k"])
    pick, miss = choose_strategy({r["s"]: r["ok"] for r in res}, domain, list(hosts))
    best = next(r for r in res if r["s"] == pick)
    for r in res:
        if r is not best:
            r["p"].kill()
            r["p"].wait()
    update_json(DPI_CACHE, {domain: best["s"], "*": best["s"]})
    log(f"стратегия: {best['s']} (подошло {len(res)} из {len(cands)})")
    if miss_out is not None:
        miss_out[:] = miss
    if miss:
        log(f"хосты, которые эта стратегия не открывает: {', '.join(miss)}")
    return best["p"], best["s"], best["code"], best["port"]


_IMAGE_EXTENSIONS = (".jpeg", ".jpg", ".gif", ".png", ".webp", ".avif")
_AUDIO_EXTENSIONS = (".mp3", ".flac", ".m4a", ".wav", ".ogg", ".opus", ".aac", ".aiff", ".mka", ".wma", ".oga")
_VIDEO_EXTENSIONS = (".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".flv")
_MEDIA_EXTENSIONS = _VIDEO_EXTENSIONS + _AUDIO_EXTENSIONS


def direct_image(url):
    """Некоторые страницы галерей тоже заканчиваются на .jpg. Решает сам gallery-dl."""
    if not urlsplit(url).path.lower().endswith(_IMAGE_EXTENSIONS):
        return False
    try:
        from gallery_dl import extractor
        match = extractor.find(url)
        return getattr(match, "category", None) == "directlink" and match.url == url
    except Exception:
        # Обновляемый модуль может поменять API. Оставляем обычный путь через CLI.
        return False


def pick_tool(url):
    # Оба движка принимают прямые ссылки. Для медиапотока нужны настройки yt-dlp;
    # для картинки достаточно gallery-dl. Не импортируем тысячи экстракторов.
    ext = os.path.splitext(urlsplit(url).path)[1].lower()
    if ext in _MEDIA_EXTENSIONS:
        return "yt", True, False
    if ext in _IMAGE_EXTENSIONS:
        return "gallery", False, True
    yt = gd = False
    try:
        from yt_dlp.extractor import gen_extractor_classes
        yt = any(ie.ie_key() != "Generic" and ie.suitable(url) for ie in gen_extractor_classes())
    except Exception:
        pass
    try:
        from gallery_dl import extractor
        gd = extractor.find(url) is not None
    except Exception:
        pass
    return ("yt" if yt else "gallery" if gd else None), yt, gd


def build_cmd(tool, url, proxy, audio, cover, quality, info=False, playlist=False, chunk=True, force=False, select=None, events=None, config=None):
    t = "25" if proxy else "8"
    r = "3" if proxy else "1"
    if tool == "yt":
        # У yt-dlp пустая строка явно отключает системный прокси.
        route = ["--proxy", proxy or ""]
        if info:
            cmd = engine_command("yt_dlp") + ["-J", "--flat-playlist", "--no-playlist",
                   "--socket-timeout", t, "--retries", r, "--extractor-retries", r]
            return cmd + route + [url]
        # -o — шаблон yt-dlp. Знак процента в имени самой папки должен остаться буквальным.
        root = os.path.join(DOWNLOADS, "audio" if audio else "video").replace("%", "%%")
        if playlist:
            out = os.path.join(root, "%(playlist_title)s", "%(playlist_index)03d - %(title)s [%(id)s].%(ext)s")
        else:
            out = os.path.join(root, "%(title)s [%(id)s].%(ext)s")
        cmd = engine_command("yt_dlp") + ["--newline", "--progress-delta", "1",
               "--ffmpeg-location", BIN, "-o", out, "-N", "4",
               "--abort-on-unavailable-fragments",  # иначе недостающие куски молча пропускаются, файл выходит обрезанным
               "--socket-timeout", t, "--retries", r, "--extractor-retries", r]
        cmd += route
        # --no-playlist выбирает один ролик только у адресов вида «ролик + плейлист».
        # У ссылки на сам список без --playlist-items движок скачает всё.
        cmd += ["--yes-playlist"] if playlist else ["--no-playlist", "--playlist-items", "1"]
        if chunk and not audio:
            cmd += ["--http-chunk-size", "10M"]  # против ограничения скорости на одно соединение
        if force:
            cmd += ["--force-overwrites"]
        if playlist:  # повторная загрузка того же плейлиста докачивает только новое
            cmd += ["--download-archive", os.path.join(DOWNLOADS, "archive_audio.txt" if audio else "archive_video.txt")]
        if audio:
            cmd += ["-f", "ba/b", "-x", "--audio-format", audio, "--audio-quality", "0"]
            if audio != "best" or not urlsplit(url).path.lower().endswith(_AUDIO_EXTENSIONS):
                cmd += ["--embed-metadata"]  # в исходном аудиофайле оставляем его собственные теги
            if cover and audio in ("mp3", "m4a"):
                cmd += ["--embed-thumbnail"]
        elif quality != "best":
            cmd += ["-S", f"res:{quality},ext:mp4:m4a"]
    else:
        cmd = engine_command("gallery_dl") + ["--http-timeout", t, "-R", r]
        cmd += ["-G"] if info else ["-d", os.path.join(DOWNLOADS, "gallery")]
        if select and not info:
            cmd += select
        if config and not info:  # правило имён P2
            cmd += ["-c", config]
        if events and not info:  # итог по событиям gallery-dl (см. finish_gallery)
            for ev_name, ev_tag in EVENT_TAGS.items():
                cmd += ["--Print-to-file", f"{ev_name}:{ev_tag}|{{_path}}", events]
        if proxy:
            cmd += ["--proxy", proxy]
    return cmd + [url]


def kill_tree(p):
    """Убивает процесс вместе с дочерними (yt-dlp запускает ffmpeg: без этого он остаётся сиротой и держит файлы)."""
    if p.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           creationflags=pn.NO_WINDOW, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
    if p.poll() is None:
        p.kill()


def run(cmd, tool, first=None, skip_json=False, events=None, progress=None):
    """Запуск движка. Полный вывод нужен для метаданных, для загрузки хватит хвоста лога."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    env["PATH"] = BIN + os.pathsep + env.get("PATH", "")
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace", env=env, creationflags=pn.NO_WINDOW) as p:
        with Watchdog(p, kill_tree, first=first, stall=180 if tool == "gallery" else 150,
                      post_stall=POST_STALL, events=events) as watch:
            emit_event("download_started", tool=tool)
            text, files, storm = _read_output(p, watch, tool, first, skip_json, progress)
            p.wait()
    if storm or watch.timed_out:
        reason = ("сетевые ошибки на каждом файле" if storm else f"нет прогресса {watch.timed_out} с")
        msg = f"ERROR: stalled, timed out: {reason}, " + ("маршрут прерван" if storm else "загрузка прервана")
        print(msg)
        emit_event("completed", rc=1, files=files, error="storm" if storm else "stalled")
        return 1, text + "\n" + msg, files
    emit_event("completed", rc=p.returncode, files=files)
    return p.returncode, text, files


def _read_output(p, watch, tool, first, skip_json, progress):
    lines = [] if tool == "info" else OutputTail()
    gui = os.environ.get("ROUTEDL_GUI") == "1"
    files = errors = done = 0
    last_report = time.monotonic()
    storm = False
    for line in p.stdout:
        fields = progress_fields(line) if tool == "yt" else None
        if not (gui and fields) and not (skip_json and line.startswith(("{", "http", "| "))):
            print(line, end="")
        if fields:
            emit_event("progress", **fields)
        else:
            lines.append(line)
        if progress is not None and URL_LINE.match(line.strip()):
            done += 1
            if time.monotonic() - last_report >= 1:
                last_report = time.monotonic()
                print("[RouteDL-PROGRESS] " + json.dumps({"done": done, "of": progress.get("of")}), flush=True)
        if line.startswith(POST_MARKS):
            watch.post = True
        elif line.startswith(("[download]", "[info]")):
            watch.post = False
        if line.startswith("[info]") and "preview" in line:
            print("[RouteDL] предупреждение: сайт отдаёт только 30-секундный фрагмент этого трека "
                  "(полная запись платная или закрытая)", flush=True)
        is_file = bool(FILE_RE.match(line))
        files += is_file
        if tool == "gallery" and first is not None and "][error]" in line.lower() and NET_RE.search(line):
            errors += 1
            if net_storm(errors, files):
                storm = True
                kill_tree(p)
                break
        advanced = (is_file or line.startswith("# ")) if tool == "gallery" else line.startswith("[download]")
        if tool != "gallery" or advanced:
            watch.touch(advanced)
    return ("".join(lines) if tool == "info" else lines.text()), files, storm


EVENT_DIR = os.path.join(tempfile.gettempdir(), "routedl_events")
EVENT_TAGS = {"prepare": "P", "after": "A", "skip": "S", "error": "E"}
NAMES_CACHE_DIR = os.path.join(tempfile.gettempdir(), "routedl_names")  # планы имён галерей (P2), сутки


def new_event_log(folder):
    """Путь нового, ещё не существующего файла событий (свежий на каждое задание). Старые файлы (больше суток) удаляются."""
    os.makedirs(folder, exist_ok=True)
    try:
        for f in os.listdir(folder):
            p = os.path.join(folder, f)
            if f.startswith(("events_", "names_")) and time.time() - os.path.getmtime(p) > 86400:
                os.remove(p)
    except OSError:
        pass
    while True:
        p = os.path.join(folder, f"events_{os.getpid()}_{time.time_ns()}_{random.randrange(10 ** 6)}.log")
        if not os.path.exists(p):
            return p


def drop_log(path):
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def parse_events(text):
    """Строки «P|…» (prepare, открывает элемент), «A|путь» (сохранён), «S|путь» (пропущен), «E|путь» (ошибка файла).
    Возвращает (элементы, число итоговых событий без элемента). Путь prepare не используется: это каталог или путь предыдущего файла."""
    items, orphans = [], 0
    for line in text.splitlines():
        tag, sep, path = line.partition("|")
        if not sep or tag not in ("P", "A", "S", "E"):
            continue
        if tag == "P":
            items.append({"ev": []})
        elif items:
            items[-1]["ev"].append((tag, path.rstrip("\r")))
        else:
            orphans += 1
    return items, orphans


def _file_size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def classify_events(items, selected, exists=os.path.isfile, size=_file_size, norm=os.path.normcase):
    """Итог по элементам. Источник истины: итоговое событие элемента (последнее из A/S/E) и его путь.
    saved: A и файл есть, размер больше 0. skipped_collision: один итоговый путь у нескольких элементов (первый A остаётся saved).
    skipped_existing: S, путь только у одного элемента. failed: E с установленным путём файла (не каталог, не пусто).
    unconfirmed: нет итогового события, A без файла, E без пути, а также выбранное, для чего не было даже prepare.
    Ошибки из текстового вывода сюда не входят: надёжной привязки к элементу у них нет."""
    res = dict(saved=0, skipped_existing=0, skipped_collision=0, failed=0, unconfirmed=0)
    term = [it["ev"][-1] if it["ev"] else None for it in items]
    groups = {}
    for t in term:
        if t and t[0] in ("A", "S") and t[1]:
            groups[norm(t[1])] = groups.get(norm(t[1]), 0) + 1
    saved = set()
    for t in term:
        if t is None:
            res["unconfirmed"] += 1
            continue
        tag, path = t
        key = norm(path) if path else ""
        if tag == "A":
            if not path or not exists(path) or size(path) <= 0:
                res["unconfirmed"] += 1
            elif key in saved:
                res["skipped_collision"] += 1
            else:
                saved.add(key)
                res["saved"] += 1
        elif tag == "S":
            if not path:
                res["unconfirmed"] += 1
            elif groups[key] >= 2:
                res["skipped_collision"] += 1
            else:
                res["skipped_existing"] += 1
        elif path and not path.endswith(("/", "\\")):
            res["failed"] += 1
        else:
            res["unconfirmed"] += 1
    res["unconfirmed"] += max(0, selected - len(items))
    return res


def result_exit(res, selected):
    """0 только если каждый выбранный элемент сохранён или штатно пропущен как уже существующий, иначе 7."""
    ok = (res["failed"] == 0 and res["skipped_collision"] == 0 and res["unconfirmed"] == 0
          and res["saved"] + res["skipped_existing"] == selected)
    return 0 if ok else 7


def count_done(path):
    """Сколько итоговых событий A/S уже записано (для сторожевого таймера: prepare прогрессом не считается)."""
    return EventCounter(path).read()


def fresh_events(cmd, old, ctx):
    """Для повторного прохода: новый файл событий, старый удаляется."""
    if not old:
        return cmd, old
    new = new_event_log(EVENT_DIR)
    drop_log(old)
    ctx["events_log"] = new
    return [new if x == old else x for x in cmd], new


def finish_gallery(ctx, rc):
    """Итог загрузки галереи по событиям: печатает [RouteDL-RESULT], при rc 0 и неполном результате возвращает 7.
    Расчёт идёт после лестницы маршрутов: код 7 не запускает повторный подбор маршрута."""
    path = ctx.get("events_log")
    if not path:
        return rc
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        text = ""
    items, _orphans = parse_events(text)
    selected = len(sel.expand_select(ctx["select"][1])) if ctx.get("select") else len(items)
    res = classify_events(items, selected)
    print("[RouteDL-RESULT] " + json.dumps(dict(res, selected=selected), ensure_ascii=False), flush=True)
    drop_log(path)
    ctx["events_log"] = None
    if rc == 0 and result_exit(res, selected) == 7:
        log(f"результат неполный: сохранено {res['saved']}, уже было {res['skipped_existing']}, "
            f"пропущено из-за одинаковых имён {res['skipped_collision']}, не удалось {res['failed']}, "
            f"не подтверждено {res['unconfirmed']} из {selected}")
        if res["skipped_collision"]:
            log("у файлов совпали имена, сохранён только первый из группы; повторная загрузка этого не исправит")
        return 7
    return rc


NAMES_PROBE_TIMEOUT = 300


def plan_key(url):
    """По URL ищем план, совпадение проверяем по подписи списка при её наличии."""
    return "u:" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def probe_names(ctx, proxy):
    """Холостой проход по ВСЕЙ галерее: итоговые пути и ключи без загрузки. None, если проход не удался.
    Каталог пустой и временный: уже скачанные файлы не превращают события «after» в «skip»."""
    ev = new_event_log(EVENT_DIR)
    tmp = tempfile.mkdtemp(prefix="routedl_probe_")
    cmd = engine_command("gallery_dl") + ["--http-timeout", "25" if proxy else "8", "-R", "3" if proxy else "1",
           "-d", tmp, "--print-to-file", nm.PROBE_EVENT, ev]
    if proxy:
        cmd += ["--proxy", proxy]
    try:
        try:
            # Данные идут в файл событий; stdout не нужен даже для большой галереи.
            r = subprocess.run(cmd + [ctx["url"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=NAMES_PROBE_TIMEOUT, creationflags=pn.NO_WINDOW,
                               env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
        except (OSError, subprocess.TimeoutExpired):
            return None
        try:
            with open(ev, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            text = ""
        entries = nm.parse_probe(text)
        if r.returncode != 0:
            return None  # неполный проход не кэшируем: план может быть неполным
        return nm.make_plan(entries)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        drop_log(ev)


def names_plan(ctx, proxy):
    """План имён галереи: из кэша (сутки) или холостым проходом. Неудача не кэшируется."""
    if ctx.get("direct_image"):
        return nm.make_plan([])  # в одном файле нет совпадений имён
    if ctx.get("names_plan") is not None:
        return ctx["names_plan"]
    key = plan_key(ctx["url"])
    sig = ctx.get("expect_sig")
    if ctx.get("info") and ctx.get("info_text"):
        info = gallery_info(ctx.get("entries_text", ""), ctx["info_text"])
        sig = info.get("sig")
        ctx["gallery_info"] = info
    plan = None if ctx.get("refresh") else nm.cache_get(NAMES_CACHE_DIR, key)
    if plan is not None and (not nm.valid_plan(plan) or sig and plan.get("sig") != sig):
        plan = None
    if plan is None:
        plan = probe_names(ctx, proxy)
        if plan is not None:
            if sig:
                plan["sig"] = sig
            try:
                nm.cache_put(NAMES_CACHE_DIR, key, plan)
            except OSError:
                pass
    ctx["names_plan"] = plan
    return plan


def names_setup(ctx, proxy):
    """Правило имён для загрузки: путь файла настроек для gallery-dl (-c) или None."""
    plan = names_plan(ctx, proxy)
    if plan is None:
        log("имена файлов: план не получен, загрузка без переименования")
        return None
    if plan["rule"]:
        log(f"имена файлов: одинаковые имена у {plan['lost']} файлов, добавляю к именам ключ {plan['key']}")
        os.makedirs(EVENT_DIR, exist_ok=True)
        return nm.write_settings(os.path.join(EVENT_DIR, f"names_{os.getpid()}_{time.time_ns()}.json"), plan["rule"])
    if plan["warnings"]:
        log(f"имена файлов: из-за одинаковых имён не сохранятся {plan['lost']} файлов (нет уникального ключа), "
            f"сохранится только первый из группы")
    return None


def list_sig(ctx, proxy, first):
    """Подпись текущего списка галереи в режиме ожидаемой подписи: (подпись, rc, текст).
    Полным считается только список при коде 0 (оборванный список выглядит целым). Пустой список даёт подпись ""."""
    if ctx.get("direct_image"):
        return sg.make_sig("r", [ctx["url"]]), 0, ctx["url"]
    mode = ctx["sig_mode"]
    cmd = build_cmd("gallery", ctx["url"], proxy, None, False, ctx["quality"], info=True)
    if mode == "c":
        cmd = [x if x != "-G" else "-g" for x in cmd]
    rc, text, _files = run(cmd, "info", first, skip_json=True)
    if rc != 0:
        return None, rc, text
    urls = url_list(text)
    return (sg.make_sig(mode, urls) if urls else ""), 0, text


def run_job(ctx, proxy):
    first = None if ctx.get("final") else FIRST_STALL
    if ctx["info"]:
        if ctx.get("direct_image"):
            # У directlink списки -g и -G состоят из исходной ссылки. Получать их
            # и правила имён тремя дополнительными запусками gallery-dl не нужно.
            status = probe_origin(ctx["url"], proxy, 8 if proxy else 4, follow=True)
            if status is None or not 200 <= status < 300 or status in (204, 205):
                error = f"ERROR: HTTP Error {status}" if status else "ERROR: unable to connect"
                print(error, flush=True)
                return 1, error
            ctx["gallery_info"] = gallery_info(ctx["url"], ctx["url"])
            return 0, ""
        cmd = build_cmd(ctx["tool"], ctx["url"], proxy, None, False, ctx["quality"], info=True)
        prog = None
        if ctx["tool"] == "gallery":  # сначала короткий запрос: элементы страницы (число для прогресса и подпись), затем файлы
            entries = ctx.get("g_text") if ctx.get("g_proxy") == proxy else None
            if not entries:
                status, entries, _ = run(["-g" if x == "-G" else x for x in cmd], "info", first, skip_json=True)
                if status:
                    entries = ""  # оборванный список нельзя использовать для выбора по номерам
            ctx["entries_text"] = entries
            prog = {"of": len(url_list(ctx["entries_text"])) or None}
        rc, text, files = run(cmd, "info", first, skip_json=True, progress=prog)
        ctx["info_text"] = text
        if ctx["tool"] == "yt" and rc == 0:
            ctx["media_info"] = summarize_info(text)
            if ctx["media_info"] is None:
                error = "ERROR: yt-dlp returned no usable metadata"
                print(error, flush=True)
                return 1, error
        if ctx["tool"] == "gallery" and rc == 0:
            names_plan(ctx, proxy)  # план имён для --info; кэш общий с загрузкой
        return rc, text
    chunk = ctx["tool"] == "yt" and not ctx["audio"]
    drop_log(ctx.get("events_log"))
    ctx["events_log"] = None
    if ctx["tool"] == "gallery" and ctx.get("expect_sig"):  # защита от изменения галереи: список до загрузки
        sig, rc0, text0 = list_sig(ctx, proxy, first)
        if rc0 != 0:
            return rc0, text0
        if sig != ctx["expect_sig"]:
            ctx["sig_changed"] = "before"
            return 6, ""
    ev = new_event_log(EVENT_DIR) if ctx["tool"] == "gallery" else None
    ctx["events_log"] = ev
    drop_log(ctx.get("names_cfg"))
    cfg = ctx["names_cfg"] = names_setup(ctx, proxy) if ctx["tool"] == "gallery" else None
    cmd = build_cmd(ctx["tool"], ctx["url"], proxy, ctx["audio"], ctx["cover"], ctx["quality"],
                    playlist=ctx["playlist"], chunk=chunk, select=ctx.get("select"), events=ev, config=cfg)
    rc, text, files = run(cmd, ctx["tool"], first, events=ev)
    if ev and rc != 0 and re.search(r"unrecognized arguments|--Print-to-file", text):
        log("эта версия gallery-dl не поддерживает события: итог по файлам недоступен")
        drop_log(ev)
        ev = ctx["events_log"] = None
        cmd = build_cmd(ctx["tool"], ctx["url"], proxy, ctx["audio"], ctx["cover"], ctx["quality"],
                        playlist=ctx["playlist"], chunk=chunk, select=ctx.get("select"), config=cfg)
        rc, text, files = run(cmd, ctx["tool"], first)
    if chunk and "Conflicting range" in text:
        log("поток HLS несовместим с докачкой кусками: повторяю без неё")
        cmd = build_cmd(ctx["tool"], ctx["url"], proxy, ctx["audio"], ctx["cover"], ctx["quality"],
                        playlist=ctx["playlist"], chunk=False, force=True)
        rc, text, files = run(cmd, ctx["tool"], first)
    passes = 1
    while (rc != 0 and ctx["tool"] == "gallery" and files > 0 and passes < 3
           and "Failed to download" in text and failure_kind(text) not in ("stop_http", "unavailable", "disk")):
        passes += 1
        log(f"докачка пропущенных файлов (проход {passes})")
        cmd, ev = fresh_events(cmd, ev, ctx)
        rc, text, files = run(cmd, ctx["tool"], first, events=ev)
    if rc != 0 and ctx["tool"] == "yt" and ctx.get("final") and failure_kind(text) == "net":
        log("последний маршрут не справился: повторяю осторожно (1 поток, таймаут 30 с)")
        gentle = cmd[:-1] + ["-N", "1", "--socket-timeout", "30", "--retries", "3", "--extractor-retries", "3"] + cmd[-1:]
        rc, text, files = run(gentle, ctx["tool"], first)
    if rc == 0 and ctx["tool"] == "gallery" and ctx.get("expect_sig"):  # список после загрузки
        sig, rc1, _text = list_sig(ctx, proxy, first)
        if rc1 != 0:
            log("галерея: не удалось перепроверить список после загрузки")
        elif sig != ctx["expect_sig"]:
            ctx["sig_changed"] = "after"
    return rc, text


def hosts_ok(ctx, proxy):
    """Галерея: открываются ли на этом маршруте хосты страницы и реальных файлов. Хосты ищутся один раз за прогон.
    Пустой результат поиска значит «неизвестно», а не «хостов нет»."""
    if ctx["tool"] != "gallery" or ctx.get("direct_image"):
        return True
    can = bool(ctx.get("url"))
    if can and "hosts" not in ctx:
        found = gdl_hosts(ctx, proxy, ["-g"])
        if found:
            ctx["hosts"] = found
    bad = bad_hosts(ctx.get("hosts") or {}, proxy)
    if not bad and can and ctx.get("hosts") and not ctx.get("media_done"):
        ctx["media_done"] = True
        checked = ctx["hosts"].copy()
        ctx["hosts"].update(gdl_hosts(ctx, proxy, ["-G", "--child-range", "1-3"]))
        ctx["hosts"] = dict(list(ctx["hosts"].items())[:HOST_LIMIT])
        # Пробы с тем же адресом только что успешно завершились.
        bad = bad_hosts({h: u for h, u in ctx["hosts"].items() if checked.get(h) != u}, proxy)
    ctx["bad_hosts"] = bad
    return not bad


def discover_via(ctx, proxy):
    """Через найденный обход добирает хосты, которых ещё не знаем.
    True, если среди новых есть неоткрывшиеся (тогда нужен повторный подбор стратегии)."""
    if ctx.get("direct_image"):
        return False
    fresh = "hosts" not in ctx
    if fresh:
        found = gdl_hosts(ctx, proxy, ["-g"])
        if found:
            ctx["hosts"] = found
    if ctx.get("media_done") or not ctx.get("hosts"):
        return False
    ctx["media_done"] = True
    before = set() if fresh else set(ctx["hosts"])
    ctx["hosts"].update(gdl_hosts(ctx, proxy, ["-G", "--child-range", "1-3"]))
    ctx["hosts"] = dict(list(ctx["hosts"].items())[:HOST_LIMIT])
    new = {h: u for h, u in ctx["hosts"].items() if h not in before}
    return bool(new and bad_hosts(new, proxy))


def rung_direct(ctx):
    # Для прямой ссылки движок уже обратится к файлу. У CDN корень сайта
    # может быть недоступен даже при рабочем адресе медиа.
    direct_file = ctx.get("direct_image") or (
        ctx["tool"] == "yt" and urlsplit(ctx.get("url", "")).path.lower().endswith(_MEDIA_EXTENSIONS)
    )
    if not direct_file and probe_origin(ctx["origin"], None, 4) is None:
        log("напрямую: нет соединения с сайтом")
        return "skip", None, None
    if not hosts_ok(ctx, None):
        log(f"хост {', '.join(ctx['bad_hosts'])} недоступен напрямую")
        return "skip", None, None
    rc, text = run_job(ctx, None)
    return "ran", rc, text


def rung_dpi(ctx):
    if not os.path.exists(CIADPI):
        log("ciadpi.exe не найден, пропускаю DPI-обход")
        return "skip", None, None
    miss = []
    for attempt in (0, 1):
        proc, strat, code, port = find_strategy(ctx["domain"], ctx["origin"], ctx.get("hosts"), miss)
        if not proc:
            log("ни одна стратегия не сработала")
            return "skip", None, None
        proxy = f"socks5h://127.0.0.1:{port}"
        if attempt == 0 and ctx["tool"] == "gallery" and ctx.get("url") and discover_via(ctx, proxy):
            proc.kill()
            proc.wait()
            continue
        break
    ctx["strategy"] = strat
    ctx["bad_hosts"] = list(miss)  # то, что показал выбор стратегии, без новой пробы
    try:
        rc, text = run_job(ctx, proxy)
        return "ran", rc, text
    finally:
        proc.kill()
        proc.wait()


def rung_proxy(ctx):
    dpi = None
    if ctx["chain"]:
        if not os.path.exists(CIADPI):
            log("нужен ciadpi.exe для цепочки, пропускаю узлы")
            return "skip", None, None
        log("узлы через DPI-обход")
        dpi, strat, code, port = find_strategy(ctx["domain"], ctx["origin"])
        if not dpi:
            log("DPI-обход не поднялся, узлы недоступны")
            return "skip", None, None
        ctx["strategy"] = strat
        CHAIN["port"] = port
        pn.build_config = chained_build
    try:
        node, responded = None, 0
        for force in ((True,) if ctx["refresh"] else (False, True)):
            alive = refresh_alive(ctx["chain"], force)
            node, responded = pick_node(alive, ctx["origin"], ctx["want_foreign"]) if alive else (None, 0)
            if node or responded:
                break
        if not node:
            log("ни один узел не открывает этот сайт")
            return "skip", None, None
        proc, port, path, cc = node
        if cc == "?":
            cc = probe_country(f"socks5h://127.0.0.1:{port}")
        ctx["cc"] = cc
        try:
            log(f"выбран узел (порт {port}, выход: {cc})")
            rc, text = run_job(ctx, f"socks5h://127.0.0.1:{port}")
            return "ran", rc, text
        finally:
            proc.kill()
            proc.wait()
            try:
                os.remove(path)
            except OSError:
                pass
    finally:
        pn.build_config = ORIG_BUILD
        if dpi:
            dpi.kill()
            dpi.wait()


RUNGS = {"direct": rung_direct, "dpi": rung_dpi, "proxy": rung_proxy}


def ladder(seq, start, ctx):
    net_blocked = False
    i = start
    while i < len(seq):
        step = seq[i]
        ctx["final"] = (i == len(seq) - 1) and start == 0  # у кэшированного маршрута есть откат на прямой
        log(f"маршрут: {LABEL[step]}")
        if step == "dpi":
            net_blocked = True
        if step == "proxy":
            ctx["chain"] = ctx["force_chain"] or net_blocked or ctx["cached_chain"]
        t_rung = time.monotonic()
        st, rc, text = RUNGS[step](ctx)
        # Успешный --info бывает большим: разбор ошибок нужен только при сбое.
        why = failure_kind(text or "") if rc else None
        trace_error = {"stop_http": "http", "unavailable": "other"}.get(why, why)
        ctx["trace"].append({"rung": step, "status": st, "rc": rc, "sec": round(time.monotonic() - t_rung, 1),
                             "strategy": ctx.pop("strategy", None),
                             "chain": ctx["chain"] if step == "proxy" else None,
                             "cc": ctx.pop("cc", None), "err": trace_error})
        if st == "skip":
            if step == "direct":
                net_blocked = True
            i += 1
            continue
        if rc == 0:
            return 0, step, (ctx["chain"] if step == "proxy" else False)
        if why == "disk":
            log("закончилось место на диске: освободите место и повторите (скачанное сохранится)")
            return 5, step, False
        if why in ("stop_http", "unavailable"):
            ctx["perm"] = True
            if why == "unavailable":
                log("ролик недоступен на самом сайте: смена маршрута не поможет")
            return rc, step, False
        if why == "http":
            ctx["want_foreign"] = True
            if "proxy" in seq and step != "proxy":
                log("сайт отказал по IP или стране, пробую узлы")
                i = seq.index("proxy")
                continue
            if "proxy" not in seq:
                log("сайт отказал по IP или стране; резервные узлы выключены (включаются флагом --nodes)")
            return rc, step, False
        if why == "net" and i + 1 < len(seq):
            if step == "direct":
                net_blocked = True
            i += 1
            continue
        return rc, step, False
    return 1, None, False


def summarize_info(text):
    """Сжимает вывод yt-dlp -J до того, что нужно окну."""
    data = None
    for line in reversed(text.splitlines()):
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except (ValueError, RecursionError):
                continue
            break
    if not isinstance(data, dict):
        return None
    out = {"tool": "yt", "title": data.get("title"),
           "uploader": data.get("uploader") or data.get("channel"), "duration": data.get("duration")}
    if data.get("_type") in ("playlist", "multi_video"):
        entries = data.get("entries")
        count = data.get("playlist_count")
        if type(count) is not int or count < 1:
            count = len(entries) if isinstance(entries, list) else 0
        out["playlist"] = {"count": count}
        return out
    raw_formats = data.get("formats")
    fmts = [f for f in raw_formats if isinstance(f, dict)] if isinstance(raw_formats, list) else [data]
    # У прямых ссылок yt-dlp часто знает тип потока, но не кодек. В частности,
    # WAV, OGG и M4A приходят с vcodec=none, audio_ext и без acodec.
    video = [f for f in fmts if f.get("vcodec") != "none" and
             (f.get("vcodec") or f.get("video_ext") not in (None, "none") or type(f.get("height")) is int)]
    out["has_video"] = bool(video)
    out["heights"] = sorted({f["height"] for f in video if type(f.get("height")) is int and f["height"] > 0},
                            reverse=True)
    has_audio = [f for f in fmts if f.get("acodec") != "none" and
                 (f.get("acodec") or f.get("audio_ext") not in (None, "none") or f.get("vcodec") == "none")]
    pool = [f for f in has_audio if f.get("vcodec") == "none"] or has_audio
    if pool:
        best = pool[-1]  # то, что выберет yt-dlp для «ba/b»: последний в его порядке сортировки
        out["audio"] = {"codec": str(best.get("acodec") or "").split(".")[0].lower(),
                        "abr": round(number(best.get("abr") or best.get("tbr"), 0, 0, 10 ** 6)),
                        "ext": best.get("ext") or best.get("audio_ext")}
    return out


def url_list(text):
    """Адреса из вывода gallery-dl -g/-G по порядку (префикс «| », шум и не-http строки отбрасываются)."""
    return [m.group(1) for m in (URL_LINE.match(l.strip()) for l in text.splitlines()) if m]


def gallery_info(entries_text, files_text, limit=sel.MAX_ITEMS):
    """Контракт галереи для окна. entries = список -g (элементы страницы), files = список -G (реальные файлы).
    granularity "file": элементов столько же, сколько файлов, выбор по номерам возможен;
    иначе "all" (контейнер или недоступные элементы): только вся галерея.
    select: "child-range" для вложенных (-g не равен -G), "range" для плоских."""
    entries, files = url_list(entries_text), url_list(files_text)
    nested = bool(entries) and entries != files
    truncated = len(files) > limit or len(entries) > limit
    mode = "file" if files and len(entries) == len(files) and not truncated else "all"
    out = {"tool": "gallery", "entries": len(entries), "count": len(files) or None, "granularity": mode,
           "select": "child-range" if nested else "range", "truncated": truncated}
    if mode == "file":  # обрезанный список даёт режим «вся галерея»: ни items, ни подписи
        out["items"] = files
        out["sig"] = sg.make_sig("c", entries) if nested else sg.make_sig("r", files)
    return out


def write_report(ctx, domain, rc, start):
    rec = {"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "domain": domain, "tool": ctx["tool"],
           "ok": rc == 0, "rc": rc, "sec": round(time.monotonic() - T0), "start": start, "trace": ctx["trace"]}
    append_record(REPORT, rec, keep=500)


def versions():
    from importlib.metadata import version
    out = []
    for n in ("yt-dlp", "gallery-dl"):
        try:
            out.append(f"{n} {version(n)}")
        except Exception:
            pass
    return ", ".join(out)


def report_salt():
    """Случайная соль установки (в routedl.json): без неё хеш короткого домена подбирается перебором за секунды."""
    salt = load_cfg().get("salt")
    if not salt:
        salt = os.urandom(16).hex()
        save_cfg(salt=salt)
    return salt


def print_report(redact, n=15):
    rows = read_records(REPORT, n, valid_record)
    if not rows:
        print("отчёт пуст: сначала выполните несколько загрузок")
        return
    salt = report_salt() if redact else None
    hint = "Домены и время запуска скрыты." if redact else "Для публикации используйте --redact."
    print(f"RouteDL {__version__}: отчёт ({versions()}). {hint}")
    for row in rows:
        print(format_record(row, salt, STRATEGIES))


def net_ok(host=None):
    """Есть ли хоть какая-то связь с интернетом. Ошибаться можно только в сторону «есть»: ложный отказ
    блокирует все загрузки, поэтому хватает любого успеха: системный DNS, TCP к публичным DNS (порт 53),
    TCP к самому сайту."""
    if os.environ.get("ROUTEDL_FORCE_OFFLINE"):  # для автотестов
        return False

    def dns():
        try:
            socket.getaddrinfo("ya.ru", 443)
            return True
        except OSError:
            return False

    def tcp(addr):
        try:
            socket.create_connection(addr, timeout=3).close()
            return True
        except OSError:
            return False

    probes = [dns] + [(lambda a=a: tcp(a)) for a in (("77.88.8.8", 53), ("8.8.8.8", 53), ("1.1.1.1", 53), ("9.9.9.9", 53))]
    if host:
        probes.append(lambda: tcp((host, 443)))
    with ThreadPoolExecutor(len(probes)) as ex:
        return any(ex.map(lambda f: f(), probes))


SELFTEST = ["youtube.com", "soundcloud.com", "vk.com", "github.com", "cloudflare.com"]


def selftest():
    """Быстрая проверка сети без загрузок: что открывается напрямую, где помогает обход."""
    print(f"RouteDL selftest ({versions()})", flush=True)
    if not net_ok():
        log("нет подключения к интернету или не работает сеть")
        return 3
    for d in SELFTEST:
        origin = f"https://{d}/"
        if probe_origin(origin, None, 5) is not None:
            res = "открывается напрямую"
        elif not os.path.exists(CIADPI):
            res = "закрыт (нет ciadpi.exe)"
        else:
            proc, strat, _code, _port = find_strategy(d, origin)
            if proc:
                proc.kill()
                proc.wait()
            res = f"помогает обход: {strat}" if proc else "закрыт, ни одна стратегия не помогла"
        print(f"{d:18} {res}", flush=True)
    return 0


def thumbs_info(ctx, res, step):
    """Поле thumbs для --info (только с --with-thumbs). Вложенная галерея: сами файлы, лишних запросов нет.
    Плоская: один вызов gallery-dl -j на маршруте, которым получены сведения. Маршрут «узлы» и любые сбои: поля нет."""
    if step not in ("direct", "dpi") or res.get("granularity") != "file":
        return
    if ctx.get("direct_image"):
        res["thumbs"] = [ctx["url"]]
        return
    msgs, proxy, proc = [], None, None
    if res.get("select") == "range":
        if step == "dpi":
            strategy = load_json(DPI_CACHE, {}).get(ctx["domain"])
            if strategy not in STRATEGIES:
                return
            proc = start_dpi(strategy, DPI_PORT + 600) if strategy and os.path.exists(CIADPI) else None
            if not proc:
                return
            proxy = f"socks5h://127.0.0.1:{DPI_PORT + 600}"
        try:
            cmd = engine_command("gallery_dl") + ["--http-timeout", "25" if proxy else "8", "-R", "1", "-j"]
            if proxy:
                cmd += ["--proxy", proxy]
            try:
                r = subprocess.run(cmd + [ctx["url"]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=120, creationflags=pn.NO_WINDOW,
                                   env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
                msgs = th.parse_j(r.stdout) if r.returncode == 0 else []
            except (OSError, subprocess.TimeoutExpired):
                msgs = []
        finally:
            if proc:
                proc.kill()
                proc.wait()
    th.attach_thumbs(res, msgs)


def thumbs_mode(url):
    """Долгоживущий процесс миниатюр: запросы {"get": [...]} и {"drop": [...]} по строкам stdin, ответы [RouteDL-THUMB] в stdout.
    Лестница маршрутов не запускается: маршрут берётся из кэшей ядра, ciadpi поднимается на порту DPI_PORT + 600."""
    domain = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    kind, strategy = th.choose_route(load_json(CACHE, {}), load_json(DPI_CACHE, {}), domain, time.time(), CACHE_TTL)
    proc, proxy, timeout = None, None, th.TIMEOUT_DIRECT
    if kind == "dpi":
        port = DPI_PORT + 600
        proc = start_dpi(strategy, port) if strategy in STRATEGIES and os.path.exists(CIADPI) else None
        if proc:
            proxy, timeout = f"socks5h://127.0.0.1:{port}", th.TIMEOUT_DPI
        else:
            kind, strategy = "off", "dpi"
    if kind == "off":
        print(th.format_line({"off": strategy}), flush=True)
        return 0
    folder = os.path.join(tempfile.gettempdir(), "routedl_thumbs")
    th.purge_old(folder)
    svc = th.ThumbService(lambda u, cancel: th.fetch_thumb(u, url, folder, proxy=proxy, timeout=timeout, cancel=cancel),
                          lambda obj: print(th.format_line(obj), flush=True))
    print(th.format_line({"ready": True, "route": kind}), flush=True)
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        for line in sys.stdin:
            svc.handle(line)
    finally:
        svc.close()
        if proc:
            proc.kill()
            proc.wait()
    return 0


def main():
    ap = argparse.ArgumentParser(description="RouteDL — загрузка видео, аудио и галерей по ссылке", allow_abbrev=False)
    ap.add_argument("url", nargs="?", help="ссылка на страницу или файл (http/https)")
    ap.add_argument("--version", action="version", version=f"RouteDL {__version__}")
    ap.add_argument("--audio", choices=AUDIO_FORMATS, help="сохранить аудиодорожку в выбранном формате")
    ap.add_argument("--quality", choices=QUALITIES, default="1080", help="предпочтительное разрешение (по умолчанию 1080)")
    ap.add_argument("--route", choices=["auto", "direct", "dpi", "proxy"], default="auto")
    ap.add_argument("--tool", choices=["auto", "yt", "gallery"], default="auto")
    ap.add_argument("--cover", action="store_true", help="встроить обложку (mp3/m4a)")
    ap.add_argument("--chain", action="store_true", help="узлы через DPI-обход (для --route proxy)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--nodes", action=argparse.BooleanOptionalAction, default=CFG.get("nodes") is True,
                    help="разрешить резервные узлы (по умолчанию выключены)")
    ap.add_argument("--info", action="store_true", help="только получить сведения о ролике (для окна)")
    ap.add_argument("--playlist", action="store_true", help="скачать плейлист целиком (по умолчанию только ролик)")
    ap.add_argument("--report", action="store_true", help="показать последние запуски (маршруты, стратегии, тайминги)")
    ap.add_argument("--selftest", action="store_true", help="проверить сеть по нескольким сайтам (без загрузок)")
    ap.add_argument("--redact", action="store_true", help="с --report: скрыть названия сайтов")
    ap.add_argument("--versions", action="store_true", help="показать версии движков и RouteDL")
    ap.add_argument("--select", help="галерея: номера файлов из списка --info, например 1-3,5")
    ap.add_argument("--expect-sig", help="галерея: подпись списка из --info (поле sig), нужна для --select; режим выбора берётся из префикса c: или r:")
    ap.add_argument("--with-thumbs", action="store_true", help="с --info: добавить адреса миниатюр галереи (поле thumbs)")
    ap.add_argument("--thumbs", action="store_true", help="режим миниатюр галереи (для окна): запросы в stdin, ответы [RouteDL-THUMB]")
    a = ap.parse_args()
    if a.report:
        print_report(a.redact)
        return 0
    if a.versions:  # 10: показать версии движков
        print(versions())
        print(f"RouteDL {__version__}")
        return 0
    if a.selftest:
        return selftest()
    if not a.url:
        ap.error("нужна ссылка")
    a.url = normalize_url(a.url)
    if not valid_url(a.url):
        ap.error("нужна одна корректная ссылка http(s) без логина и пароля")
    if a.with_thumbs and not a.info:
        ap.error("--with-thumbs используется только вместе с --info")
    if a.thumbs:
        if a.info or a.select is not None or a.expect_sig is not None or a.audio:
            ap.error("--thumbs не сочетается с другими режимами")
        return thumbs_mode(a.url)
    if a.select is not None and not sel.valid_select(a.select):
        ap.error("--select: формат 1-3,5 (номера с единицы)")
    if a.select is not None and a.expect_sig is None:
        ap.error("--select требует --expect-sig (подпись из --info)")
    if a.expect_sig is not None and a.select is None:
        ap.error("--expect-sig используется только вместе с --select")
    if a.expect_sig is not None and not sg.valid_sig(a.expect_sig):
        ap.error("--expect-sig: формат c:0123456789ab или r:0123456789ab")
    if os.environ.get("ROUTEDL_FORCE_OFFLINE"):
        log("нет подключения к интернету или не работает сеть")
        return 3
    if not a.info:
        try:
            os.makedirs(DOWNLOADS, exist_ok=True)
            free = shutil.disk_usage(DOWNLOADS).free
        except OSError:
            log("папка загрузок недоступна: выберите другую папку")
            return 4
        if free < MIN_FREE:
            log(f"мало места на диске: свободно {free / 2 ** 30:.1f} ГБ, нужно не меньше {MIN_FREE / 2 ** 30:.1f} ГБ")
            return 5

    parsed = urlsplit(a.url)
    host = parsed.hostname.lower()
    domain = host.removeprefix("www.")
    tool = a.tool
    if tool == "auto":
        tool, yt, gd = pick_tool(a.url)
        log(f"движок: {tool} (yt-dlp знает: {yt}, gallery-dl знает: {gd})")
        if not tool:
            log("ни один движок не знает эту ссылку")
            return 2
    if a.select and (tool != "gallery" or a.info):
        ap.error("--select доступен только при загрузке галереи")
    if a.audio and tool != "yt":
        log("--audio работает только с yt-dlp, игнорирую")
        a.audio = None
    if a.info and tool != "yt":
        print('[RouteDL-INFO] {"tool": "gallery", "complete": false}', flush=True)

    ctx = {"tool": tool, "url": a.url, "audio": a.audio, "cover": a.cover, "quality": a.quality,
           "domain": domain, "origin": f"{parsed.scheme}://{parsed.netloc}/", "refresh": a.refresh,
           "direct_image": tool == "gallery" and direct_image(a.url),
           "force_chain": a.chain, "chain": a.chain, "cached_chain": False, "want_foreign": False,
           "trace": [], "strategy": None, "cc": None,
           "info": a.info, "playlist": a.playlist, "info_text": "",
           "select": ([sg.mode_flag(a.expect_sig), a.select] if a.select and tool == "gallery" else None),
           "expect_sig": a.expect_sig if a.select and tool == "gallery" else None,
           "sig_mode": sg.parse_sig(a.expect_sig)[0] if a.expect_sig else None}

    if a.route == "auto":
        seq = ["direct", "dpi"] + (["proxy"] if a.nodes else [])
    else:
        seq = [a.route]
    cache = load_json(CACHE, {})
    entry = cache.get(domain)
    cached, ts = None, 0
    if a.route == "auto" and isinstance(entry, dict) and entry.get("route") in seq:
        now = time.time()
        ts = number(entry.get("ts"), 0, 0, now)
        age = now - ts
        if age < CACHE_TTL and not a.refresh:
            ctx["cached_chain"] = entry.get("chain") is True
            if age < RECHECK:
                cached = entry.get("route")
            else:
                log("запомненный маршрут старше 3 ч, перепроверяю с прямого")
    start = seq.index(cached) if cached in seq else 0

    rc, step, chain = ladder(seq, start, ctx)
    if rc not in (0, 5, 6) and start > 0 and not ctx.get("perm"):
        log("запомненный маршрут не сработал, начинаю с прямого")
        ctx["cached_chain"] = False
        rc, step, chain = ladder(seq, 0, ctx)
    if rc == 0 and a.route == "auto":
        if step == "direct":
            if domain in cache:
                update_json(CACHE, {}, remove=[domain])
        else:
            stamp = ts if cached and step == cached else time.time()
            update_json(CACHE, {domain: {"route": step, "chain": chain, "ts": stamp}})
    # Успешный запрос к самому сайту уже подтверждает связь. Общая диагностика
    # нужна только если до запуска движка не дошёл ни один маршрут.
    if step is None and rc and not net_ok(host):
        log("нет подключения к интернету или не работает сеть")
        rc = 3
    if not a.info and tool == "gallery":
        drop_log(ctx.pop("names_cfg", None))
        rc = finish_gallery(ctx, rc)
        if ctx.get("sig_changed") == "before":
            log("галерея изменилась до начала загрузки: обновите сведения и повторите")
        elif ctx.get("sig_changed") == "after" and rc in (0, 7):
            log("галерея изменилась во время загрузки: проверьте файлы")
            rc = 6
    if a.info and rc == 0:
        res = (ctx.get("media_info") if tool == "yt"
               else ctx.get("gallery_info") or gallery_info(ctx.get("entries_text", ""), ctx.get("info_text", "")))
        plan = ctx.get("names_plan")
        if tool == "gallery" and isinstance(res, dict):
            res["name_key"] = plan["key"] if plan else None
            res["warnings"] = list(plan["warnings"]) if plan else []
        if tool == "gallery" and isinstance(res, dict) and a.with_thumbs and CFG.get("thumbs") is not False:
            thumbs_info(ctx, res, step)
        if isinstance(res, dict):
            res["complete"] = True
        print("[RouteDL-INFO] " + json.dumps(res or {}, ensure_ascii=False), flush=True)
    if step is None and rc not in (0, 3):
        log("сайт не открывается ни одним из маршрутов")
    elif rc not in (0, 5, 6) and ctx.get("bad_hosts") and not ctx.get("perm"):
        log(f"не получено; при проверке не открылись хосты: {', '.join(ctx['bad_hosts'])}")
    if not a.info:
        write_report(ctx, domain, rc, cached)
    log(f"готово, код {rc}")
    return rc


if __name__ == "__main__":
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
