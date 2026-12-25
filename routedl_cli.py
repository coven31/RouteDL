import argparse, hashlib, json, os, random, re, shutil, socket, subprocess, sys, tempfile, threading, time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlsplit

import probe_nodes as pn
import routedl_sel as sel
import routedl_names as nm
import routedl_sig as sg
import routedl_thumbs as th
from routedl_paths import get_data_dir, data_path, ensure_data_dir  # 11: portable / installed data dirs

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
T0 = time.monotonic()  # 4.10: монотонные часы для интервалов


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def save_json(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"  # атомарно: параллельные процессы не портят файл
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except OSError:
            time.sleep(0.1)
    try:
        os.remove(tmp)
    except OSError:
        pass


BASE = os.path.dirname(os.path.abspath(__file__))
__version__ = "0.2.0"  # 10: версия приложения для отображения в GUI
BIN = os.path.join(BASE, "bin")
ensure_data_dir()  # 11: создать data dir
CFG = load_json(data_path("routedl.json"), {})  # 11: конфиг в data dir
if not isinstance(CFG, dict):
    CFG = {}
DOWNLOADS = os.environ.get("ROUTEDL_DOWNLOADS") or CFG.get("downloads") or data_path("downloads")
CIADPI = os.path.join(BIN, "ciadpi.exe")
CACHE = data_path("route_cache.json")  # 11: data dir
DPI_CACHE = data_path("dpi_strategy.json")  # 11: data dir
REPORT = data_path("report.jsonl")  # 11: data dir
LIST_URLS = CFG.get("list_urls") or [
    "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/main/BLACK_VLESS_RUS.txt",
    "https://cdn.jsdelivr.net/gh/igareck/vpn-configs-for-russia@main/BLACK_VLESS_RUS.txt",
]
pn.XRAY = os.path.join(BIN, "xray.exe")
pn.LIST = os.path.join(BASE, "list.txt")
pn.OUT = os.path.join(BASE, "alive.json")
# окно сдвигает порты для запроса сведений, чтобы он не мешал идущей загрузке
PORT_OFF = int(os.environ.get("ROUTEDL_PORT_OFFSET") or 0)
pn.BASE_PORT = 21000 + PORT_OFF
DPI_PORT = 10860 + PORT_OFF
DPI_URL = f"socks5h://127.0.0.1:{DPI_PORT}"  # socks5h: DNS-запросы тоже через прокси
NODE_PORT0 = 21700 + PORT_OFF
CACHE_TTL = 24 * 3600
RECHECK = 3 * 3600  # через столько часов не-прямой маршрут перепроверяется с прямого
FIRST_STALL = 45  # с без первого результата на не-последнем маршруте (сайт отвечает, а файлы нет)
ALIVE_TTL = 3600
WANT_ALIVE = 8
TOP_NODES = int(CFG.get("top_nodes") or 16)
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
MIN_FREE = int(float(CFG.get("min_free_gb") or 2) * 2 ** 30)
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
        if prev or "ERROR" in l or "][error]" in l.lower() or "Got error" in l:
            out.append(l)
        prev = l.strip() == "ERROR:"
    return "\n".join(out)


def wait_port(port, tries=30):
    for _ in range(tries):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
            return True
        except OSError:
            time.sleep(0.15)
    return False


def probe_origin(origin, proxy=None, t=8):
    """Код ответа сайта тем же сетевым стеком, что у yt-dlp/gallery-dl. None = нет соединения."""
    import requests
    try:
        r = requests.get(origin, headers={"User-Agent": UA}, timeout=t, allow_redirects=False,
                         stream=True, proxies={"http": proxy, "https": proxy} if proxy else None)
        code = r.status_code
        r.close()
        return code
    except Exception:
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
    path = os.path.join(BASE, "alive_chain.json" if chain else "alive.json")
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
        path = os.path.join(BASE, f"node_{port}.json")
        save_json(path, cfg)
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
URL_LINE = re.compile(r"^(?:\|\s*)*(https?://\S+)")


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
    t = 6 if proxy else 4
    with ThreadPoolExecutor(max(len(items), 1)) as ex:
        good = list(ex.map(lambda hu: any(probe_origin(hu[1], proxy, t) is not None for _ in range(2)), items))
    return {h for (h, _), g in zip(items, good) if g}


def bad_hosts(hosts, proxy):
    ok = hosts_pass(proxy, hosts)
    return [h for h in hosts if h not in ok]


def gdl_hosts(ctx, proxy, flag):
    """Хосты из вывода gallery-dl с ключом flag (-g: адреса страницы; -G --child-range 1-3: реальные файлы первых трёх)."""
    cmd = [sys.executable, "-m", "gallery_dl", "--http-timeout", "25" if proxy else "8", "-R", "1"] + flag
    if proxy:
        cmd += ["--proxy", proxy]
    try:
        r = subprocess.run(cmd + [ctx["url"]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, creationflags=pn.NO_WINDOW,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if flag == ["-g"] and url_list(r.stdout):  # список элементов пригодится окну без повторного запроса
        ctx["g_text"] = r.stdout
    return hosts_from_urls(r.stdout, HOST_LIMIT)


def find_strategy(domain, origin, hosts=None, miss_out=None):
    """Возвращает (процесс, стратегия, код ответа, порт) или (None, None, None, None).
    hosts {хост: образец адреса}: лучшей считается стратегия, открывающая и сайт, и эти хосты (до 4)."""
    hosts = dict([(h, u) for h, u in (hosts or {}).items() if h != domain][:4])
    cache = load_json(DPI_CACHE, {})
    saved = cache.get(domain)
    last = cache.get("*")  # последняя удачная стратегия для любого домена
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
                    cache["*"] = saved
                    save_json(DPI_CACHE, cache)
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
    cache[domain] = best["s"]
    cache["*"] = best["s"]
    save_json(DPI_CACHE, cache)
    log(f"стратегия: {best['s']} (подошло {len(res)} из {len(cands)})")
    if miss_out is not None:
        miss_out[:] = miss
    if miss:
        log(f"хосты, которые эта стратегия не открывает: {', '.join(miss)}")
    return best["p"], best["s"], best["code"], best["port"]


def pick_tool(url):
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
        if info:
            cmd = [sys.executable, "-m", "yt_dlp", "--no-colors", "-J", "--flat-playlist", "--no-playlist",
                   "--socket-timeout", t, "--retries", r, "--extractor-retries", r]
            if proxy:
                cmd += ["--proxy", proxy]
            return cmd + [url]
        root = os.path.join(DOWNLOADS, "audio" if audio else "video")
        if playlist:
            out = os.path.join(root, "%(playlist_title)s", "%(playlist_index)03d - %(title)s [%(id)s].%(ext)s")
        else:
            out = os.path.join(root, "%(title)s [%(id)s].%(ext)s")
        cmd = [sys.executable, "-m", "yt_dlp", "--no-colors", "--newline", "--progress-delta", "1",
               "--ffmpeg-location", BIN, "-o", out, "-N", "4",
               "--abort-on-unavailable-fragments",  # иначе недостающие куски молча пропускаются, файл выходит обрезанным
               "--yes-playlist" if playlist else "--no-playlist",
               "--socket-timeout", t, "--retries", r, "--extractor-retries", r]
        if chunk and not audio:
            cmd += ["--http-chunk-size", "10M"]  # против ограничения скорости на одно соединение
        if force:
            cmd += ["--force-overwrites"]
        if playlist:  # повторная загрузка того же плейлиста докачивает только новое
            cmd += ["--download-archive", os.path.join(DOWNLOADS, "archive_audio.txt" if audio else "archive_video.txt")]
        if audio:
            cmd += ["-f", "ba/b", "-x", "--audio-format", audio, "--audio-quality", "0", "--embed-metadata"]
            if cover and audio in ("mp3", "m4a"):
                cmd += ["--embed-thumbnail"]
        elif quality != "best":
            cmd += ["-S", f"res:{quality},ext:mp4:m4a"]
        extra = os.environ.get("ROUTEDL_YT_EXTRA")  # только для диагностики: доп. ключи yt-dlp (последний выигрывает)
        if extra:
            cmd += extra.split()
    else:
        cmd = [sys.executable, "-m", "gallery_dl", "--http-timeout", t, "-R", r]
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
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=pn.NO_WINDOW)
    else:
        p.kill()


def run(cmd, tool, first=None, skip_json=False, events=None, progress=None):
    prog = None if progress is None else {"done": 0, "of": progress.get("of"), "t": time.monotonic()}
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", env=env)
    stall = 180 if tool == "gallery" else 150
    state = {"last": time.monotonic(), "killed": False, "seen": False, "limit": stall, "post": False}

    def watchdog():
        while p.poll() is None:
            time.sleep(2)
            if events:  # событие A или S это прогресс, даже если gallery-dl не печатает пути
                done = count_done(events)
                if done != state.get("ev_done", 0):
                    state["ev_done"] = done
                    state["last"] = time.monotonic()
                    state["seen"] = True
            limit = POST_STALL if state["post"] else (stall if (state["seen"] or not first) else first)
            if time.monotonic() - state["last"] > limit:
                state["killed"] = True
                state["limit"] = limit
                kill_tree(p)
                return

    threading.Thread(target=watchdog, daemon=True).start()
    emit_event("download_started", tool=tool)  # 6: структурированное событие начала
    lines, files = [], 0
    progress_re = re.compile(r"^\[download\]\s+(\d+(?:\.\d+)?)%\s+of\s+~?([\d.]+\s*\w+)\s+at\s+([\d.]+\s*\w+/s)(?:\s+ETA\s+(\d+:\d+))?")
    for line in p.stdout:
        if not (skip_json and line.startswith(("{", "http", "| "))):
            print(line, end="")
        lines.append(line)
        if tool != "gallery":  # 6/9.8: структурированный прогресс yt-dlp для GUI
            pm = progress_re.match(line.strip())
            if pm:
                emit_event("progress", percent=float(pm.group(1)), total=pm.group(2),
                           speed=pm.group(3), eta=pm.group(4))
        if prog is not None and URL_LINE.match(line.strip()):  # прогресс получения списка: не чаще раза в секунду
            prog["done"] += 1
            if time.monotonic() - prog["t"] >= 1:
                prog["t"] = time.monotonic()
                print("[RouteDL-PROGRESS] " + json.dumps({"done": prog["done"], "of": prog["of"]}), flush=True)
        if line.startswith(POST_MARKS):
            state["post"] = True
        elif line.startswith(("[download]", "[info]")):
            state["post"] = False
        if line.startswith("[info]") and "preview" in line:
            print("[RouteDL] предупреждение: сайт отдаёт только 30-секундный фрагмент этого трека "
                  "(полная запись платная или закрытая)", flush=True)
        is_file = bool(FILE_RE.match(line))
        files += is_file
        if tool == "gallery" and first is not None and "][error]" in line.lower() and NET_RE.search(line):
            state["errs"] = state.get("errs", 0) + 1  # сетевой шторм: все файлы падают, ждать 180 с незачем
            if net_storm(state["errs"], files):
                state["storm"] = True
                kill_tree(p)
                break
        if tool == "gallery":
            progress = is_file or line.startswith("# ")
        else:
            progress = line.startswith("[download]")
        if progress:
            state["seen"] = True
        if tool != "gallery" or progress:
            state["last"] = time.monotonic()
    p.wait()
    text = "".join(lines)
    if state.get("storm"):
        msg = "ERROR: stalled, timed out: сетевые ошибки на каждом файле, маршрут прерван"
        print(msg)
        emit_event("completed", rc=1, files=files, error="storm")  # 6
        return 1, text + "\n" + msg, files
    if state["killed"]:
        msg = f"ERROR: stalled, timed out: нет прогресса {state['limit']} с, загрузка прервана"
        print(msg)
        emit_event("completed", rc=1, files=files, error="stalled")  # 6
        return 1, text + "\n" + msg, files
    emit_event("completed", rc=p.returncode, files=files)  # 6
    return p.returncode, text, files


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
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return sum(1 for line in f if line.startswith(("A|", "S|")))
    except OSError:
        return 0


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
    """Ключ кэша плана имён (P3 заменит его подписью списка)."""
    return "u:" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def probe_names(ctx, proxy):
    """Холостой проход по ВСЕЙ галерее: итоговые пути и ключи без загрузки. None, если проход не удался.
    Каталог пустой и временный: уже скачанные файлы не превращают события «after» в «skip»."""
    ev = new_event_log(EVENT_DIR)
    tmp = tempfile.mkdtemp(prefix="routedl_probe_")
    cmd = [sys.executable, "-m", "gallery_dl", "--http-timeout", "25" if proxy else "8", "-R", "3" if proxy else "1",
           "-d", tmp, "--print-to-file", nm.PROBE_EVENT, ev]
    if proxy:
        cmd += ["--proxy", proxy]
    try:
        try:
            r = subprocess.run(cmd + [ctx["url"]], capture_output=True, text=True, encoding="utf-8", errors="replace",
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
    if ctx.get("names_plan") is not None:
        return ctx["names_plan"]
    key = plan_key(ctx["url"])
    plan = nm.cache_get(NAMES_CACHE_DIR, key)
    if plan is None:
        plan = probe_names(ctx, proxy)
        if plan is not None:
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
        cmd = build_cmd(ctx["tool"], ctx["url"], proxy, None, False, ctx["quality"], info=True)
        prog = None
        if ctx["tool"] == "gallery":  # сначала короткий запрос: элементы страницы (число для прогресса и подпись), затем файлы
            ctx["entries_text"] = ctx.get("g_text") or run([x if x != "-G" else "-g" for x in cmd], "info", first, skip_json=True)[1]
            prog = {"of": len(url_list(ctx["entries_text"])) or None}
        rc, text, files = run(cmd, "info", first, skip_json=True, progress=prog)
        ctx["info_text"] = text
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
    while rc != 0 and ctx["tool"] == "gallery" and files > 0 and passes < 3 \
            and "Failed to download" in text:
        passes += 1
        log(f"докачка пропущенных файлов (проход {passes})")
        cmd, ev = fresh_events(cmd, ev, ctx)
        rc, text, files = run(cmd, ctx["tool"], first, events=ev)
    if rc != 0 and ctx["tool"] == "yt" and ctx.get("final") and NET_RE.search(err_lines(text)):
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
    if ctx["tool"] != "gallery":
        return True
    can = bool(ctx.get("url"))
    if can and "hosts" not in ctx:
        found = gdl_hosts(ctx, proxy, ["-g"])
        if found:
            ctx["hosts"] = found
    bad = bad_hosts(ctx.get("hosts") or {}, proxy)
    if not bad and can and ctx.get("hosts") and not ctx.get("media_done"):
        ctx["media_done"] = True
        ctx["hosts"].update(gdl_hosts(ctx, proxy, ["-G", "--child-range", "1-3"]))
        ctx["hosts"] = dict(list(ctx["hosts"].items())[:HOST_LIMIT])
        bad = bad_hosts(ctx["hosts"], proxy)
    ctx["bad_hosts"] = bad
    return not bad


def discover_via(ctx, proxy):
    """Через найденный обход добирает хосты, которых ещё не знаем.
    True, если среди новых есть неоткрывшиеся (тогда нужен повторный подбор стратегии)."""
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
    if probe_origin(ctx["origin"], None, 4) is None:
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
        errs = err_lines(text or "")
        why = (None if not rc else "disk" if DISK_RE.search(errs) else "http" if HTTP_RE.search(errs)
               else "net" if NET_RE.search(errs) else "other")
        ctx["trace"].append({"rung": step, "status": st, "rc": rc, "sec": round(time.monotonic() - t_rung, 1),
                             "strategy": ctx.pop("strategy", None),
                             "chain": ctx["chain"] if step == "proxy" else None,
                             "cc": ctx.pop("cc", None), "err": why})
        if st == "skip":
            if step == "direct":
                net_blocked = True
            i += 1
            continue
        if rc == 0:
            return 0, step, (ctx["chain"] if step == "proxy" else False)
        if DISK_RE.search(errs):
            log("закончилось место на диске: освободите место и повторите (скачанное сохранится)")
            return 5, step, False
        if PERM_RE.search(errs):
            ctx["perm"] = True
            log("ролик недоступен на самом сайте: смена маршрута не поможет")
            return rc, step, False
        if HTTP_RE.search(errs):
            ctx["want_foreign"] = True
            if "proxy" in seq and step != "proxy":
                log("сайт отказал по IP или стране, пробую узлы")
                i = seq.index("proxy")
                continue
            if "proxy" not in seq:
                log("сайт отказал по IP или стране; резервные узлы выключены (включаются флагом --nodes)")
            return rc, step, False
        if NET_RE.search(errs) and i + 1 < len(seq):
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
            except ValueError:
                continue
            break
    if not isinstance(data, dict):
        return None
    out = {"tool": "yt", "title": data.get("title"),
           "uploader": data.get("uploader") or data.get("channel"), "duration": data.get("duration")}
    if data.get("_type") == "playlist":
        entries = data.get("entries") or []
        out["playlist"] = {"count": data.get("playlist_count") or len(entries)}
        return out
    fmts = data.get("formats") or []
    out["heights"] = sorted({f["height"] for f in fmts
                             if f.get("height") and f.get("vcodec") not in (None, "none")}, reverse=True)
    has_audio = [f for f in fmts if f.get("acodec") not in (None, "none")]
    pool = [f for f in has_audio if f.get("vcodec") in (None, "none")] or has_audio
    if pool:
        best = pool[-1]  # то, что выберет yt-dlp для «ba/b»: последний в его порядке сортировки
        out["audio"] = {"codec": (best.get("acodec") or "").split(".")[0],
                        "abr": round(best.get("abr") or best.get("tbr") or 0), "ext": best.get("ext")}
    return out


def url_list(text):
    """Адреса из вывода gallery-dl -g/-G по порядку (префикс «| », шум и не-http строки отбрасываются)."""
    return [m.group(1) for m in (URL_LINE.match(l.strip()) for l in text.splitlines()) if m]


def gallery_info(entries_text, files_text, limit=1000):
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
    try:
        with open(REPORT, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if os.path.getsize(REPORT) > 1024 * 1024:  # 12: ротация при превышении 1 МБ
            rotate_report()
    except OSError:
        pass


def rotate_report(max_lines=500):
    """Оставляет в report.jsonl последние max_lines записей (12: нет неограниченного роста)."""
    try:
        with open(REPORT, encoding="utf-8") as f:
            lines = f.readlines()
        if len(lines) <= max_lines:
            return
        tmp = REPORT + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(lines[-max_lines:])
        os.replace(tmp, REPORT)
    except OSError:
        pass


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
    path = os.path.join(BASE, "routedl.json")
    cfg = load_json(path, {})
    if not isinstance(cfg, dict):
        cfg = {}
    if not cfg.get("salt"):
        cfg["salt"] = os.urandom(8).hex()
        save_json(path, cfg)
    return cfg["salt"]


def print_report(redact, n=15):
    from collections import deque
    dq = deque(maxlen=n)  # 12: не читать весь файл, только последние n строк
    try:
        with open(REPORT, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    dq.append(json.loads(line))  # 12: повреждённая строка не обнуляет весь отчёт
                except ValueError:
                    continue
    except OSError:
        pass
    rows = list(dq)
    if not rows:
        print("отчёт пуст: сначала выполните несколько загрузок")
        return
    print(f"RouteDL: отчёт ({versions()}). Провайдер и ссылки не записываются; "
          f"домены проверьте перед публикацией или используйте --redact")
    for r in rows:
        dom = "site-" + hashlib.sha1((report_salt() + r["domain"]).encode()).hexdigest()[:6] if redact else r["domain"]
        steps = " → ".join(
            f'{t["rung"]}:{t["status"]}'
            + (f'[{t["strategy"]}]' if t.get("strategy") else "")
            + (f'/{t["cc"]}' if t.get("cc") else "")
            + (f'!{t["err"]}' if t.get("err") else "")
            + f'({t["sec"]}с)' for t in r["trace"])
        res = "OK" if r["ok"] else f'СБОЙ rc={r["rc"]}'
        print(f'{r["time"]} | {dom} | {res} | {r["sec"]} с | старт: {r["start"] or "direct"} | {steps}')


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
    msgs, proxy, proc = [], None, None
    if res.get("select") == "range":
        if step == "dpi":
            strategy = load_json(DPI_CACHE, {}).get(ctx["domain"])
            proc = start_dpi(strategy, DPI_PORT + 600) if strategy and os.path.exists(CIADPI) else None
            if not proc:
                return
            proxy = f"socks5h://127.0.0.1:{DPI_PORT + 600}"
        try:
            cmd = [sys.executable, "-m", "gallery_dl", "--http-timeout", "25" if proxy else "8", "-R", "1", "-j"]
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
        proc = start_dpi(strategy, port) if os.path.exists(CIADPI) else None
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
    ap = argparse.ArgumentParser()
    ap.add_argument("url", nargs="?")
    ap.add_argument("--audio", choices=["best", "mp3", "flac", "wav", "m4a", "opus", "vorbis", "aac"])
    ap.add_argument("--quality", choices=["best", "2160", "1440", "1080", "720", "480", "360", "240"],
                    default="1080")
    ap.add_argument("--route", choices=["auto", "direct", "dpi", "proxy"], default="auto")
    ap.add_argument("--tool", choices=["auto", "yt", "gallery"], default="auto")
    ap.add_argument("--cover", action="store_true", help="встроить обложку (mp3/m4a)")
    ap.add_argument("--chain", action="store_true", help="узлы через DPI-обход (для --route proxy)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--nodes", action="store_true", help="разрешить резервные узлы (по умолчанию выключены)")
    ap.add_argument("--info", action="store_true", help="только получить сведения о ролике (для окна)")
    ap.add_argument("--playlist", action="store_true", help="скачать плейлист целиком (по умолчанию только ролик)")
    ap.add_argument("--report", action="store_true", help="показать последние запуски (маршруты, стратегии, тайминги)")
    ap.add_argument("--selftest", action="store_true", help="проверить сеть по нескольким сайтам (без загрузок)")
    ap.add_argument("--redact", action="store_true", help="с --report: скрыть названия сайтов")
    ap.add_argument("--versions", action="store_true", help="показать версии движков и RouteDL (для окна, 10)")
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
    if not a.url.lower().startswith(("http://", "https://")):
        ap.error("ссылка должна начинаться с http:// или https://")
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
    os.makedirs(DOWNLOADS, exist_ok=True)
    free = shutil.disk_usage(DOWNLOADS).free
    if not a.info and free < MIN_FREE:
        log(f"мало места на диске: свободно {free / 2 ** 30:.1f} ГБ, нужно не меньше {MIN_FREE / 2 ** 30:.0f} ГБ")
        return 5

    host = (urlsplit(a.url).hostname or "").lower()
    domain = host.removeprefix("www.")
    tool = a.tool
    if tool == "auto":
        tool, yt, gd = pick_tool(a.url)
        log(f"движок: {tool} (yt-dlp знает: {yt}, gallery-dl знает: {gd})")
        if not tool:
            log("ни один движок не знает эту ссылку")
            return 2
    if a.audio and tool != "yt":
        log("--audio работает только с yt-dlp, игнорирую")
        a.audio = None
    if a.info and tool != "yt":
        print('[RouteDL-INFO] {"tool": "gallery", "complete": false}', flush=True)

    ctx = {"tool": tool, "url": a.url, "audio": a.audio, "cover": a.cover, "quality": a.quality,
           "domain": domain, "origin": f"https://{host}/", "refresh": a.refresh,
           "force_chain": a.chain, "chain": a.chain, "cached_chain": False, "want_foreign": False,
           "trace": [], "strategy": None, "cc": None,
           "info": a.info, "playlist": a.playlist, "info_text": "",
           "select": ([sg.mode_flag(a.expect_sig), a.select] if a.select and tool == "gallery" else None),
           "expect_sig": a.expect_sig if a.select and tool == "gallery" else None,
           "sig_mode": sg.parse_sig(a.expect_sig)[0] if a.expect_sig else None}

    if not net_ok(host):
        log("нет подключения к интернету или не работает сеть (это не проблема программы)")
        return 3
    if a.route == "auto":
        seq = ["direct", "dpi"] + (["proxy"] if (a.nodes or CFG.get("nodes")) else [])
    else:
        seq = [a.route]
    cache = load_json(CACHE, {})
    entry = cache.get(domain)
    cached = None
    if a.route == "auto" and entry:
        age = time.time() - entry.get("ts", 0)
        if age < CACHE_TTL:
            ctx["cached_chain"] = bool(entry.get("chain"))
            if age < RECHECK:
                cached = entry.get("route")
            else:
                log("запомненный маршрут старше 3 ч, перепроверяю с прямого")
    start = seq.index(cached) if cached in seq else 0

    rc, step, chain = ladder(seq, start, ctx)
    if rc not in (0, 5, 6) and start > 0 and not ctx.get("perm"):
        log("запомненный маршрут не сработал, начинаю с прямого")
        cache.pop(domain, None)
        ctx["cached_chain"] = False
        rc, step, chain = ladder(seq, 0, ctx)
    if rc == 0 and a.route == "auto":
        if step == "direct":
            cache.pop(domain, None)
        else:
            ts = entry["ts"] if (cached and step == cached) else time.time()
            cache[domain] = {"route": step, "chain": chain, "ts": ts}
        save_json(CACHE, cache)
    if not a.info and tool == "gallery":
        drop_log(ctx.pop("names_cfg", None))
        rc = finish_gallery(ctx, rc)
        if ctx.get("sig_changed") == "before":
            log("галерея изменилась до начала загрузки: обновите сведения и повторите")
        elif ctx.get("sig_changed") == "after" and rc in (0, 7):
            log("галерея изменилась во время загрузки: проверьте файлы")
            rc = 6
    if a.info and (rc == 0 or (tool == "gallery" and ctx.get("info_text"))):
        res = (summarize_info(ctx.get("info_text", "")) if tool == "yt"
               else gallery_info(ctx.get("entries_text", ""), ctx.get("info_text", "")))
        plan = ctx.get("names_plan")
        if tool == "gallery" and isinstance(res, dict):
            res["name_key"] = plan["key"] if plan else None
            res["warnings"] = list(plan["warnings"]) if plan else []
        if tool == "gallery" and isinstance(res, dict) and a.with_thumbs and CFG.get("thumbs") is not False:
            thumbs_info(ctx, res, step)
        if isinstance(res, dict):
            res["complete"] = True
        print("[RouteDL-INFO] " + json.dumps(res or {}, ensure_ascii=False), flush=True)
    if step is None and rc != 0:
        log("сайт не открывается ни одним из маршрутов")
    elif rc not in (0, 5, 6) and ctx.get("bad_hosts") and not ctx.get("perm"):
        log(f"не получено; при проверке не открылись хосты: {', '.join(ctx['bad_hosts'])}")
    if not a.info:
        write_report(ctx, domain, rc, cached)
    log(f"готово, код {rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())