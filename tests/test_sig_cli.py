"""P3 на модели: строгий контракт выбора (--select только с --expect-sig), подпись в --info, код 6, прогресс получения списка.
Тесты написаны ДО реализации и сейчас красные. Подставной gallery-dl без кириллицы в тексте скрипта (на русской Windows
open(path, "w") пишет в cp1251, а Python читает исходник как UTF-8).

Контракт (реализует патч 26):
  main: --select-by удалён (argparse даёт код 2); --select без --expect-sig, --expect-sig без --select и неверный формат подписи: код 2.
        Режим берётся из префикса подписи: c: -> --child-range, r: -> --range.
  gallery_info: при granularity "file" добавляет "sig" (c: для вложенных, r: для плоских); при "all" и при обрезанном списке
        (больше limit) режим "all", без items и sig. items остаются списком строк.
  Загрузка с --expect-sig: ДО запуска загрузки список (-g для c:, -G для r:) запрашивается заново (в рамках текущего маршрута);
        несовпадение даёт код 6 без загрузки и без повторного подбора маршрута. ПОСЛЕ успешной загрузки список запрашивается ещё раз;
        несовпадение даёт код 6, скачанные файлы остаются, [RouteDL-RESULT] печатается.
  Строки журнала: «галерея изменилась до начала загрузки: обновите сведения и повторите» и
                  «галерея изменилась во время загрузки: проверьте файлы».
  --info: строки "[RouteDL-PROGRESS] {\\"done\\": N, \\"of\\": M}" не чаще раза в секунду, пока идёт получение списка файлов; of = число элементов (-g)."""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_cli as c
import routedl_sig as sg

FAKE = r'''
import os, sys, time
a = sys.argv[1:]
log = os.environ.get("FAKE_LOG")
if log:
    open(log, "a").write(" ".join(a) + "\n")
mode = os.environ.get("FAKE_MODE", "unique")
flat = bool(os.environ.get("FAKE_FLAT"))
change = os.environ.get("FAKE_CHANGE", "")
slow = float(os.environ.get("FAKE_SLOW", "0") or 0)
mark = os.environ.get("FAKE_MARK")
B = "http://127.0.0.1:9"
def opt(n):
    return a[a.index(n) + 1] if n in a else None
def expand(s):
    o = set()
    for p in s.split(","):
        x, _, y = p.partition("-")
        o.update(range(int(x), int(y or x) + 1))
    return o
def kids():
    ks = list(range(1, 6))
    r = opt("--range" if flat else "--child-range")
    return [k for k in ks if k in expand(r)] if r else ks
def changed():
    if change == "always":
        return True
    return change == "after_download" and bool(mark) and os.path.exists(mark)
def emit(lines, pause=0):
    for l in lines:
        print(l, flush=True)
        if pause:
            time.sleep(pause)
def files(ks):
    return [B + "/f%d.jpg" % k for k in ks] + ([B + "/extra.jpg"] if changed() else [])
def pages():
    return [B + "/page%d" % k for k in range(1, 6)] + ([B + "/page6"] if changed() else [])
if "-g" in a:
    emit(files(range(1, 6)) if flat else pages())
elif "-G" in a:
    emit(files(kids()), slow)
else:
    d = opt("-d")
    sub = os.path.join(d, "x")
    dry = "--print-to-file" in a
    evs = []
    for i, w in enumerate(a):
        if w in ("--Print-to-file", "--print-to-file"):
            e, fmt = a[i + 1].split(":", 1)
            evs.append((e, fmt, a[i + 2]))
    def put(ev, path, k):
        for e, fmt, f in evs:
            if e == ev:
                line = fmt.replace("{_path}", path)
                for key in ("token", "id", "hash", "md5"):
                    line = line.replace("{%s}" % key, "tok%d" % k if key == "token" else "None")
                open(f, "a").write(line + "\n")
    if not dry:
        os.makedirs(sub, exist_ok=True)
        if mark:
            open(mark, "w").close()
    for k in kids():
        path = os.path.join(sub, "img_%d.jpg" % k)
        if dry:
            put("after", path, k)
            continue
        put("prepare", sub + os.sep, k)
        if os.path.exists(path):
            put("skip", path, k)
            print("# " + path)
        else:
            open(path, "w").write("data%d" % k)
            put("after", path, k)
            print(path)
'''

B = "http://127.0.0.1:9"
PAGES = [f"{B}/page{k}" for k in range(1, 6)]
FILES = [f"{B}/f{k}.jpg" for k in range(1, 6)]
SIG_C = sg.make_sig("c", PAGES)
SIG_R = sg.make_sig("r", FILES)
ENV_KEYS = ("FAKE_LOG", "FAKE_MODE", "FAKE_FLAT", "FAKE_CHANGE", "FAKE_SLOW", "FAKE_MARK")


class Shim:
    """Подменяет «python -m gallery_dl …» запуском подставного скрипта по пути (встроенный Python игнорирует PYTHONPATH)."""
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


def text_of(urls):
    return "\n".join(urls) + "\n"


