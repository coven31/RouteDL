"""Тесты маршрутизации по хостам (design_host_routing.md, раздел 5). Пишутся ДО изменения алгоритма.
Ожидаемый API (появится в патче реализации, после утверждения):
  hosts_from_urls(text, limit=8) -> {host: образец адреса}
  choose_strategy(results, domain, hosts) -> (стратегия | None, [недоступные хосты]); results: {стратегия: set(прошедшие ключи)}, порядок = приоритет
  net_storm(errors, files) -> bool
  rung_direct: при недоступном хосте из ctx["hosts"] возвращает "skip"
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_cli as c

OUT = """https://girlsreleased.com/set/1
| https://imx.to/i/aaa
| https://imx.to/i/bbb
| https://pixhost.to/show/1/a.jpg
ftp://skip.me/x
not a url
https://i.imx.to/c.jpg
"""


class Hosts(unittest.TestCase):
    def test_parse(self):
        h = c.hosts_from_urls(OUT)
        self.assertEqual(list(h), ["girlsreleased.com", "imx.to", "pixhost.to", "i.imx.to"])
        self.assertEqual(h["imx.to"], "https://imx.to/i/aaa")  # первый образец, префикс "| " снят

    def test_limit(self):
        text = "\n".join(f"https://h{i}.example/x" for i in range(12))
        self.assertEqual(len(c.hosts_from_urls(text, limit=8)), 8)

    def test_empty(self):
        self.assertEqual(c.hosts_from_urls(""), {})


class Choose(unittest.TestCase):
    def test_all_hosts(self):
        r = {"a": {"p.com", "imx.to"}, "b": {"p.com", "imx.to", "pix.to"}}
        self.assertEqual(c.choose_strategy(r, "p.com", ["imx.to", "pix.to"]), ("b", []))

    def test_most_hosts_fallback(self):
        r = {"a": {"p.com"}, "b": {"p.com", "imx.to"}}
        self.assertEqual(c.choose_strategy(r, "p.com", ["imx.to", "pix.to"]), ("b", ["pix.to"]))

    def test_tie_first_wins(self):
        r = {"a": {"p.com", "imx.to"}, "b": {"p.com", "pix.to"}}
        self.assertEqual(c.choose_strategy(r, "p.com", ["imx.to", "pix.to"])[0], "a")

    def test_origin_required(self):
        self.assertEqual(c.choose_strategy({"a": {"imx.to"}}, "p.com", ["imx.to"]), (None, []))

    def test_no_hosts(self):
        self.assertEqual(c.choose_strategy({"a": {"p.com"}}, "p.com", []), ("a", []))


class Storm(unittest.TestCase):
    def test_thresholds(self):
        self.assertTrue(c.net_storm(10, 0))
        self.assertFalse(c.net_storm(9, 0))
        self.assertFalse(c.net_storm(30, 11))
        self.assertTrue(c.net_storm(33, 11))


class Rung(unittest.TestCase):
    def setUp(self):
        self.orig = (c.probe_origin, c.run_job, dict(c.RUNGS))

    def tearDown(self):
        c.probe_origin, c.run_job = self.orig[0], self.orig[1]
        c.RUNGS.clear()
        c.RUNGS.update(self.orig[2])

    def ctx(self):
        return {"origin": "https://p.com/", "tool": "gallery",
                "hosts": {"imx.to": "https://imx.to/i/a", "pix.to": "https://pix.to/a.jpg"}}

    def test_blocked_host_skips_direct(self):
        c.probe_origin = lambda u, proxy=None, t=8: None if "imx.to" in u else 200
        c.run_job = lambda ctx, proxy: self.fail("run_job не должен вызываться")
        self.assertEqual(c.rung_direct(self.ctx())[0], "skip")

    def test_any_http_answer_is_reachable(self):
        c.probe_origin = lambda u, proxy=None, t=8: 403
        c.run_job = lambda ctx, proxy: (0, "")
        self.assertEqual(c.rung_direct(self.ctx())[:2], ("ran", 0))

    def test_without_hosts_old_behaviour(self):
        c.probe_origin = lambda u, proxy=None, t=8: 200
        c.run_job = lambda ctx, proxy: (0, "")
        x = self.ctx()
        del x["hosts"]
        self.assertEqual(c.rung_direct(x)[:2], ("ran", 0))

    def test_ladder_skip_goes_to_dpi(self):  # регрессия: уже зелёный
        c.RUNGS["direct"] = lambda ctx: ("skip", None, None)
        c.RUNGS["dpi"] = lambda ctx: ("ran", 0, "")
        ctx = {"trace": [], "chain": False, "force_chain": False, "cached_chain": False, "want_foreign": False}
        self.assertEqual(c.ladder(["direct", "dpi"], 0, ctx), (0, "dpi", False))


class Flaky(unittest.TestCase):
    def setUp(self):
        self.orig = (c.probe_origin, c.gdl_hosts)

    def tearDown(self):
        c.probe_origin, c.gdl_hosts = self.orig

    def test_one_failure_is_noise(self):
        calls = []

        def fake(u, proxy=None, t=8):
            calls.append(u)
            return None if len(calls) == 1 else 200

        c.probe_origin = fake
        self.assertEqual(c.bad_hosts({"imx.to": "https://imx.to/i/a"}, None), [])

    def test_two_failures_is_bad(self):
        c.probe_origin = lambda u, proxy=None, t=8: None
        self.assertEqual(c.bad_hosts({"imx.to": "https://imx.to/i/a"}, None), ["imx.to"])

    def test_empty_discovery_is_unknown(self):
        c.gdl_hosts = lambda ctx, proxy, flag: {}
        c.probe_origin = lambda u, proxy=None, t=8: 200
        ctx = {"tool": "gallery", "url": "https://p.com/set/1"}
        self.assertTrue(c.hosts_ok(ctx, None))
        self.assertNotIn("hosts", ctx)


if __name__ == "__main__":
    unittest.main()
