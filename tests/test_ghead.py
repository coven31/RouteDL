"""C1: шапка окна (routedl_ghead): модель маршрута без Qt и HeaderBar (offscreen).

Модель: строки лога ядра -> состояние бейджа и подробности popover. Протокол ядра не меняется."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import routedl_ghead as gh  # noqa: E402
import routedl_i18n as i18n  # noqa: E402

try:
    from PySide6.QtWidgets import QApplication
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

KINDS = ("idle", "checking", "direct", "dpi", "nodes", "error", "cancel")


class Metrics(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(gh.START_SIZE, (1000, 720))
        self.assertEqual((gh.BTN, gh.LOGO, gh.FIELD_H), (34, 28, 42))


class RouteModel(unittest.TestCase):
    def test_default_and_start(self):
        r = gh.RouteInfo()
        self.assertEqual((r.kind, r.reason, r.strategy), ("idle", "", ""))
        r.reason, r.strategy = "x", "y"
        r.start()
        self.assertEqual((r.kind, r.reason, r.strategy), ("checking", "", ""))

    def test_route_lines(self):
        cases = {
            "[RouteDL +1с] маршрут: напрямую": "direct",
            "[RouteDL +1с] маршрут: локальный DPI-обход (ByeDPI)": "dpi",
            "[RouteDL +2с] маршрут: через узлы": "nodes",
        }
        for line, kind in cases.items():
            r = gh.RouteInfo()
            self.assertTrue(r.feed(line), line)
            self.assertEqual(r.kind, kind, line)

    def test_reasons(self):
        cases = {
            "[RouteDL +1с] хост imx.to недоступен напрямую":
                "Прямое соединение не прошло проверку: недоступен хост imx.to",
            "[RouteDL +1с] напрямую: нет соединения с сайтом": "Сайт не открылся напрямую",
            "[RouteDL +3с] ни одна стратегия не сработала": "Ни одна стратегия обхода не открыла сайт",
        }
        for line, reason in cases.items():
            r = gh.RouteInfo()
            self.assertTrue(r.feed(line), line)
            self.assertEqual(r.reason, reason, line)
            self.assertEqual(r.kind, "idle", line)  # причина сама вид бейджа не меняет

    def test_all_routes_failed(self):
        r = gh.RouteInfo()
        self.assertTrue(r.feed("[RouteDL +9с] сайт не открывается ни одним из маршрутов"))
        self.assertEqual(r.kind, "error")
        self.assertEqual(r.reason, "Сайт не открывается ни одним из маршрутов")

    def test_strategy(self):
        r = gh.RouteInfo()
        self.assertTrue(r.feed("[RouteDL +2с] стратегия: --split 2 (подошло 3 из 5)"))
        self.assertEqual(r.strategy, "--split 2")
        r = gh.RouteInfo()
        self.assertTrue(r.feed("[RouteDL +1с] стратегия из кэша: --disorder 1"))
        self.assertEqual(r.strategy, "--disorder 1")
        r = gh.RouteInfo()
        self.assertFalse(r.feed("[RouteDL +1с] стратегия из кэша не открывает: x.com"))
        self.assertEqual(r.strategy, "")

    def test_reason_survives_route_change(self):
        r = gh.RouteInfo()
        r.start()
        r.feed("[RouteDL +1с] хост imx.to недоступен напрямую")
        r.feed("[RouteDL +1с] маршрут: локальный DPI-обход (ByeDPI)")
        self.assertEqual(r.kind, "dpi")
        self.assertIn("imx.to", r.reason)

    def test_unrelated_lines(self):
        r = gh.RouteInfo()
        for line in ("", "[download]  5.0% of 10MiB", "[RouteDL +1с] движок: gallery (yt-dlp знает: False, gallery-dl знает: True)",
                     "[RouteDL +1с] маршрут: что-то новое"):
            self.assertFalse(r.feed(line), line)
        self.assertEqual((r.kind, r.reason, r.strategy), ("idle", "", ""))

    def test_feed_reports_change_only(self):
        r = gh.RouteInfo()
        self.assertTrue(r.feed("[RouteDL +1с] маршрут: напрямую"))
        self.assertFalse(r.feed("[RouteDL +2с] маршрут: напрямую"))

    def test_cancel(self):
        r = gh.RouteInfo()
        r.feed("[RouteDL +1с] маршрут: напрямую")
        r.cancel()
        self.assertEqual(r.kind, "cancel")


class Labels(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("ru")

    def test_badge_table(self):
        want = {"idle": "маршрут не выбран", "checking": "подбор маршрута", "direct": "Напрямую",
                "dpi": "Обход DPI", "nodes": "Резервные узлы", "error": "Ошибка подключения", "cancel": "отменено"}
        for k in KINDS:
            text, color = gh.badge_of(k)
            self.assertEqual(text, want[k], k)
            self.assertRegex(color, r"^#[0-9A-Fa-f]{6}$", k)
        self.assertEqual(len({gh.badge_of(k)[1] for k in ("direct", "dpi", "nodes", "error")}), 4)

    def test_titles(self):
        want = {"idle": "Маршрут не выбран", "checking": "Проверяется", "direct": "Прямое соединение",
                "dpi": "Локальный обход", "nodes": "Резервные узлы", "error": "Не удалось подключиться",
                "cancel": "Отменено"}
        for k in KINDS:
            self.assertEqual(gh.title_of(k), want[k], k)

    def test_unknown_kind_is_idle(self):
        self.assertEqual(gh.badge_of("zzz"), gh.badge_of("idle"))
        self.assertEqual(gh.title_of(None), gh.title_of("idle"))

    def test_details(self):
        r = gh.RouteInfo()
        self.assertEqual(gh.details_of(r), [("route", "Маршрут не выбран")])
        r.feed("[RouteDL +1с] хост imx.to недоступен напрямую")
        r.feed("[RouteDL +1с] маршрут: локальный DPI-обход (ByeDPI)")
        r.feed("[RouteDL +2с] стратегия: --split 2 (подошло 3 из 5)")
        d = gh.details_of(r)
        self.assertEqual([k for k, _ in d], ["route", "reason", "strategy"])
        self.assertEqual(d[0][1], "Локальный обход")
        self.assertEqual(d[2][1], "--split 2")

    def test_every_shown_text_is_translated(self):
        i18n.set_lang("en")
        for k in KINDS:
            for text in (gh.badge_of(k)[0], gh.title_of(k)):
                self.assertNotEqual(i18n.tr(text), text, text)
        for reason in ("Прямое соединение не прошло проверку: недоступен хост imx.to", "Сайт не открылся напрямую",
                       "Ни одна стратегия обхода не открыла сайт", "Сайт не открывается ни одним из маршрутов"):
            self.assertNotEqual(i18n.tr(reason), reason, reason)


@unittest.skipUnless(HAVE_QT, "нет PySide6")
class Bar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        i18n.set_lang("ru")

    def make(self):
        bar = gh.HeaderBar()
        bar.resize(900, 60)
        bar.show()
        self.app.processEvents()
        self.addCleanup(bar.close)
        return bar

    def test_buttons_are_equal_squares(self):
        bar = self.make()
        for b in (bar.theme_btn, bar.lang_btn):
            self.assertEqual((b.width(), b.height()), (gh.BTN, gh.BTN))
        self.assertEqual(bar.theme_btn.text(), "")  # тема только иконкой
        self.assertEqual((bar.logo.width(), bar.logo.height()), (gh.LOGO, gh.LOGO))

    def test_theme_icon_follows_theme(self):
        bar = self.make()
        bar.set_theme(True)
        dark = bar.theme_btn.icon().pixmap(24, 24).toImage()
        tip_dark = bar.theme_btn.toolTip()
        bar.set_theme(False)
        light = bar.theme_btn.icon().pixmap(24, 24).toImage()
        self.assertFalse(dark.isNull())
        self.assertNotEqual(dark, light)
        self.assertTrue(tip_dark)
        self.assertNotEqual(tip_dark, bar.theme_btn.toolTip())

    def test_lang_button_shows_target_language(self):
        bar = self.make()
        i18n.set_lang("ru")
        bar.retranslate()
        self.assertEqual(bar.lang_btn.text(), "EN")
        i18n.set_lang("en")
        bar.retranslate()
        self.assertEqual(bar.lang_btn.text(), "RU")
        self.assertTrue(bar.lang_btn.toolTip())

    def test_signals(self):
        bar = self.make()
        seen = []
        bar.theme_clicked.connect(lambda: seen.append("t"))
        bar.lang_clicked.connect(lambda: seen.append("l"))
        bar.theme_btn.click()
        bar.lang_btn.click()
        self.assertEqual(seen, ["t", "l"])

    def test_badge_follows_route(self):
        bar = self.make()
        self.assertEqual(bar.badge.text().strip(), "маршрут не выбран")
        r = gh.RouteInfo()
        r.feed("[RouteDL +1с] маршрут: напрямую")
        bar.set_route(r)
        self.assertEqual(bar.badge.text().strip(), "Напрямую")
        self.assertIn(gh.badge_of("direct")[1].lower(), bar.badge.styleSheet().lower())
        i18n.set_lang("en")
        bar.retranslate()
        self.assertEqual(bar.badge.text().strip(), "Direct")

    def test_popover_on_click(self):
        bar = self.make()
        r = gh.RouteInfo()
        r.feed("[RouteDL +1с] хост imx.to недоступен напрямую")
        r.feed("[RouteDL +1с] маршрут: локальный DPI-обход (ByeDPI)")
        r.feed("[RouteDL +2с] стратегия: --split 2 (подошло 3 из 5)")
        bar.set_route(r)
        self.assertFalse(bar.popover.isVisible())
        bar.badge.click()
        self.assertTrue(bar.popover.isVisible())
        text = bar.popover.text()
        for part in ("Локальный обход", "imx.to", "--split 2"):
            self.assertIn(part, text)
        bar.popover.hide()
        self.assertFalse(bar.popover.isVisible())

    def test_popover_idle_is_explained(self):
        bar = self.make()
        bar.badge.click()
        self.assertTrue(bar.popover.isVisible())
        self.assertIn("Маршрут не выбран", bar.popover.text())

    def test_popover_refreshes_with_route(self):
        bar = self.make()
        r = gh.RouteInfo()
        bar.set_route(r)
        bar.badge.click()
        r.feed("[RouteDL +1с] маршрут: через узлы")
        bar.set_route(r)
        self.assertIn("Резервные узлы", bar.popover.text())


if __name__ == "__main__":
    unittest.main()
