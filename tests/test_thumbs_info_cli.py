"""B2, ядро: --info --with-thumbs на модели (подставной gallery-dl, без сети). Поле thumbs необязательное: без флага
вывод --info и набор вызовов gallery-dl прежние. Для плоской галереи один вызов -j, для вложенной лишних запросов нет."""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_cli as c

FAKE = r'''
import json, os, sys
a = sys.argv[1:]
log = os.environ.get("FAKE_LOG")
if log:
    open(log, "a").write(" ".join(a) + "\n")
flat = bool(os.environ.get("FAKE_FLAT"))
jmode = os.environ.get("FAKE_J", "ok")
B = "http://127.0.0.1:9"
files = [B + "/f%d.jpg" % k for k in range(1, 6)]
pages = [B + "/page%d" % k for k in range(1, 6)]
if "--print-to-file" in a:
    sys.exit(0)
if "-g" in a:
    print("\n".join(files if flat else pages))
elif "-G" in a:
    print("\n".join(files))
elif "-j" in a:
    if jmode == "fail":
        sys.exit(1)
    if jmode == "garbage":
        print("this is not json [")
        sys.exit(0)
    urls = files if jmode != "mismatch" else list(reversed(files))
    msgs = [[2, {"category": "x"}]]
    for k, u in enumerate(urls, 1):
        meta = {"filename": "n%d" % k}
        if not (jmode == "partial" and k == 2):
            meta["thumb_url"] = B + "/t%d.jpg" % k
        msgs.append([3, u, meta])
    print(json.dumps(msgs, indent=1))
else:
    sys.exit(3)
'''


class Shim:
    """Подменяет запуск «python -m gallery_dl …» на запуск подставного скрипта по пути (встроенный Python игнорирует PYTHONPATH)."""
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


class InfoThumbs(unittest.TestCase):
    ENV = ("FAKE_LOG", "FAKE_FLAT", "FAKE_J")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        script = os.path.join(self.tmp, "fake_gdl.py")
        with open(script, "w") as f:
            f.write(FAKE)
        self.old_env = {k: os.environ.get(k) for k in self.ENV}
        for k in self.ENV:
            os.environ.pop(k, None)
        os.environ["FAKE_LOG"] = os.path.join(self.tmp, "calls.log")
        self.real_subprocess = c.subprocess
        c.subprocess = Shim(c.subprocess, script)
        self.old = (c.net_ok, c.probe_origin, c.DOWNLOADS, c.CACHE, c.REPORT, c.EVENT_DIR, c.CFG)
        c.net_ok = lambda host=None: True
        c.probe_origin = lambda *a, **k: 200
        c.DOWNLOADS = os.path.join(self.tmp, "dl")
        c.CACHE, c.REPORT = os.path.join(self.tmp, "cache.json"), os.path.join(self.tmp, "report.jsonl")
        c.EVENT_DIR = os.path.join(self.tmp, "events")
        self.addCleanup(self.restore)

    def restore(self):
        c.subprocess = self.real_subprocess
        c.net_ok, c.probe_origin, c.DOWNLOADS, c.CACHE, c.REPORT, c.EVENT_DIR, c.CFG = self.old
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def main(self, *args, **env):
        for k, v in env.items():
            os.environ["FAKE_" + k.upper()] = str(v)
        old, buf = sys.argv, io.StringIO()
        sys.argv = ["x", "http://127.0.0.1:9/set/1", "--tool", "gallery", "--route", "direct", "--info"] + list(args)
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                try:
                    rc = c.main()
                except SystemExit as e:
                    rc = e.code
        finally:
            sys.argv = old
        return rc, buf.getvalue()

    def info(self, out):
        rows = [l for l in out.splitlines() if l.startswith("[RouteDL-INFO] ")]
        self.assertTrue(rows, out)
        return json.loads(rows[-1][len("[RouteDL-INFO] "):])

    def j_calls(self):
        if not os.path.exists(os.environ["FAKE_LOG"]):
            return []
        with open(os.environ["FAKE_LOG"]) as f:
            return [l for l in f.read().splitlines() if "-j" in l.split()]

    def run_info(self, *args, **env):
        rc, out = self.main(*args, **env)
        self.assertEqual(rc, 0, out)
        return self.info(out)

    # ---- без флага: прежнее поведение ----
    def test_default_has_no_thumbs_and_no_j(self):
        for flat in ("", "1"):
            info = self.run_info(flat=flat)
            self.assertNotIn("thumbs", info)
        self.assertEqual(self.j_calls(), [])

    # ---- плоская галерея ----
    def test_flat_with_flag(self):
        base = self.run_info(flat=1)
        info = self.run_info("--with-thumbs", flat=1)
        self.assertEqual(info["thumbs"], ["http://127.0.0.1:9/t%d.jpg" % k for k in range(1, 6)])
        self.assertEqual(len(info["thumbs"]), len(info["items"]))
        self.assertEqual({k: v for k, v in info.items() if k != "thumbs"}, base)  # items, sig, entries и прочее прежние
        self.assertEqual(len(self.j_calls()), 1)

    def test_flat_partial(self):
        info = self.run_info("--with-thumbs", flat=1, j="partial")
        self.assertIsNone(info["thumbs"][1])
        self.assertEqual(info["thumbs"][0], "http://127.0.0.1:9/t1.jpg")

    def test_flat_urls_mismatch(self):
        base = self.run_info(flat=1)
        info = self.run_info("--with-thumbs", flat=1, j="mismatch")
        self.assertEqual(info, base)

    def test_flat_j_failure_is_not_fatal(self):
        base = self.run_info(flat=1)
        for mode in ("fail", "garbage"):
            info = self.run_info("--with-thumbs", flat=1, j=mode)
            self.assertEqual(info, base, mode)

    # ---- вложенная галерея ----
    def test_nested_uses_files_without_extra_requests(self):
        info = self.run_info("--with-thumbs")
        self.assertEqual(info["select"], "child-range")
        self.assertEqual(info["thumbs"], info["items"])
        self.assertEqual(self.j_calls(), [])

    # ---- флаги и конфиг ----
    def test_flag_requires_info(self):
        old, err = sys.argv, io.StringIO()
        sys.argv = ["x", "http://127.0.0.1:9/set/1", "--tool", "gallery", "--route", "direct", "--with-thumbs"]
        try:
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    c.main()
        finally:
            sys.argv = old
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("только вместе с --info", err.getvalue())

    def test_config_thumbs_false_disables(self):
        c.CFG = dict(c.CFG, thumbs=False)
        for flat in ("", "1"):
            self.assertNotIn("thumbs", self.run_info("--with-thumbs", flat=flat))
        self.assertEqual(self.j_calls(), [])


if __name__ == "__main__":
    unittest.main()
