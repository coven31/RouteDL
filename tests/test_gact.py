"""C2: чистая логика области активности и шапки галереи (routedl_gact, без Qt) и причина отказа по IP в маршруте."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import routedl_gact as ga  # noqa: E402
import routedl_groute as gr  # noqa: E402
import routedl_i18n as i18n  # noqa: E402

CYR = re.compile("[А-Яа-яЁё]")


class QueueSize(unittest.TestCase):
    def test_rows(self):
        self.assertEqual([ga.queue_rows(n) for n in (0, 1, 2, 3, 4, 10, 500)], [0, 1, 2, 3, 3, 3, 3])

    def test_rows_garbage(self):
        for bad in (-1, None, "x", 2.5, True, [], -100):
            self.assertEqual(ga.queue_rows(bad), 0, repr(bad))

    def test_height(self):
        self.assertEqual(ga.queue_height(0, 24, 14), 0)
        self.assertEqual(ga.queue_height(1, 24, 14), 38)
        self.assertEqual(ga.queue_height(2, 24, 14), 62)
        self.assertEqual(ga.queue_height(3, 24, 14), 86)
        self.assertEqual(ga.queue_height(9, 24, 14), 86)  # дальше внутренняя прокрутка, высота не растёт

    def test_height_is_monotonic(self):
        hs = [ga.queue_height(n, 22, 12) for n in range(0, 8)]
        self.assertEqual(hs, sorted(hs))


class ActivityState(unittest.TestCase):
    def test_idle_takes_no_space(self):
        self.assertEqual(ga.activity_state(0, False, True), {"queue": False, "strip": False, "visible": False})

    def test_queue_only(self):
        self.assertEqual(ga.activity_state(1, False, True), {"queue": True, "strip": False, "visible": True})

    def test_download_shows_strip(self):
        self.assertEqual(ga.activity_state(0, True, True), {"queue": False, "strip": True, "visible": True})

    def test_message_shows_strip(self):
        self.assertEqual(ga.activity_state(0, False, False), {"queue": False, "strip": True, "visible": True})

    def test_everything(self):
        self.assertEqual(ga.activity_state(3, True, False), {"queue": True, "strip": True, "visible": True})

    def test_garbage_jobs(self):
        for bad in (None, -2, "x"):
            self.assertFalse(ga.activity_state(bad, False, True)["visible"], repr(bad))


class Stretch(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(ga.stretch_plan(False, False), (0, 0, 1))
        self.assertEqual(ga.stretch_plan(False, True), (0, 1, 0))
        self.assertEqual(ga.stretch_plan(True, False), (1, 0, 0))  # растяжка не отнимает высоту у галереи
        self.assertEqual(ga.stretch_plan(True, True), (3, 1, 0))


class GalleryTitle(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("ru")

    def test_plural(self):
        want = {1: "файл", 2: "файла", 4: "файла", 5: "файлов", 11: "файлов", 12: "файлов", 14: "файлов",
                21: "файл", 22: "файла", 25: "файлов", 101: "файл", 111: "файлов", 219: "файлов"}
        for n, word in want.items():
            self.assertEqual(ga.gallery_title(n), "Галерея изображений · %d %s" % (n, word), n)

    def test_unknown_count(self):
        for bad in (0, None, -3, "x", True):
            self.assertEqual(ga.gallery_title(bad), "Галерея изображений (число файлов узнать не удалось)", repr(bad))

    def test_english(self):
        i18n.set_lang("en")
        self.assertEqual(i18n.tr(ga.gallery_title(1)), "Image gallery · 1 file")
        for n in (2, 5, 21, 219):
            out = i18n.tr(ga.gallery_title(n))
            self.assertEqual(out, "Image gallery · %d files" % n)
            self.assertFalse(CYR.search(out))


class RouteReason(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("ru")

    def test_ip_or_country_refusal_is_a_reason(self):
        for line in ("[RouteDL +2с] сайт отказал по IP или стране, пробую узлы",
                     "[RouteDL +2с] сайт отказал по IP или стране; резервные узлы выключены (включаются флагом --nodes)"):
            r = gr.RouteInfo()
            r.start()
            self.assertTrue(r.feed(line), line)
            self.assertEqual(r.reason, "Сайт отказал по IP или стране", line)
            self.assertEqual(r.kind, "checking", line)

    def test_reason_is_translated(self):
        i18n.set_lang("en")
        out = i18n.tr("Сайт отказал по IP или стране")
        self.assertNotEqual(out, "Сайт отказал по IP или стране")
        self.assertFalse(CYR.search(out))

    def test_earlier_reason_is_kept_by_later_line(self):
        r = gr.RouteInfo()
        r.feed("[RouteDL +1с] хост imx.to недоступен напрямую")
        r.feed("[RouteDL +2с] сайт отказал по IP или стране, пробую узлы")
        self.assertEqual(r.reason, "Сайт отказал по IP или стране")  # последняя причина важнее


if __name__ == "__main__":
    unittest.main()
