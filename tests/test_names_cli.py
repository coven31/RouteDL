"""P2 на модели: сквозные проверки ядра с подставным gallery-dl (без сети). Тесты написаны ДО реализации и сейчас красные.

Контракт интеграции в routedl_cli (реализует патч 24):
  build_cmd(..., config=None)       при config и не info: перед адресом добавляется «-c <файл>» (для yt и info игнорируется)
  NAMES_CACHE_DIR                   каталог кэша планов имён (тесты подменяют)
  Перед загрузкой галереи и в --info один раз выполняется холостой проход:
      gallery_dl -d <каталог> --print-to-file "after:A|{_path}|{token}|{id}|{hash}|{md5}" <файл> <адрес целиком, без --select>
  план (routedl_names.make_plan) кэшируется; правило пишется во временный файл настроек в EVENT_DIR, после задания файл удаляется.
  --info: в JSON добавляются "warnings" (["names_collide:K"] или []) и "name_key" (ключ или null).
  Строки журнала: «имена файлов: у {lost} из {n} файлов одинаковые имена, добавляю к ним ключ {key}»,
                  «имена файлов: у {lost} файлов одинаковые имена и нет уникального ключа, сохранится только первый из группы»,
                  «имена файлов: план не получен, загрузка без переименования»."""
import contextlib, io, json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_cli as c
import routedl_sig as sg

SIG_C = sg.make_sig("c", [f"http://127.0.0.1:9/page{k}" for k in range(1, 6)])  # список -g подставного gallery-dl

FAKE = r'''
import json, os, sys
a = sys.argv[1:]
log = os.environ.get("FAKE_LOG")
if log:
    open(log, "a").write(" ".join(a) + "\n")
mode = os.environ.get("FAKE_MODE", "collide")
collide = mode.startswith("collide") or mode == "nokey"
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
def token(k):
    return None if mode == "nokey" else "tok%d" % k
rule = json.load(open(opt("-c"), encoding="utf-8"))["extractor"]["filename"] if "-c" in a else None
def name_for(k):
    base = "img" if collide else "img_%d" % k
    if rule:
        for cond, fmt in rule.items():
            if cond and eval(cond, {}, {"token": token(k)}):
                return fmt.replace("{filename}", base).replace("{token}", str(token(k))).replace("{extension}", "jpg")
    return base + ".jpg"
B = "http://127.0.0.1:9"
if "-g" in a:
    print("\n".join(f"{B}/page{k}" for k in range(1, 6)))
elif "-G" in a:
    print("\n".join(f"{B}/f{k}.jpg" for k in kids))
else:
    d = opt("-d")
    sub = os.path.join(d, "x")
    dry = "--print-to-file" in a
    if dry and os.environ.get("FAKE_DRY_FAIL"):
        print("[x][error] HttpError: 500")
        sys.exit(1)
    if mode.endswith("noevents") and "--Print-to-file" in a:
        print("gallery-dl: error: unrecognized arguments: --Print-to-file")
        sys.exit(2)
    evs = []
    for i, w in enumerate(a):
        if w in ("--Print-to-file", "--print-to-file"):
            e, fmt = a[i + 1].split(":", 1)
            evs.append((e, fmt, a[i + 2]))
    def emit(ev, path, k=None):
        for e, fmt, f in evs:
            if e == ev:
                line = fmt.replace("{_path}", path)
                line = line.replace("{token}", str(token(k))).replace("{id}", "None").replace("{hash}", "None").replace("{md5}", "None")
                open(f, "a").write(line + "\n")
    if not dry:
        os.makedirs(sub, exist_ok=True)
    for k in kids:
        path = os.path.join(sub, name_for(k))
        if dry:
            emit("after", path, k)
            continue
        emit("prepare", sub + os.sep, k)
        if os.path.exists(path):
            emit("skip", path, k)
            print("# " + path)
        else:
            open(path, "w").write("data%d" % k)
            emit("after", path, k)
            print(path)
'''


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


class Build(unittest.TestCase):
    def cmd(self, **kw):
        return c.build_cmd("gallery", "https://x/", None, None, False, "1080", **kw)

    def test_config_before_url(self):
        cmd = self.cmd(config="N.json")
        self.assertEqual(cmd[-3:], ["-c", "N.json", "https://x/"])

    def test_config_absent_by_default(self):
        self.assertNotIn("-c", self.cmd())

    def test_config_ignored_for_info_and_yt(self):
        self.assertNotIn("-c", self.cmd(info=True, config="N.json"))
        self.assertNotIn("-c", c.build_cmd("yt", "https://x/", None, None, False, "1080", config="N.json"))

    def test_config_with_select(self):
        cmd = self.cmd(config="N.json", select=["--child-range", "2-3"])
        self.assertEqual(cmd[-5:], ["--child-range", "2-3", "-c", "N.json", "https://x/"])


