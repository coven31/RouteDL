"""P1 на модели: сквозные проверки ядра с подставным gallery-dl (без сети). Проверяют код 7, строку результата, чистоту файлов
событий, отсутствие повторного запуска лестницы, запасной путь для версии без событий, отсутствие событий в --info."""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_cli as c
import routedl_sig as sg

SIG_C = sg.make_sig("c", [f"http://127.0.0.1:9/page{k}" for k in range(1, 6)])  # список -g подставного gallery-dl

FAKE = r'''
import os, sys
a = sys.argv[1:]
log = os.environ.get("FAKE_LOG")
if log:
    open(log, "a").write(" ".join(a) + "\n")
mode = os.environ.get("FAKE_MODE", "collide")
if "--print-to-file" in a:
    sys.exit(0)  # P2 dry run: no files, no events
def opt(n):
    return a[a.index(n) + 1] if n in a else None
def expand(s):
    o = set()
    for p in s.split(","):
        x, _, y = p.partition("-")
        o.update(range(int(x), int(y or x) + 1))
    return o
kids = list(range(1, 6))
cr = opt("--child-range")
if cr:
    kids = [k for k in kids if k in expand(cr)]
B = "http://127.0.0.1:9"
if "-g" in a:
    print("\n".join(f"{B}/page{k}" for k in range(1, 6)))
elif "-G" in a:
    print("\n".join(f"{B}/f{k}.jpg" for k in kids))
else:
    if mode == "noevents" and "--Print-to-file" in a:
        print("gallery-dl: error: unrecognized arguments: --Print-to-file")
        sys.exit(2)
    d = opt("-d")
    sub = os.path.join(d, "x")
    os.makedirs(sub, exist_ok=True)
    evs = []
    for i, w in enumerate(a):
        if w == "--Print-to-file":
            e, fmt = a[i + 1].split(":", 1)
            evs.append((e, fmt, a[i + 2]))
    def emit(ev, path):
        for e, fmt, f in evs:
            if e == ev:
                open(f, "a").write(fmt.replace("{_path}", path) + "\n")
    for k in kids:
        path = os.path.join(sub, "img.jpg" if mode == "collide" else f"img_{k}.jpg")
        emit("prepare", sub + os.sep)
        if mode == "fail":
            emit("error", path)
            print("[x][error] HttpError: 404")
            continue
        if os.path.exists(path):
            emit("skip", path)
            print("# " + path)
        else:
            open(path, "w").write("data%d" % k)
            emit("after", path)
            print(path)
    if mode == "fail":
        sys.exit(1)
'''


class Shim:
    """Подменяет запуск «python -m gallery_dl …» на запуск подставного скрипта по пути. Модуль по имени не годится:
    встроенный Python (runtime\\python) игнорирует PYTHONPATH и запустил бы настоящий gallery-dl."""
    def __init__(self, real, script):
        self.real, self.script = real, script

    def _fix(self, cmd):
        if isinstance(cmd, list) and "-m" in cmd and "gallery_dl" in cmd:
            i = cmd.index("-m")
            return cmd[:i] + [self.script] + cmd[i + 2:]
        return cmd

    def Popen(self, cmd, *a, **k):
        return self.real.Popen(self._fix(cmd), *a, **k)

    def run(self, cmd, *a, **k):
        return self.real.run(self._fix(cmd), *a, **k)

    def __getattr__(self, name):
        return getattr(self.real, name)


class Build(unittest.TestCase):
    def test_events_only_for_gallery_downloads(self):
        g = c.build_cmd("gallery", "https://x/", None, None, False, "1080", events="E.log")
        self.assertEqual(g.count("--Print-to-file"), 4)
        self.assertIn("after:A|{_path}", g)
        self.assertNotIn("--Print-to-file", c.build_cmd("gallery", "https://x/", None, None, False, "1080", info=True, events="E.log"))
        self.assertNotIn("--Print-to-file", c.build_cmd("gallery", "https://x/", None, None, False, "1080"))
        self.assertNotIn("--Print-to-file", c.build_cmd("yt", "https://x/", None, None, False, "1080", events="E.log"))

    def test_count_done_ignores_prepare(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "e.log")
            with open(p, "w") as f:
                f.write("P|d/\nA|d/1\nP|d/\nS|d/2\nE|d/3\n")
            self.assertEqual(c.count_done(p), 2)
            self.assertEqual(c.count_done(os.path.join(d, "none")), 0)