class Info(unittest.TestCase):
    """gallery_info без запуска процессов."""
    def test_sig_nested(self):
        r = c.gallery_info(text_of(PAGES), text_of(FILES))
        self.assertEqual((r["granularity"], r["select"]), ("file", "child-range"))
        self.assertEqual(r["sig"], sg.make_sig("c", PAGES))

    def test_sig_flat(self):
        r = c.gallery_info(text_of(FILES), text_of(FILES))
        self.assertEqual((r["granularity"], r["select"]), ("file", "range"))
        self.assertEqual(r["sig"], sg.make_sig("r", FILES))

    def test_items_stay_strings(self):
        r = c.gallery_info(text_of(PAGES), text_of(FILES))
        self.assertEqual(r["items"], FILES)

    def test_no_sig_in_all_mode(self):
        r = c.gallery_info(text_of([f"{B}/g/1"]), text_of(FILES))
        self.assertEqual(r["granularity"], "all")
        self.assertNotIn("sig", r)
        self.assertNotIn("items", r)

    def test_truncated_list_is_all_mode(self):
        r = c.gallery_info(text_of(FILES), text_of(FILES), limit=2)
        self.assertEqual((r["granularity"], r["truncated"]), ("all", True))
        self.assertNotIn("sig", r)
        self.assertNotIn("items", r)

    def test_exactly_limit_is_not_truncated(self):
        r = c.gallery_info(text_of(FILES), text_of(FILES), limit=5)
        self.assertEqual((r["granularity"], r["truncated"]), ("file", False))
        self.assertIn("sig", r)


