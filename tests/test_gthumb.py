"""B2, GUI без Qt (routedl_gthumb.py): ключ и чистка кэша, видимый диапазон, разбор строк ядра, обрезка 4:3, лимиты декодирования,
контроллер плиток (что грузить из кэша, что запрашивать у ядра, что снимать) и его совместимость с протоколом ядра."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import routedl_gthumb as gt  # noqa: E402
import routedl_thumbs as th  # noqa: E402

PREFIX = "[RouteDL-THUMB] "
GAL = "https://gal.example/set/1"


class CacheKey(unittest.TestCase):
    def test_shape_and_stability(self):
        k = gt.cache_key("https://h.example/t/1.jpg", GAL)
        self.assertRegex(k, r"^[0-9a-f]{16}$")
        self.assertEqual(k, gt.cache_key("https://h.example/t/1.jpg", GAL))

    def test_depends_on_both_urls(self):
        a = gt.cache_key("https://h.example/t/1.jpg", GAL)
        self.assertNotEqual(a, gt.cache_key("https://h.example/t/2.jpg", GAL))
        self.assertNotEqual(a, gt.cache_key("https://h.example/t/1.jpg", "https://gal.example/set/2"))

    def test_no_concatenation_collision(self):
        self.assertNotEqual(gt.cache_key("ab", "c"), gt.cache_key("a", "bc"))

    def test_file_path(self):
        p = gt.cache_file(os.path.join("x", "thumbs"), "0123456789abcdef")
        self.assertEqual(p, os.path.join("x", "thumbs", "0123456789abcdef.jpg"))


class PurgePlan(unittest.TestCase):
    NOW = 10_000_000.0
    DAY = 86400

    def test_expired_removed(self):
        e = [("a", self.NOW - 8 * self.DAY, 10), ("b", self.NOW - 6 * self.DAY, 10)]
        self.assertEqual(gt.purge_plan(e, self.NOW), ["a"])

    def test_size_limit_removes_oldest_first(self):
        e = [("new", self.NOW - 10, 60), ("old", self.NOW - 300, 60), ("mid", self.NOW - 100, 60)]
        self.assertEqual(gt.purge_plan(e, self.NOW, max_bytes=130), ["old"])
        self.assertEqual(gt.purge_plan(e, self.NOW, max_bytes=70), ["old", "mid"])

    def test_expired_do_not_count_twice(self):
        e = [("dead", self.NOW - 9 * self.DAY, 100), ("live", self.NOW - 10, 100)]
        self.assertEqual(gt.purge_plan(e, self.NOW, max_bytes=100), ["dead"])

    def test_nothing_to_do(self):
        self.assertEqual(gt.purge_plan([], self.NOW), [])
        self.assertEqual(gt.purge_plan([("a", self.NOW, 5)], self.NOW), [])

    def test_defaults(self):
        self.assertEqual(gt.CACHE_TTL, 7 * self.DAY)
        self.assertEqual(gt.CACHE_MAX, 200 * 2 ** 20)
        self.assertEqual(gt.THUMB_W, 320)
        self.assertEqual(gt.MAX_PIXELS, 40_000_000)

    def test_scan_cache(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("a.jpg", "b.jpg", "c.txt", "d.jpg.part"):
                with open(os.path.join(d, name), "wb") as f:
                    f.write(b"12345")
            got = sorted(os.path.basename(p) for p, _m, _s in gt.scan_cache(d))
            self.assertEqual(got, ["a.jpg", "b.jpg"])
            self.assertEqual({s for _p, _m, s in gt.scan_cache(d)}, {5})
        self.assertEqual(gt.scan_cache(os.path.join(tempfile.gettempdir(), "routedl_no_such_dir_zz")), [])


class VisibleRange(unittest.TestCase):
    def vr(self, scroll, margin_rows=1, **kw):
        a = dict(view_h=400, row_h=140, cols=4, total=100)
        a.update(kw)
        return gt.visible_range(scroll, a["view_h"], a["row_h"], a["cols"], a["total"], margin_rows=margin_rows)

    def test_top(self):
        self.assertEqual(self.vr(0), (0, 16))  # строки 0..2 и один ряд запаса

    def test_scrolled(self):
        self.assertEqual(self.vr(280), (4, 24))  # строки 2..4, запас по ряду с обеих сторон

    def test_clamped_to_total(self):
        lo, hi = self.vr(100000)
        self.assertEqual(hi, 100)
        self.assertLessEqual(lo, 100)

    def test_no_margin(self):
        self.assertEqual(self.vr(0, margin_rows=0), (0, 12))

    def test_small_total(self):
        self.assertEqual(self.vr(0, total=5), (0, 5))

    def test_invalid_inputs(self):
        for kw in ({"total": 0}, {"cols": 0}, {"row_h": 0}, {"view_h": 0}):
            self.assertEqual(self.vr(0, **kw), (0, 0), kw)
        self.assertEqual(self.vr(-50), (0, 16))


class ParseLine(unittest.TestCase):
    def line(self, obj):
        return PREFIX + json.dumps(obj)

    def test_ready_off(self):
        self.assertEqual(gt.parse_line(self.line({"ready": True, "route": "dpi"})), {"kind": "ready", "route": "dpi"})
        self.assertEqual(gt.parse_line(self.line({"off": "route"})), {"kind": "off", "why": "route"})

    def test_result_ok(self):
        ev = gt.parse_line(self.line({"i": 3, "ok": True, "path": "C:\\t\\a.img", "bytes": 100}))
        self.assertEqual(ev, {"kind": "result", "i": 3, "ok": True, "path": "C:\\t\\a.img", "bytes": 100})

    def test_result_fail(self):
        self.assertEqual(gt.parse_line(self.line({"i": 3, "ok": False, "why": "size"})),
                         {"kind": "fail", "i": 3, "why": "size"})

    def test_crlf_and_spaces(self):
        self.assertEqual(gt.parse_line(self.line({"off": "route"}) + "\r\n")["kind"], "off")

    def test_garbage(self):
        for s in ("", "plain text", PREFIX, PREFIX + "{", PREFIX + "[]", PREFIX + "5", self.line({}), self.line({"i": "x", "ok": True}),
                  self.line({"i": 1, "ok": True}), self.line({"i": True, "ok": False, "why": "net"}),
                  self.line({"i": 1, "ok": True, "path": 5})):
            self.assertIsNone(gt.parse_line(s), s)


class CoverRect(unittest.TestCase):
    def test_same_aspect(self):
        self.assertEqual(gt.cover_rect(400, 300, 4, 3), (0, 0, 400, 300))

    def test_wide_image_cropped_sides(self):
        self.assertEqual(gt.cover_rect(800, 300, 4, 3), (200, 0, 400, 300))

    def test_tall_image_cropped_top_bottom(self):
        self.assertEqual(gt.cover_rect(300, 600, 4, 3), (0, 187, 300, 225))

    def test_always_inside_and_right_aspect(self):
        for iw, ih in ((1, 1), (3, 5), (1000, 10), (10, 1000), (321, 241)):
            x, y, w, h = gt.cover_rect(iw, ih, 4, 3)
            self.assertTrue(0 <= x and 0 <= y and x + w <= iw and y + h <= ih and w >= 1 and h >= 1, (iw, ih))
            self.assertLessEqual(abs(w * 3 - h * 4), 4, (iw, ih))

    def test_degenerate(self):
        self.assertEqual(gt.cover_rect(0, 10, 4, 3), (0, 0, 0, 0))
        self.assertEqual(gt.cover_rect(10, 10, 0, 3), (0, 0, 0, 0))


class DecodeSize(unittest.TestCase):
    def test_downscale_keeps_aspect(self):
        self.assertEqual(gt.decode_size(4000, 3000), (320, 240))
        self.assertEqual(gt.decode_size(200, 4000), (16, 320))

    def test_small_unchanged(self):
        self.assertEqual(gt.decode_size(200, 100), (200, 100))

    def test_pixel_limit(self):
        self.assertIsNone(gt.decode_size(8001, 5000))
        self.assertEqual(gt.decode_size(8000, 5000), (320, 200))  # ровно 40 Мпикс допустимо

    def test_degenerate(self):
        for wh in ((0, 10), (10, 0), (-1, 5)):
            self.assertIsNone(gt.decode_size(*wh))
        self.assertEqual(gt.decode_size(10000, 1), (320, 1))


class LruCache(unittest.TestCase):
    def test_eviction_order(self):
        c = gt.LruCache(2)
        c.put("a", 1); c.put("b", 2)
        self.assertEqual(c.get("a"), 1)  # a свежее b
        c.put("c", 3)
        self.assertIsNone(c.get("b"))
        self.assertEqual((c.get("a"), c.get("c")), (1, 3))
        self.assertEqual(len(c), 2)

    def test_overwrite_and_contains(self):
        c = gt.LruCache(2)
        c.put("a", 1); c.put("a", 5)
        self.assertEqual(len(c), 1)
        self.assertIn("a", c)
        self.assertNotIn("z", c)
        self.assertEqual(c.get("a"), 5)


class Enabled(unittest.TestCase):
    def test_flag(self):
        self.assertTrue(gt.enabled({}))
        self.assertTrue(gt.enabled({"thumbs": True}))
        self.assertFalse(gt.enabled({"thumbs": False}))
        self.assertTrue(gt.enabled(None))


# ---------- контроллер ----------

def urls(n, none_at=()):
    return [None if i in none_at else "https://h.example/t/%d.jpg" % i for i in range(n)]


class Ctl(unittest.TestCase):
    def make(self, n=30, cached=(), none_at=()):
        self.urls = urls(n, none_at)
        self.disk = set()
        self.ctl = gt.Controller(self.urls, GAL, os.path.join("cache", "thumbs"), exists=lambda p: p in self.disk)
        for i in cached:
            self.disk.add(self.ctl.cache_path(i))
        return self.ctl

    def ids(self, pairs):
        return [p[0] for p in pairs]

    def test_requests_whole_range_in_order(self):
        c = self.make()
        p = c.set_range(0, 8)
        self.assertEqual(self.ids(p.get), list(range(8)))
        self.assertEqual((p.load, p.drop), ([], []))
        self.assertEqual(p.get[3], (3, self.urls[3]))

    def test_disk_cache_loaded_not_requested(self):
        c = self.make(cached=(1, 2))
        p = c.set_range(0, 5)
        self.assertEqual(self.ids(p.load), [1, 2])
        self.assertEqual(p.load[0][1], c.cache_path(1))
        self.assertEqual(self.ids(p.get), [0, 3, 4])

    def test_same_range_twice_no_duplicates(self):
        c = self.make()
        c.set_range(0, 8)
        p = c.set_range(0, 8)
        self.assertEqual((p.load, p.get, p.drop), ([], [], []))

    def test_scroll_drops_out_of_range_and_requests_new(self):
        c = self.make()
        c.set_range(0, 8)
        p = c.set_range(4, 12)
        self.assertEqual(sorted(p.drop), [0, 1, 2, 3])
        self.assertEqual(self.ids(p.get), [8, 9, 10, 11])
        self.assertEqual(sorted(c.pending), list(range(4, 12)))

    def test_none_urls_skipped(self):
        c = self.make(none_at=(2, 3))
        self.assertEqual(self.ids(c.set_range(0, 6).get), [0, 1, 4, 5])

    def test_range_clamped_to_total(self):
        c = self.make(n=5)
        self.assertEqual(self.ids(c.set_range(0, 50).get), [0, 1, 2, 3, 4])

    def test_result_ok_then_decoded(self):
        c = self.make()
        c.set_range(0, 4)
        acts = c.on_event({"kind": "result", "i": 1, "ok": True, "path": "t\\1.img", "bytes": 9})
        self.assertEqual(acts, [("decode", 1, "t\\1.img")])
        self.assertNotIn(1, c.pending)
        c.decoded(1, True)
        self.assertIn(1, c.ready)
        p = c.set_range(0, 4)
        self.assertEqual(p.get, [])  # готовая плитка не запрашивается повторно

    def test_decode_failure_marks_failed(self):
        c = self.make()
        c.set_range(0, 4)
        c.on_event({"kind": "result", "i": 1, "ok": True, "path": "p", "bytes": 1})
        c.decoded(1, False)
        self.assertIn(1, c.failed)
        self.assertEqual(c.set_range(0, 4).get, [])

    def test_fail_event_marks_failed_no_retry(self):
        c = self.make()
        c.set_range(0, 4)
        self.assertEqual(c.on_event({"kind": "fail", "i": 2, "why": "type"}), [])
        self.assertIn(2, c.failed)
        self.assertNotIn(2, c.pending)
        self.assertEqual(c.set_range(0, 4).get, [])

    def test_late_result_discarded(self):
        c = self.make()
        c.set_range(0, 4)
        c.set_range(10, 14)  # 0..3 сняты
        self.assertEqual(c.on_event({"kind": "result", "i": 1, "ok": True, "path": "late.img", "bytes": 5}),
                         [("discard", "late.img")])
        self.assertEqual(c.on_event({"kind": "fail", "i": 1, "why": "net"}), [])
        self.assertNotIn(1, c.failed)

    def test_duplicate_result_discarded(self):
        c = self.make()
        c.set_range(0, 2)
        c.on_event({"kind": "result", "i": 1, "ok": True, "path": "a", "bytes": 1})
        self.assertEqual(c.on_event({"kind": "result", "i": 1, "ok": True, "path": "b", "bytes": 1}), [("discard", "b")])

    def test_out_of_range_index_ignored(self):
        c = self.make(n=3)
        self.assertEqual(c.on_event({"kind": "result", "i": 99, "ok": True, "path": "x", "bytes": 1}), [("discard", "x")])
        self.assertEqual(c.on_event({"kind": "fail", "i": -1, "why": "net"}), [])

    def test_bad_cache_file_falls_back_to_network(self):
        c = self.make(cached=(1,))
        p = c.set_range(0, 3)
        self.assertEqual(self.ids(p.load), [1])
        c.loaded(1, False)
        p = c.set_range(0, 3)
        self.assertEqual(self.ids(p.get), [1])
        self.assertEqual(p.load, [])

    def test_loaded_ok_is_ready(self):
        c = self.make(cached=(1,))
        c.set_range(0, 3)
        c.loaded(1, True)
        self.assertIn(1, c.ready)
        self.assertEqual(c.set_range(0, 3).load, [])

    def test_load_not_repeated_while_loading(self):
        c = self.make(cached=(1,))
        c.set_range(0, 3)
        self.assertEqual(c.set_range(0, 3).load, [])

    def test_off_event_switches_to_compact_and_stops_requests(self):
        c = self.make(cached=(1,))
        c.set_range(0, 4)
        self.assertEqual(c.on_event({"kind": "off", "why": "route"}), [("compact",)])
        self.assertTrue(c.off)
        self.assertEqual(c.pending, {})
        p = c.set_range(4, 8)
        self.assertEqual((p.get, p.drop), ([], []))

    def test_off_still_shows_cached(self):
        c = self.make(cached=(5,))
        c.on_event({"kind": "off", "why": "route"})
        self.assertEqual(self.ids(c.set_range(4, 8).load), [5])

    def test_pause_resume(self):
        c = self.make()
        c.set_range(0, 4)
        c.on_event({"kind": "fail", "i": 0, "why": "net"})
        c.pause()
        self.assertEqual(c.pending, {})
        p = c.set_range(0, 4)
        self.assertEqual((p.get, p.drop), ([], []))
        c.resume()
        p = c.set_range(0, 4)
        self.assertEqual(self.ids(p.get), [0, 1, 2, 3])  # ошибка не залипает после паузы

    def test_process_died_requests_again(self):
        c = self.make()
        c.set_range(0, 3)
        c.process_died()
        self.assertEqual(self.ids(c.set_range(0, 3).get), [0, 1, 2])

    def test_cache_path_depends_on_gallery(self):
        a = self.make()
        other = gt.Controller(self.urls, "https://gal.example/set/2", os.path.join("cache", "thumbs"))
        self.assertNotEqual(a.cache_path(0), other.cache_path(0))
        self.assertEqual(os.path.dirname(a.cache_path(0)), os.path.join("cache", "thumbs"))
        self.assertIsNone(self.make(none_at=(0,)).cache_path(0))

    def test_ready_in_memory_not_loaded_again(self):
        c = self.make(cached=(1,))
        c.set_range(0, 3)
        c.loaded(1, True)
        self.assertEqual(c.set_range(0, 3).load, [])


class Protocol(unittest.TestCase):
    """Строки контроллера понимает служба ядра (routedl_thumbs.ThumbService)."""

    def test_request_lines_shape(self):
        p = gt.Plan(load=[], get=[(1, "http://h/a"), (2, "http://h/b")], drop=[7])
        lines = gt.request_lines(p)
        self.assertEqual([json.loads(l) for l in lines],
                         [{"get": [{"i": 1, "url": "http://h/a"}, {"i": 2, "url": "http://h/b"}]}, {"drop": [7]}])
        self.assertTrue(all("\n" not in l for l in lines))
        self.assertEqual(gt.request_lines(gt.Plan([], [], [])), [])
        self.assertEqual(len(gt.request_lines(gt.Plan([], [], [3]))), 1)

    def test_drives_real_service(self):
        calls, out = [], []
        svc = th.ThumbService(lambda u, cancel: (calls.append(u), {"ok": True, "path": "p:" + u, "bytes": 1})[1], out.append)
        try:
            c = gt.Controller(urls(5), GAL, "c", exists=lambda p: False)
            for line in gt.request_lines(c.set_range(0, 3)):
                svc.handle(line)
            self.assertTrue(svc.wait_idle())
            self.assertEqual(sorted(o["i"] for o in out), [0, 1, 2])
            ev = gt.parse_line(th.format_line(out[0]))  # ответ ядра разбирается окном
            self.assertEqual(ev["kind"], "result")
            self.assertEqual(c.on_event(ev)[0][0], "decode")
        finally:
            svc.close()


if __name__ == "__main__":
    unittest.main()