class E2E(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        script = os.path.join(self.tmp, "fake_gdl.py")
        with open(script, "w") as f:
            f.write(FAKE)
        self.old_env = {k: os.environ.get(k) for k in ("FAKE_LOG", "FAKE_MODE")}
        os.environ["FAKE_LOG"] = os.path.join(self.tmp, "calls.log")
        self.real_subprocess = c.subprocess
        c.subprocess = Shim(c.subprocess, script)
        self.old = (c.net_ok, c.probe_origin, c.DOWNLOADS, c.CACHE, c.REPORT, c.EVENT_DIR)
        c.net_ok = lambda host=None: True
        c.probe_origin = lambda *a, **k: 200
        c.DOWNLOADS = os.path.join(self.tmp, "dl")
        c.CACHE, c.REPORT = os.path.join(self.tmp, "cache.json"), os.path.join(self.tmp, "report.jsonl")
        c.EVENT_DIR = os.path.join(self.tmp, "events")

    def tearDown(self):
        c.subprocess = self.real_subprocess
        c.net_ok, c.probe_origin, c.DOWNLOADS, c.CACHE, c.REPORT, c.EVENT_DIR = self.old
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def main(self, *args, mode="collide"):
        os.environ["FAKE_MODE"] = mode
        old, buf = sys.argv, io.StringIO()
        sys.argv = ["x", "http://127.0.0.1:9/set/1", "--tool", "gallery", "--route", "direct"] + list(args)
        try:
            with contextlib.redirect_stdout(buf):
                rc = c.main()
        finally:
            sys.argv = old
        return rc, buf.getvalue()

    def result(self, out):
        line = next((l for l in out.splitlines() if l.startswith("[RouteDL-RESULT] ")), None)
        return json.loads(line[len("[RouteDL-RESULT] "):]) if line else None

    def calls(self, needle):
        with open(os.environ["FAKE_LOG"]) as f:
            return [l for l in f.read().splitlines() if needle in l and "--print-to-file" not in l]

    def test_collision_gives_7_and_runs_once(self):
        rc, out = self.main(mode="collide")
        r = self.result(out)
        self.assertEqual(rc, 7)
        self.assertEqual((r["saved"], r["skipped_collision"], r["selected"]), (1, 4, 5))
        self.assertEqual(len(self.calls("-d ")), 1)  # лестница не перезапускалась из-за кода 7
        self.assertEqual(os.listdir(c.EVENT_DIR), [])  # файл событий удалён
        self.assertIn("пропущено из-за одинаковых имён 4", out)

    def test_clean_gives_0(self):
        rc, out = self.main(mode="unique")
        self.assertEqual(rc, 0)
        self.assertEqual(self.result(out)["saved"], 5)

    def test_select_counts_only_selected(self):
        rc, out = self.main("--select", "2-3", "--expect-sig", SIG_C, mode="unique")
        r = self.result(out)
        self.assertEqual((rc, r["selected"], r["saved"]), (0, 2, 2))
        self.assertTrue(self.calls("--child-range 2-3"))

    def test_events_unsupported_falls_back(self):
        rc, out = self.main(mode="noevents")
        self.assertEqual(rc, 0)
        self.assertIsNone(self.result(out))
        self.assertIn("не поддерживает события", out)
        self.assertEqual(len(self.calls("-d ")), 2)
        self.assertEqual(os.listdir(c.EVENT_DIR), [])

    def test_network_style_failure_keeps_its_code(self):
        rc, out = self.main(mode="fail")
        self.assertEqual(rc, 1)  # код 7 подменяет только успех, не реальную ошибку
        self.assertEqual(self.result(out)["failed"], 5)

    def test_info_has_no_events(self):
        rc, out = self.main("--info")
        self.assertEqual(rc, 0)
        self.assertFalse(self.calls("--Print-to-file"))
        self.assertIsNone(self.result(out))

    def test_bad_select_rejected(self):
        for bad in ("", "0", "3-1", "a"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                self.main("--select", bad)
            self.assertEqual(cm.exception.code, 2, repr(bad))


if __name__ == "__main__":
    unittest.main()
