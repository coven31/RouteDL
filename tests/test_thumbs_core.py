"""B2, ядро миниатюр (routedl_thumbs.py): чистая логика, защита адресов, скачивание с лимитами, служба stdin-протокола.
Без Qt. Сетевые тесты ходят только на локальный http.server (allow_local=True); внешней сети не нужно."""
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import routedl_thumbs as th  # noqa: E402

CLI = os.path.join(ROOT, "routedl_cli.py")
PREFIX = "[RouteDL-THUMB] "


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


class PublicIp(unittest.TestCase):
    def test_blocked(self):
        for ip in ("127.0.0.1", "10.0.0.1", "192.168.1.5", "172.16.0.1", "169.254.169.254", "0.0.0.0",
                   "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "100.64.0.1", "224.0.0.1", "not-an-ip", ""):
            self.assertFalse(th.is_public_ip(ip), ip)

    def test_allowed(self):
        for ip in ("8.8.8.8", "93.184.216.34", "2606:4700:4700::1111"):
            self.assertTrue(th.is_public_ip(ip), ip)


class CheckUrl(unittest.TestCase):
    def pub(self, host):
        return ["93.184.216.34"]

    def test_scheme(self):
        for u in ("ftp://x.example/a", "file:///etc/passwd", "javascript:alert(1)", "data:image/png;base64,AA", "//x.example/a", ""):
            self.assertEqual(th.check_url(u, resolve=self.pub), "blocked", u)

    def test_literal_ip(self):
        for u in ("http://127.0.0.1/a", "https://10.1.2.3/a", "http://[::1]/a", "http://169.254.169.254/latest", "http://0.0.0.0/"):
            self.assertEqual(th.check_url(u, resolve=self.pub), "blocked", u)
        self.assertIsNone(th.check_url("https://8.8.8.8/a", resolve=self.pub))

    def test_name_resolving_to_private(self):
        self.assertEqual(th.check_url("http://evil.example/a", resolve=lambda h: ["10.0.0.7"]), "blocked")

    def test_mixed_answers_blocked(self):
        self.assertEqual(th.check_url("http://evil.example/a", resolve=lambda h: ["93.184.216.34", "127.0.0.1"]), "blocked")

    def test_resolution_failure_is_net(self):
        def boom(h):
            raise socket.gaierror("no such host")
        self.assertEqual(th.check_url("http://nowhere.example/a", resolve=boom), "net")
        self.assertEqual(th.check_url("http://nowhere.example/a", resolve=lambda h: []), "net")

    def test_public_ok(self):
        self.assertIsNone(th.check_url("https://cdn.example/a.jpg?x=1", resolve=self.pub))
        self.assertIsNone(th.check_url("http://cdn.example/a.jpg", resolve=self.pub))

    def test_no_host(self):
        self.assertEqual(th.check_url("http:///a", resolve=self.pub), "blocked")

    def test_allow_local(self):
        self.assertIsNone(th.check_url("http://127.0.0.1:8080/a", allow_local=True))
        self.assertEqual(th.check_url("ftp://127.0.0.1/a", allow_local=True), "blocked")  # схема проверяется всегда


GAL = "https://gal.example/set/1"
J_FLAT = """[GDL log noise]
[
  [2, {"category": "x"}],
  [3, "https://h.example/f/1.jpg", {"thumb_url": "https://h.example/t/1.jpg", "medium_url": "m1"}],
  [3, "https://h.example/f/2.jpg", {"thumb_url": "https://h.example/t/2.jpg"}],
  [3, "https://h.example/f/3.jpg", {"thumb_url": "https://h.example/t/3.jpg"}]
]
"""


class ParseJ(unittest.TestCase):
    def test_type3_only_with_noise(self):
        msgs = th.parse_j(J_FLAT)
        self.assertEqual([m[0] for m in msgs],
                         ["https://h.example/f/1.jpg", "https://h.example/f/2.jpg", "https://h.example/f/3.jpg"])
        self.assertEqual(msgs[0][1]["thumb_url"], "https://h.example/t/1.jpg")

    def test_nested_type6_ignored(self):
        text = json.dumps([[2, {}], [6, "https://p.example/a", {"num": 1}]])
        self.assertEqual(th.parse_j(text), [])

    def test_garbage(self):
        for text in ("", "not json", "[1, 2", "{}", '[[3, "u"]]', '[[3, "u", 5]]', "[null, [3]]"):
            self.assertEqual(th.parse_j(text), [], text)


ITEMS = ["https://h.example/f/1.jpg", "https://h.example/f/2.jpg", "https://h.example/f/3.jpg"]


def mk_msgs(thumbs, urls=None):
    """Сообщения типа 3 в виде parse_j: [(адрес файла, метаданные)]."""
    return [(u, {"thumb_url": t} if t is not None else {}) for u, t in zip(urls or ITEMS, thumbs)]


class MapThumbs(unittest.TestCase):
    ITEMS = ITEMS

    def msgs(self, thumbs, urls=None):
        return mk_msgs(thumbs, urls)

    def test_flat_full(self):
        t = ["https://h.example/t/%d.jpg" % i for i in (1, 2, 3)]
        self.assertEqual(th.map_thumbs(self.ITEMS, False, self.msgs(t)), t)

    def test_flat_partial(self):
        t = ["https://h.example/t/1.jpg", None, "https://h.example/t/3.jpg"]
        self.assertEqual(th.map_thumbs(self.ITEMS, False, self.msgs(t)), t)

    def test_flat_none_at_all(self):
        self.assertIsNone(th.map_thumbs(self.ITEMS, False, self.msgs([None, None, None])))

    def test_flat_url_mismatch(self):
        t = ["a", "b", "c"]
        self.assertIsNone(th.map_thumbs(self.ITEMS, False, self.msgs(t, list(reversed(self.ITEMS)))))
        self.assertIsNone(th.map_thumbs(self.ITEMS, False, self.msgs(t[:2], self.ITEMS[:2])))
        self.assertIsNone(th.map_thumbs(self.ITEMS, False, []))

    def test_flat_non_http_thumb_dropped(self):
        t = ["javascript:alert(1)", "https://h.example/t/2.jpg", "file:///c:/x.jpg"]
        self.assertEqual(th.map_thumbs(self.ITEMS, False, self.msgs(t)), [None, "https://h.example/t/2.jpg", None])

    def test_nested_uses_item_urls(self):
        out = th.map_thumbs(self.ITEMS, True, [])
        self.assertEqual(out, self.ITEMS)
        self.assertIsNot(out, self.ITEMS)

    def test_empty(self):
        self.assertIsNone(th.map_thumbs([], False, []))
        self.assertIsNone(th.map_thumbs([], True, []))


class AttachThumbs(unittest.TestCase):
    def info(self, nested=False, mode="file"):
        d = {"tool": "gallery", "entries": 3, "count": 3, "granularity": mode,
             "select": "child-range" if nested else "range", "truncated": False,
             "name_key": None, "warnings": []}
        if mode == "file":
            d["items"] = list(MapThumbs.ITEMS)
            d["sig"] = "r:0123456789ab"
        return d

    def test_flat_adds_field_only(self):
        t = ["https://h.example/t/%d.jpg" % i for i in (1, 2, 3)]
        before = self.info()
        out = th.attach_thumbs(self.info(), mk_msgs(t))
        self.assertEqual(out["thumbs"], t)
        self.assertEqual({k: v for k, v in out.items() if k != "thumbs"}, before)  # sig, items и прочее без изменений

    def test_nested(self):
        out = th.attach_thumbs(self.info(nested=True), [])
        self.assertEqual(out["thumbs"], out["items"])

    def test_mode_all_untouched(self):
        d = self.info(mode="all")
        self.assertEqual(th.attach_thumbs(dict(d), []), d)

    def test_no_match_no_field(self):
        out = th.attach_thumbs(self.info(), [])
        self.assertNotIn("thumbs", out)

    def test_length_equals_items(self):
        t = ["https://h.example/t/1.jpg", None, "https://h.example/t/3.jpg"]
        out = th.attach_thumbs(self.info(), mk_msgs(t))
        self.assertEqual(len(out["thumbs"]), len(out["items"]))


class ChooseRoute(unittest.TestCase):
    NOW = 1_000_000.0

    def r(self, cache, dpi=None):
        return th.choose_route(cache, dpi if dpi is not None else {"site.example": "--fake -1 --ttl 8"},
                               "site.example", self.NOW)

    def test_no_entry_direct(self):
        self.assertEqual(self.r({}), ("direct", None))

    def test_dpi_fresh(self):
        self.assertEqual(self.r({"site.example": {"route": "dpi", "chain": False, "ts": self.NOW - 100}}),
                         ("dpi", "--fake -1 --ttl 8"))

    def test_dpi_without_strategy(self):
        self.assertEqual(self.r({"site.example": {"route": "dpi", "ts": self.NOW - 100}}, dpi={})[0], "off")

    def test_dpi_expired_direct(self):
        self.assertEqual(self.r({"site.example": {"route": "dpi", "ts": self.NOW - 90000}}), ("direct", None))

    def test_proxy_fresh_off(self):
        self.assertEqual(self.r({"site.example": {"route": "proxy", "chain": False, "ts": self.NOW - 100}})[0], "off")

    def test_proxy_expired_direct(self):
        self.assertEqual(self.r({"site.example": {"route": "proxy", "ts": self.NOW - 90000}}), ("direct", None))

    def test_other_domain_ignored(self):
        self.assertEqual(self.r({"other.example": {"route": "proxy", "ts": self.NOW}}), ("direct", None))

    def test_malformed(self):
        for bad in ("x", None, 5, {"route": "dpi"}, {"route": "dpi", "ts": "yesterday"}, {"route": "zzz", "ts": self.NOW}):
            self.assertEqual(self.r({"site.example": bad}), ("direct", None), repr(bad))


class FuseTests(unittest.TestCase):
    def test_trips_after_three_consecutive(self):
        f = th.Fuse(limit=3)
        f.fail("a"); f.fail("a")
        self.assertFalse(f.tripped("a"))
        f.fail("a")
        self.assertTrue(f.tripped("a"))

    def test_success_resets(self):
        f = th.Fuse(limit=3)
        f.fail("a"); f.fail("a"); f.ok("a"); f.fail("a"); f.fail("a")
        self.assertFalse(f.tripped("a"))

    def test_hosts_isolated(self):
        f = th.Fuse(limit=3)
        for _ in range(3):
            f.fail("a")
        self.assertTrue(f.tripped("a"))
        self.assertFalse(f.tripped("b"))

    def test_cooldown(self):
        now = [100.0]
        f = th.Fuse(limit=3, cooldown=60, clock=lambda: now[0])
        for _ in range(3):
            f.fail("a")
        self.assertTrue(f.tripped("a"))
        now[0] += 61
        self.assertFalse(f.tripped("a"))


class PurgeOld(unittest.TestCase):
    def test_removes_only_old_files(self):
        with tempfile.TemporaryDirectory() as d:
            old, new = os.path.join(d, "old.img"), os.path.join(d, "new.img")
            for p in (old, new):
                with open(p, "wb") as f:
                    f.write(b"x")
            past = time.time() - 7200
            os.utime(old, (past, past))
            self.assertEqual(th.purge_old(d, 3600), 1)
            self.assertFalse(os.path.exists(old))
            self.assertTrue(os.path.exists(new))

    def test_missing_folder(self):
        self.assertEqual(th.purge_old(os.path.join(tempfile.gettempdir(), "routedl_no_such_dir_xyz"), 3600), 0)


class FormatLine(unittest.TestCase):
    def test_prefix_and_roundtrip(self):
        line = th.format_line({"i": 2, "ok": False, "why": "size"})
        self.assertTrue(line.startswith(PREFIX))
        self.assertNotIn("\n", line)
        self.assertEqual(json.loads(line[len(PREFIX):]), {"i": 2, "ok": False, "why": "size"})


# ---------- сеть: локальный сервер ----------

class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        # При проверке лимитов клиент намеренно обрывает ответ посередине.
        try:
            super().handle()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def log_message(self, *a):
        pass

    def do_GET(self):
        srv = self.server
        path = self.path.split("?")[0]
        with srv.lock:
            srv.seen.append({"path": path, "headers": dict(self.headers)})
        route = srv.routes.get(path)
        if route is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        route(self)


def reply(h, status=200, ctype="image/jpeg", body=b"", length=True, extra=None):
    h.send_response(status)
    if ctype is not None:
        h.send_header("Content-Type", ctype)
    if length is True:
        h.send_header("Content-Length", str(len(body)))
    elif length:
        h.send_header("Content-Length", str(length))
    else:
        h.send_header("Connection", "close")
        h.close_connection = True
    for k, v in (extra or {}).items():
        h.send_header(k, v)
    h.end_headers()
    if body:
        try:
            h.wfile.write(body)
        except OSError:
            pass


class Local:
    """Контекст: ThreadingHTTPServer на 127.0.0.1 со своими маршрутами."""
    def __enter__(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.srv.daemon_threads = True
        self.srv.routes, self.srv.seen, self.srv.lock = {}, [], threading.Lock()
        self.srv.active = self.srv.max_active = 0
        self.t = threading.Thread(target=self.srv.serve_forever, args=(0.02,), daemon=True)
        self.t.start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()
        self.t.join()

    def route(self, path, fn):
        self.srv.routes[path] = fn


class FetchThumb(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def fetch(self, loc, path, **kw):
        kw.setdefault("allow_local", True)
        kw.setdefault("timeout", 3)
        return th.fetch_thumb(loc.base + path, "https://gal.example/set/1", self.out, **kw)

    def files(self):
        return os.listdir(self.out)

    def test_ok(self):
        body = b"\xff\xd8" + b"x" * 998
        with Local() as loc:
            loc.route("/a.jpg", lambda h: reply(h, body=body))
            r = self.fetch(loc, "/a.jpg")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["bytes"], 1000)
        with open(r["path"], "rb") as f:
            self.assertEqual(f.read(), body)
        self.assertEqual(os.path.dirname(os.path.abspath(r["path"])), os.path.abspath(self.out))
        self.assertEqual(len(self.files()), 1)

    def test_referer_and_user_agent_sent(self):
        with Local() as loc:
            loc.route("/a.jpg", lambda h: reply(h, body=b"x" * 10))
            self.fetch(loc, "/a.jpg")
            hdr = loc.srv.seen[0]["headers"]
        self.assertEqual(hdr.get("Referer"), "https://gal.example/set/1")
        self.assertIn("Mozilla", hdr.get("User-Agent", ""))

    def test_referer_omits_query_and_fragment(self):
        with Local() as loc:
            loc.route("/a.jpg", lambda h: reply(h, body=b"image"))
            result = th.fetch_thumb(loc.base + "/a.jpg", "https://gal.example/фото?key=private#hidden",
                                    self.out, allow_local=True, timeout=3)
            self.assertTrue(result["ok"])
            self.assertEqual(loc.srv.seen[0]["headers"]["Referer"], "https://gal.example/%D1%84%D0%BE%D1%82%D0%BE")

    def test_size_by_content_length(self):
        with Local() as loc:
            loc.route("/big.jpg", lambda h: reply(h, body=b"x" * 5000))
            r = self.fetch(loc, "/big.jpg", max_bytes=1000)
        self.assertEqual((r["ok"], r["why"]), (False, "size"))
        self.assertEqual(self.files(), [])

    def test_size_without_content_length(self):
        with Local() as loc:
            loc.route("/big.jpg", lambda h: reply(h, body=b"x" * 5000, length=False))
            r = self.fetch(loc, "/big.jpg", max_bytes=1000)
        self.assertEqual((r["ok"], r["why"]), (False, "size"))
        self.assertEqual(self.files(), [])

    def test_exact_limit_ok(self):
        with Local() as loc:
            loc.route("/a.jpg", lambda h: reply(h, body=b"x" * 1000, length=False))
            r = self.fetch(loc, "/a.jpg", max_bytes=1000)
        self.assertTrue(r["ok"], r)

    def test_content_type(self):
        cases = {"text/html": "type", "application/json": "type", "image/svg+xml": "type", None: "type"}
        with Local() as loc:
            for i, ct in enumerate(cases):
                loc.route("/c%d" % i, lambda h, ct=ct: reply(h, ctype=ct, body=b"x" * 10))
            for i, (ct, why) in enumerate(cases.items()):
                r = self.fetch(loc, "/c%d" % i)
                self.assertEqual((r["ok"], r.get("why")), (False, why), ct)
            loc.route("/png", lambda h: reply(h, ctype="IMAGE/PNG; charset=binary", body=b"x" * 10))
            self.assertTrue(self.fetch(loc, "/png")["ok"])
        self.assertEqual(len(self.files()), 1)

    def test_http_errors(self):
        with Local() as loc:
            loc.route("/403", lambda h: reply(h, status=403, ctype="application/json", body=b"{}"))
            self.assertEqual(self.fetch(loc, "/403")["why"], "http")
            self.assertEqual(self.fetch(loc, "/missing")["why"], "http")
        self.assertEqual(self.files(), [])

    def test_redirect_followed(self):
        with Local() as loc:
            loc.route("/r", lambda h: reply(h, status=302, ctype=None, extra={"Location": "/final.jpg"}))
            loc.route("/final.jpg", lambda h: reply(h, body=b"x" * 20))
            r = self.fetch(loc, "/r")
            seen = [s["path"] for s in loc.srv.seen]
        self.assertTrue(r["ok"], r)
        self.assertEqual(seen, ["/r", "/final.jpg"])

    def test_redirect_to_bad_scheme_blocked(self):
        with Local() as loc:
            loc.route("/r", lambda h: reply(h, status=302, ctype=None, extra={"Location": "file:///etc/passwd"}))
            r = self.fetch(loc, "/r")
        self.assertEqual((r["ok"], r["why"]), (False, "blocked"))

    def test_redirect_target_checked_each_hop(self):
        with Local() as loc:
            loc.route("/r", lambda h: reply(h, status=302, ctype=None, extra={"Location": "/inner.jpg"}))
            loc.route("/inner.jpg", lambda h: reply(h, body=b"x" * 20))
            first = loc.base + "/r"
            r = self.fetch(loc, "/r", check=lambda u: None if u == first else "blocked")
            seen = [s["path"] for s in loc.srv.seen]
        self.assertEqual((r["ok"], r["why"]), (False, "blocked"))
        self.assertEqual(seen, ["/r"])  # заблокированный переход не запрашивается

    def test_redirect_loop_limited(self):
        with Local() as loc:
            loc.route("/loop", lambda h: reply(h, status=302, ctype=None, extra={"Location": "/loop"}))
            r = self.fetch(loc, "/loop")
            n = len(loc.srv.seen)
        self.assertFalse(r["ok"])
        self.assertEqual(r["why"], "http")
        self.assertLessEqual(n, th.MAX_REDIRECTS + 1)

    def test_loopback_blocked_by_default(self):
        with Local() as loc:
            loc.route("/a.jpg", lambda h: reply(h, body=b"x" * 10))
            r = th.fetch_thumb(loc.base + "/a.jpg", "", self.out, timeout=3)
            n = len(loc.srv.seen)
        self.assertEqual((r["ok"], r["why"]), (False, "blocked"))
        self.assertEqual(n, 0)

    def test_connection_refused(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        r = th.fetch_thumb("http://127.0.0.1:%d/a.jpg" % port, "", self.out, allow_local=True, timeout=2)
        self.assertEqual((r["ok"], r["why"]), (False, "net"))

    def test_timeout(self):
        with Local() as loc:
            loc.route("/slow", lambda h: (time.sleep(2), reply(h, body=b"x" * 10)))
            t0 = time.time()
            r = self.fetch(loc, "/slow", timeout=0.4)
        self.assertEqual((r["ok"], r["why"]), (False, "net"))
        self.assertLess(time.time() - t0, 1.8)

    def test_cancel_mid_download(self):
        def drip(h):
            h.send_response(200)
            h.send_header("Content-Type", "image/jpeg")
            h.send_header("Content-Length", "200000")
            h.end_headers()
            try:
                for _ in range(200):
                    h.wfile.write(b"x" * 1000)
                    h.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                pass
        with Local() as loc:
            loc.route("/drip", drip)
            cancel = threading.Event()
            res = []
            t = threading.Thread(target=lambda: res.append(self.fetch(loc, "/drip", cancel=cancel, timeout=5)))
            t.start()
            time.sleep(0.4)
            cancel.set()
            t.join(3)
            self.assertFalse(t.is_alive())
        self.assertEqual((res[0]["ok"], res[0]["why"]), (False, "cancel"))
        self.assertEqual(self.files(), [])

    def test_cancel_before_start(self):
        cancel = threading.Event()
        cancel.set()
        r = th.fetch_thumb("http://127.0.0.1:9/a.jpg", "", self.out, allow_local=True, cancel=cancel)
        self.assertEqual((r["ok"], r["why"]), (False, "cancel"))

    def test_proxy_env_ignored_direct(self):
        """Прямой маршрут не использует системные/переменные прокси (иначе проверка DNS обходится)."""
        old = {k: os.environ.get(k) for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")}
        try:
            for k in old:
                os.environ.pop(k, None)
            os.environ["HTTP_PROXY"] = os.environ["http_proxy"] = "http://127.0.0.1:9"
            with Local() as loc:
                loc.route("/a.jpg", lambda h: reply(h, body=b"x" * 10))
                r = self.fetch(loc, "/a.jpg")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertTrue(r["ok"], r)


# ---------- служба stdin-протокола ----------

class FakeFetch:
    def __init__(self, coop=True):
        self.calls, self.gates, self.results = [], {}, {}
        self.lock = threading.Lock()
        self.active = self.max_active = 0
        self.coop = coop

    def __call__(self, url, cancel):
        with self.lock:
            self.calls.append(url)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            gate = self.gates.get(url)
            if gate is not None:
                while not gate.wait(0.01):
                    if self.coop and cancel.is_set():
                        return {"ok": False, "why": "cancel"}
            return dict(self.results.get(url, {"ok": True, "path": "p:" + url, "bytes": 1}))
        finally:
            with self.lock:
                self.active -= 1


def get_line(*pairs):
    return json.dumps({"get": [{"i": i, "url": u} for i, u in pairs]})


class Service(unittest.TestCase):
    def make(self, fetch=None, **kw):
        self.fetch = fetch or FakeFetch()
        self.out = []
        self.svc = th.ThumbService(self.fetch, self.out.append, **kw)
        self.addCleanup(self.svc.close)
        return self.svc

    def test_get_emits_result(self):
        s = self.make()
        s.handle(get_line((3, "http://h/a")))
        self.assertTrue(s.wait_idle())
        self.assertEqual(self.out, [{"i": 3, "ok": True, "path": "p:http://h/a", "bytes": 1}])

    def test_failure_result_passes_through(self):
        f = FakeFetch()
        f.results["http://h/a"] = {"ok": False, "why": "type"}
        s = self.make(f)
        s.handle(get_line((1, "http://h/a")))
        self.assertTrue(s.wait_idle())
        self.assertEqual(self.out, [{"i": 1, "ok": False, "why": "type"}])

    def test_parallel_cap(self):
        f = FakeFetch()
        urls = ["http://h%d/a" % k for k in range(6)]
        for u in urls:
            f.gates[u] = threading.Event()
        s = self.make(f)
        s.handle(get_line(*enumerate(urls)))
        self.assertTrue(wait_for(lambda: len(f.calls) == 4))
        time.sleep(0.15)
        self.assertEqual(len(f.calls), 4)
        for g in f.gates.values():
            g.set()
        self.assertTrue(s.wait_idle())
        self.assertEqual(len(f.calls), 6)
        self.assertLessEqual(f.max_active, 4)
        self.assertEqual(sorted(o["i"] for o in self.out), list(range(6)))

    def test_custom_parallel_cap(self):
        f = FakeFetch()
        urls = ["http://h%d/a" % k for k in range(4)]
        for u in urls:
            f.gates[u] = threading.Event()
        s = self.make(f, max_parallel=2)
        s.handle(get_line(*enumerate(urls)))
        self.assertTrue(wait_for(lambda: len(f.calls) == 2))
        time.sleep(0.15)
        self.assertEqual(len(f.calls), 2)

    def test_drop_pending_never_fetched(self):
        f = FakeFetch()
        urls = ["http://h%d/a" % k for k in range(5)]
        for u in urls:
            f.gates[u] = threading.Event()
        s = self.make(f)
        s.handle(get_line(*enumerate(urls)))
        self.assertTrue(wait_for(lambda: len(f.calls) == 4))
        s.handle(json.dumps({"drop": [4]}))
        for g in f.gates.values():
            g.set()
        self.assertTrue(s.wait_idle())
        self.assertEqual(sorted(f.calls), sorted(urls[:4]))
        self.assertEqual(sorted(o["i"] for o in self.out), [0, 1, 2, 3])

    def test_drop_running_cancels_and_silences(self):
        f = FakeFetch()
        f.gates["http://h/a"] = threading.Event()
        s = self.make(f)
        s.handle(get_line((1, "http://h/a")))
        self.assertTrue(wait_for(lambda: f.calls))
        s.handle(json.dumps({"drop": [1]}))
        self.assertTrue(s.wait_idle())
        self.assertEqual(self.out, [])

    def test_late_result_ignored_after_drop_and_reget(self):
        f = FakeFetch(coop=False)  # загрузка не реагирует на отмену и отвечает поздно
        f.gates["http://h/a"] = threading.Event()
        s = self.make(f)
        s.handle(get_line((1, "http://h/a")))
        self.assertTrue(wait_for(lambda: len(f.calls) == 1))
        s.handle(json.dumps({"drop": [1]}))
        s.handle(get_line((1, "http://h/a")))
        self.assertTrue(wait_for(lambda: len(f.calls) == 2))
        f.gates["http://h/a"].set()
        self.assertTrue(s.wait_idle())
        self.assertEqual(len(self.out), 1)
        self.assertEqual(self.out[0]["i"], 1)

    def test_duplicate_get_ignored(self):
        f = FakeFetch()
        f.gates["http://h/a"] = threading.Event()
        s = self.make(f)
        s.handle(get_line((1, "http://h/a")))
        s.handle(get_line((1, "http://h/a")))
        self.assertTrue(wait_for(lambda: f.calls))
        time.sleep(0.1)
        f.gates["http://h/a"].set()
        self.assertTrue(s.wait_idle())
        self.assertEqual(len(f.calls), 1)
        self.assertEqual(len(self.out), 1)

    def test_bad_input_ignored(self):
        s = self.make()
        for line in ("", "not json", "[]", "5", '{"get": "x"}', '{"get": [{"i": "a", "url": 1}]}',
                     '{"get": [{"i": 1}]}', '{"get": [null, 3]}', '{"drop": ["x", null]}', '{"drop": 5}', '{"unknown": 1}'):
            s.handle(line)
        self.assertTrue(s.wait_idle())
        self.assertEqual(self.out, [])
        self.assertEqual(self.fetch.calls, [])

    def test_fuse_blocks_host_after_three_net_failures(self):
        f = FakeFetch()
        for k in range(1, 4):
            f.results["http://bad/%d" % k] = {"ok": False, "why": "net"}
        s = self.make(f)
        for k in range(1, 4):
            s.handle(get_line((k, "http://bad/%d" % k)))
            self.assertTrue(s.wait_idle())
        s.handle(get_line((4, "http://bad/4"), (5, "http://good/5")))
        self.assertTrue(s.wait_idle())
        self.assertNotIn("http://bad/4", f.calls)
        by_i = {o["i"]: o for o in self.out}
        self.assertEqual(by_i[4], {"i": 4, "ok": False, "why": "host"})
        self.assertTrue(by_i[5]["ok"])

    def test_pending_flushed_when_host_trips(self):
        f = FakeFetch()
        s = self.make(f, max_parallel=1)
        urls = ["http://bad/%d" % k for k in range(1, 7)]
        for u in urls:
            f.results[u] = {"ok": False, "why": "net"}
        s.handle(get_line(*enumerate(urls, 1)))
        self.assertTrue(s.wait_idle())
        self.assertEqual(len(f.calls), 3)
        self.assertEqual(sorted(o["why"] for o in self.out), ["host"] * 3 + ["net"] * 3)

    def test_success_and_http_errors_keep_fuse_closed(self):
        f = FakeFetch()
        seq = [{"ok": False, "why": "net"}, {"ok": False, "why": "net"}, {"ok": True, "path": "p", "bytes": 1},
               {"ok": False, "why": "net"}, {"ok": False, "why": "net"}, {"ok": False, "why": "http"},
               {"ok": False, "why": "net"}]
        for k, r in enumerate(seq):
            f.results["http://h/%d" % k] = r
        s = self.make(f)
        for k in range(len(seq)):
            s.handle(get_line((k, "http://h/%d" % k)))
            self.assertTrue(s.wait_idle())
        self.assertEqual(len(f.calls), len(seq))
        self.assertNotIn("host", [o.get("why") for o in self.out])

    def test_cancelled_results_do_not_count_for_fuse(self):
        f = FakeFetch()
        s = self.make(f)
        for k in range(5):
            f.results["http://h/%d" % k] = {"ok": False, "why": "cancel"}
            s.handle(get_line((k, "http://h/%d" % k)))
            self.assertTrue(s.wait_idle())
        self.assertEqual(len(f.calls), 5)

    def test_close_cancels_everything_and_stays_silent(self):
        f = FakeFetch()
        urls = ["http://h%d/a" % k for k in range(6)]
        for u in urls:
            f.gates[u] = threading.Event()
        s = self.make(f)
        s.handle(get_line(*enumerate(urls)))
        self.assertTrue(wait_for(lambda: len(f.calls) == 4))
        t0 = time.time()
        s.close()
        self.assertLess(time.time() - t0, 3)
        for g in f.gates.values():
            g.set()
        time.sleep(0.2)
        self.assertEqual(self.out, [])
        self.assertEqual(len(f.calls), 4)
        s.handle(get_line((9, "http://h9/a")))  # после close новые запросы игнорируются
        time.sleep(0.1)
        self.assertEqual(len(f.calls), 4)


# ---------- режим CLI ----------

class ThumbsModeCli(unittest.TestCase):
    def run_cli(self, args, stdin=""):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        return subprocess.run([sys.executable, CLI] + args, input=stdin, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=90, cwd=ROOT, env=env)

    def test_eof_ends_cleanly_stdout_only_thumb_lines(self):
        p = self.run_cli(["--thumbs", "https://example.invalid/gallery"])
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = [l for l in p.stdout.splitlines() if l.strip()]
        self.assertTrue(lines, "ожидалась строка ready")
        self.assertTrue(all(l.startswith(PREFIX) for l in lines), p.stdout)
        first = json.loads(lines[0][len(PREFIX):])
        self.assertEqual(first, {"ready": True, "route": "direct"})

    def test_requires_url(self):
        self.assertEqual(self.run_cli(["--thumbs"]).returncode, 2)

    def test_rejects_info_combination(self):
        self.assertEqual(self.run_cli(["--thumbs", "--info", "https://example.invalid/g"]).returncode, 2)


if __name__ == "__main__":
    unittest.main()