class E2E(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        script = os.path.join(self.tmp, "fake_gdl.py")
        with open(script, "w") as f:
            f.write(FAKE)
        self.old_env = {k: os.environ.get(k) for k in ENV_KEYS}
        for k in ENV_KEYS:
            os.environ.pop(k, None)
        os.environ["FAKE_LOG"] = os.path.join(self.tmp, "calls.log")
        os.environ["FAKE_MARK"] = os.path.join(self.tmp, "downloaded.mark")
        self.real_subprocess = c.subprocess
        c.subprocess = Shim(c.subprocess, script)
        self.old = (c.net_ok, c.probe_origin, c.DOWNLOADS, c.CACHE, c.REPORT, c.EVENT_DIR, getattr(c, "NAMES_CACHE_DIR", None))
        c.net_ok = lambda host=None: True
        c.probe_origin = lambda *a, **k: 200
        c.DOWNLOADS = os.path.join(self.tmp, "dl")
        c.CACHE, c.REPORT = os.path.join(self.tmp, "cache.json"), os.path.join(self.tmp, "report.jsonl")
        c.EVENT_DIR = os.path.join(self.tmp, "events")
        c.NAMES_CACHE_DIR = os.path.join(self.tmp, "names")
        self.dl = os.path.join(c.DOWNLOADS, "gallery", "x")

    def tearDown(self):
        c.subprocess = self.real_subprocess
        (c.net_ok, c.probe_origin, c.DOWNLOADS, c.CACHE, c.REPORT, c.EVENT_DIR, cache_dir) = self.old
        if cache_dir is None:
            if hasattr(c, "NAMES_CACHE_DIR"):
                del c.NAMES_CACHE_DIR
        else:
            c.NAMES_CACHE_DIR = cache_dir
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def main(self, *args, **env):
        for k, v in env.items():
            os.environ["FAKE_" + k.upper()] = str(v)
        old, buf = sys.argv, io.StringIO()
        sys.argv = ["x", "http://127.0.0.1:9/set/1", "--tool", "gallery", "--route", "direct"] + list(args)
        try:
            with contextlib.redirect_stdout(buf):
                rc = c.main()
        finally:
            sys.argv = old
        return rc, buf.getvalue()

    def rejected(self, *args):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            self.main(*args)
        return cm.exception.code

    def result(self, out):
        line = next((l for l in out.splitlines() if l.startswith("[RouteDL-RESULT] ")), None)
        return json.loads(line[len("[RouteDL-RESULT] "):]) if line else None

    def info(self, out):
        ls = [l for l in out.splitlines() if l.startswith("[RouteDL-INFO] ")]
        return json.loads(ls[-1][len("[RouteDL-INFO] "):])

    def calls(self, needle):
        if not os.path.exists(os.environ["FAKE_LOG"]):
            return []
        with open(os.environ["FAKE_LOG"]) as f:
            return [l for l in f.read().splitlines() if needle in l]

    def files(self):
        return sorted(os.listdir(self.dl)) if os.path.isdir(self.dl) else []

    # ---- аргументы ----
    def test_select_without_sig_rejected(self):
        self.assertEqual(self.rejected("--select", "2-3"), 2)
        self.assertEqual(self.calls("-d "), [])

    def test_select_by_removed(self):
        self.assertEqual(self.rejected("--select", "2-3", "--select-by", "child-range", "--expect-sig", SIG_C), 2)

    def test_expect_sig_without_select_rejected(self):
        self.assertEqual(self.rejected("--expect-sig", SIG_C), 2)

    def test_bad_sig_rejected(self):
        for bad in ("", "c:123", "x:0123456789ab", "C:0123456789AB", "0123456789ab"):
            self.assertEqual(self.rejected("--select", "1", "--expect-sig", bad), 2, repr(bad))

    # ---- режим по префиксу ----
    def test_child_range_from_prefix(self):
        rc, out = self.main("--select", "2-3", "--expect-sig", SIG_C)
        r = self.result(out)
        self.assertEqual((rc, r["selected"], r["saved"]), (0, 2, 2))
        self.assertTrue(self.calls("--child-range 2-3"))
        self.assertFalse(self.calls("--range 2-3"))
        self.assertEqual(self.files(), ["img_2.jpg", "img_3.jpg"])

    def test_range_from_prefix_on_flat_gallery(self):
        rc, out = self.main("--select", "1,3", "--expect-sig", SIG_R, flat=1)
        r = self.result(out)
        self.assertEqual((rc, r["selected"], r["saved"]), (0, 2, 2))
        self.assertTrue(self.calls("--range 1,3"))
        self.assertFalse([l for l in self.calls("--Print-to-file") if "--child-range" in l])  # разведка хостов не в счёт
        self.assertEqual(self.files(), ["img_1.jpg", "img_3.jpg"])

    # ---- защита от изменения галереи ----
    def test_unchanged_gallery_gives_0(self):
        rc, out = self.main("--select", "2-3", "--expect-sig", SIG_C)
        self.assertEqual(rc, 0)
        self.assertNotIn("галерея изменилась", out)

    def test_change_before_download_gives_6_and_downloads_nothing(self):
        rc, out = self.main("--select", "2-3", "--expect-sig", SIG_C, change="always")
        self.assertEqual(rc, 6)
        self.assertIn("галерея изменилась до начала загрузки", out)
        self.assertEqual(self.calls("--Print-to-file"), [])  # ничего не качалось
        self.assertEqual(self.calls("--print-to-file"), [])  # даже холостого прохода имён не было
        self.assertIsNone(self.result(out))
        self.assertEqual(self.files(), [])
        self.assertEqual(out.count("маршрут:"), 1)  # код 6 не запускает лестницу заново
        self.assertTrue(not os.path.isdir(c.EVENT_DIR) or os.listdir(c.EVENT_DIR) == [])

    def test_change_during_download_gives_6_and_keeps_files(self):
        rc, out = self.main("--select", "2-3", "--expect-sig", SIG_C, change="after_download")
        r = self.result(out)
        self.assertEqual(rc, 6)
        self.assertEqual((r["saved"], r["selected"]), (2, 2))
        self.assertIn("галерея изменилась во время загрузки", out)
        self.assertEqual(self.files(), ["img_2.jpg", "img_3.jpg"])  # скачанное остаётся
        self.assertEqual(os.listdir(c.EVENT_DIR), [])

    def test_flat_change_during_download_gives_6(self):
        rc, out = self.main("--select", "1", "--expect-sig", SIG_R, flat=1, change="after_download")
        self.assertEqual(rc, 6)
        self.assertEqual(self.result(out)["saved"], 1)

    def test_foreign_signature_gives_6(self):  # подпись от другой галереи: тот же путь, что и при изменении
        rc, out = self.main("--select", "2-3", "--expect-sig", sg.make_sig("c", PAGES[:4]))
        self.assertEqual(rc, 6)
        self.assertEqual(self.calls("--Print-to-file"), [])

    # ---- --info ----
    def test_info_nested_has_child_sig(self):
        rc, out = self.main("--info")
        d = self.info(out)
        self.assertEqual(rc, 0)
        self.assertEqual((d["granularity"], d["select"], d["sig"]), ("file", "child-range", SIG_C))
        self.assertEqual(d["items"], FILES)

    def test_info_flat_has_range_sig(self):
        rc, out = self.main("--info", flat=1)
        d = self.info(out)
        self.assertEqual((d["select"], d["sig"]), ("range", SIG_R))

    def test_sig_from_info_is_accepted_by_download(self):
        _, out = self.main("--info")
        sig = self.info(out)["sig"]
        rc, out = self.main("--select", "1", "--expect-sig", sig)
        self.assertEqual((rc, self.result(out)["saved"]), (0, 1))

    # ---- прогресс получения списка ----
    def test_info_progress(self):
        rc, out = self.main("--info", slow=0.5)
        self.assertEqual(rc, 0)
        prog = [json.loads(l.split(" ", 1)[1]) for l in out.splitlines() if l.startswith("[RouteDL-PROGRESS] ")]
        self.assertTrue(prog)
        self.assertLessEqual(len(prog), 4)  # не чаще раза в секунду
        self.assertTrue(all(p["of"] == 5 and 1 <= p["done"] <= 5 for p in prog))
        done = [p["done"] for p in prog]
        self.assertEqual(done, sorted(done))
        self.assertLess(out.index("[RouteDL-PROGRESS]"), out.rindex("[RouteDL-INFO]"))

    def test_info_without_slow_list_needs_no_progress(self):
        rc, out = self.main("--info")
        self.assertEqual(rc, 0)
        self.assertEqual(self.info(out)["sig"], SIG_C)


if __name__ == "__main__":
    unittest.main()