class E2E(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        script = os.path.join(self.tmp, "fake_gdl.py")
        with open(script, "w") as f:
            f.write(FAKE)
        self.old_env = {k: os.environ.get(k) for k in ("FAKE_LOG", "FAKE_MODE", "FAKE_DRY_FAIL")}
        os.environ["FAKE_LOG"] = os.path.join(self.tmp, "calls.log")
        os.environ.pop("FAKE_DRY_FAIL", None)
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

    def info(self, out):
        ls = [l for l in out.splitlines() if l.startswith("[RouteDL-INFO] ")]
        return json.loads(ls[-1][len("[RouteDL-INFO] "):])

    def calls(self, needle):
        if not os.path.exists(os.environ["FAKE_LOG"]):
            return []
        with open(os.environ["FAKE_LOG"]) as f:
            return [l for l in f.read().splitlines() if needle in l]

    def downloads(self):
        return self.calls("--Print-to-file")

    def probes(self):
        return self.calls("--print-to-file")

    def files(self):
        return sorted(os.listdir(self.dl)) if os.path.isdir(self.dl) else []

    # ---- загрузка ----
    def test_collision_is_resolved(self):
        rc, out = self.main(mode="collide")
        r = self.result(out)
        self.assertEqual(rc, 0)
        self.assertEqual((r["saved"], r["skipped_collision"], r["selected"]), (5, 0, 5))
        self.assertEqual(self.files(), [f"img_tok{k}.jpg" for k in range(1, 6)])
        self.assertEqual(len(self.downloads()), 1)
        self.assertIn(" -c ", self.downloads()[0])
        self.assertIn("ключ token", out)
        self.assertEqual(os.listdir(c.EVENT_DIR), [])  # файл настроек и файл событий удалены

    def test_no_conflict_no_config_but_one_probe(self):
        rc, out = self.main(mode="unique")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.probes()), 1)
        self.assertNotIn(" -c ", self.downloads()[0])
        self.assertEqual(self.files(), [f"img_{k}.jpg" for k in range(1, 6)])

    def test_probe_is_whole_gallery_and_writes_nothing(self):
        self.main("--select", "2-3", "--expect-sig", SIG_C, mode="collide")
        (probe,) = self.probes()
        self.assertNotIn("--child-range", probe)
        self.assertNotIn("--range", probe)
        self.assertNotIn("--Print-to-file", probe)

    def test_selection_uses_full_plan(self):
        rc, out = self.main("--select", "2-3", "--expect-sig", SIG_C, mode="collide")
        r = self.result(out)
        self.assertEqual((rc, r["selected"], r["saved"]), (0, 2, 2))
        self.assertEqual(self.files(), ["img_tok2.jpg", "img_tok3.jpg"])

    def test_names_stable_between_selections(self):
        self.main("--select", "1", "--expect-sig", SIG_C, mode="collide")
        rc, out = self.main(mode="collide")
        r = self.result(out)
        self.assertEqual(rc, 0)
        self.assertEqual((r["saved"], r["skipped_existing"], r["skipped_collision"]), (4, 1, 0))
        self.assertEqual(self.files(), [f"img_tok{k}.jpg" for k in range(1, 6)])

    def test_second_run_uses_cache_and_skips_all(self):
        self.main(mode="collide")
        rc, out = self.main(mode="collide")
        r = self.result(out)
        self.assertEqual(rc, 0)
        self.assertEqual((r["saved"], r["skipped_existing"], r["skipped_collision"]), (0, 5, 0))
        self.assertEqual(len(self.probes()), 1)  # план взят из кэша
        self.assertEqual(len(os.listdir(c.NAMES_CACHE_DIR)), 1)

    def test_no_key_warns_and_gives_7(self):
        rc, out = self.main(mode="nokey")
        r = self.result(out)
        self.assertEqual(rc, 7)
        self.assertEqual((r["saved"], r["skipped_collision"]), (1, 4))
        self.assertNotIn(" -c ", self.downloads()[0])
        self.assertIn("сохранится только первый из группы", out)

    def test_probe_failure_is_not_fatal(self):
        os.environ["FAKE_DRY_FAIL"] = "1"
        rc, out = self.main(mode="collide")
        self.assertEqual(rc, 7)  # без плана остаётся защита P1
        self.assertEqual(self.result(out)["skipped_collision"], 4)
        self.assertNotIn(" -c ", self.downloads()[0])
        self.assertIn("план не получен", out)
        self.assertFalse(os.path.isdir(c.NAMES_CACHE_DIR) and os.listdir(c.NAMES_CACHE_DIR))  # неудача не кэшируется

    def test_config_survives_events_fallback(self):
        rc, out = self.main(mode="collide_noevents")
        self.assertEqual(rc, 0)
        calls = self.calls("-d ")
        real = [l for l in calls if "--print-to-file" not in l]
        self.assertEqual(len(real), 2)
        self.assertTrue(all(" -c " in l for l in real))
        self.assertEqual(self.files(), [f"img_tok{k}.jpg" for k in range(1, 6)])

    # ---- --info ----
    def test_info_reports_key(self):
        rc, out = self.main("--info", mode="collide")
        d = self.info(out)
        self.assertEqual(rc, 0)
        self.assertEqual((d["name_key"], d["warnings"]), ("token", []))
        self.assertEqual(d["granularity"], "file")  # прежний контракт не сломан
        self.assertEqual(self.downloads(), [])  # --info ничего не качает и без --Print-to-file

    def test_info_reports_collision_without_key(self):
        rc, out = self.main("--info", mode="nokey")
        d = self.info(out)
        self.assertEqual((d["name_key"], d["warnings"]), (None, ["names_collide:4"]))

    def test_info_no_conflict(self):
        rc, out = self.main("--info", mode="unique")
        d = self.info(out)
        self.assertEqual((d["name_key"], d["warnings"]), (None, []))

    def test_info_then_download_probe_once(self):
        self.main("--info", mode="collide")
        self.main(mode="collide")
        self.assertEqual(len(self.probes()), 1)  # кэш общий для --info и загрузки


if __name__ == "__main__":
    unittest.main()
