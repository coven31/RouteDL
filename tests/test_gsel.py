"""R3a: модель выбора файлов галереи (чистая логика, без Qt). Красные до появления routedl_gsel.py."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_gsel as g

SIG = "c:0123456789ab"


def info(n=5, **kw):
    d = {"tool": "gallery", "count": n, "entries": n, "granularity": "file", "select": "child-range",
         "truncated": False, "items": [f"img_{k}.jpg" for k in range(1, n + 1)], "sig": SIG}
    d.update(kw)
    return d


class Basics(unittest.TestCase):
    def test_initial_all_selected(self):
        m = g.GallerySel.from_info(info())
        self.assertTrue(m.selectable)
        self.assertEqual((m.total, m.n_selected), (5, 5))
        self.assertEqual(m.counter_text(), "Выбрано 5 из 5")

    def test_toggle(self):
        m = g.GallerySel.from_info(info())
        m.toggle(1)
        self.assertEqual((m.n_selected, m.is_selected(1), m.is_selected(0)), (4, False, True))
        m.toggle(1)
        self.assertEqual(m.n_selected, 5)

    def test_toggle_out_of_range_ignored(self):
        m = g.GallerySel.from_info(info())
        for i in (-1, 5, 99):
            m.toggle(i)
        self.assertEqual(m.n_selected, 5)

    def test_clear_and_select_all(self):
        m = g.GallerySel.from_info(info())
        m.clear()
        self.assertEqual((m.n_selected, m.counter_text()), (0, "Выбрано 0 из 5"))
        m.select_all()
        self.assertEqual(m.n_selected, 5)

    def test_selected_indices_sorted(self):
        m = g.GallerySel.from_info(info())
        m.clear()
        for i in (3, 0, 2):
            m.toggle(i)
        self.assertEqual(m.selected(), [0, 2, 3])


class Button(unittest.TestCase):
    def test_text_plural(self):
        m = g.GallerySel.from_info(info(25))
        cases = {1: "Скачать 1 файл", 2: "Скачать 2 файла", 4: "Скачать 4 файла", 5: "Скачать 5 файлов",
                 11: "Скачать 11 файлов", 12: "Скачать 12 файлов", 21: "Скачать 21 файл", 22: "Скачать 22 файла"}
        for n, text in cases.items():
            m.clear()
            for i in range(n):
                m.toggle(i)
            self.assertEqual(m.button_text(), text, n)
            self.assertTrue(m.button_enabled())

    def test_zero_disabled_with_reason(self):
        m = g.GallerySel.from_info(info())
        m.clear()
        self.assertFalse(m.button_enabled())
        self.assertEqual(m.button_text(), "Скачать")
        self.assertEqual(m.hint(), "Выберите хотя бы один файл")

    def test_hint_empty_when_selected(self):
        self.assertEqual(g.GallerySel.from_info(info()).hint(), "")


class CliArgs(unittest.TestCase):
    def test_subset(self):
        m = g.GallerySel.from_info(info(10))
        m.clear()
        for i in (0, 1, 2, 4, 8, 9):
            m.toggle(i)
        self.assertEqual(m.cli_args(), ["--select", "1-3,5,9-10", "--expect-sig", SIG])

    def test_all_selected_still_protected(self):
        m = g.GallerySel.from_info(info(5))
        self.assertEqual(m.cli_args(), ["--select", "1-5", "--expect-sig", SIG])

    def test_zero_selected_raises(self):
        m = g.GallerySel.from_info(info())
        m.clear()
        with self.assertRaises(ValueError):
            m.cli_args()

    def test_args_pass_core_validation(self):
        import routedl_sel as sel
        m = g.GallerySel.from_info(info(30))
        m.clear()
        for i in (0, 5, 6, 29):
            m.toggle(i)
        self.assertTrue(sel.valid_select(m.cli_args()[1]))


class AllMode(unittest.TestCase):
    def test_truncated(self):
        d = {"tool": "gallery", "count": 1500, "entries": 1500, "granularity": "all", "select": "range", "truncated": True}
        m = g.GallerySel.from_info(d)
        self.assertFalse(m.selectable)
        self.assertEqual(m.cli_args(), [])
        self.assertTrue(m.button_enabled())
        self.assertEqual(m.button_text(), "Скачать 1500 файлов")
        self.assertEqual(m.hint(), "Индивидуальный выбор недоступен из-за ограничения списка: загрузка охватит всю галерею")
        self.assertEqual(m.counter_text(), "Вся галерея: 1500 файлов")

    def test_not_truncated_but_all(self):
        d = {"tool": "gallery", "count": 7, "entries": 3, "granularity": "all", "select": "child-range", "truncated": False}
        m = g.GallerySel.from_info(d)
        self.assertFalse(m.selectable)
        self.assertEqual(m.hint(), "Выбор отдельных файлов для этой галереи недоступен: загрузка охватит всю галерею")

    def test_unknown_count(self):
        d = {"tool": "gallery", "count": None, "entries": 0, "granularity": "all", "select": "range", "truncated": False}
        m = g.GallerySel.from_info(d)
        self.assertEqual((m.button_text(), m.counter_text()), ("Скачать", "Вся галерея"))

    def test_file_mode_without_sig_is_all(self):
        d = info()
        del d["sig"]
        self.assertFalse(g.GallerySel.from_info(d).selectable)

    def test_bad_sig_is_all(self):
        self.assertFalse(g.GallerySel.from_info(info(sig="zzz")).selectable)

    def test_items_len_mismatch_is_all(self):
        self.assertFalse(g.GallerySel.from_info(info(items=["a.jpg"])).selectable)

    def test_toggle_noop_in_all_mode(self):
        m = g.GallerySel.from_info(info(granularity="all"))
        m.toggle(0)
        m.clear()
        self.assertTrue(m.button_enabled())


class Stale(unittest.TestCase):
    def test_not_gallery_rejected(self):
        with self.assertRaises(ValueError):
            g.GallerySel.from_info({"tool": "yt"})


class Protocol(unittest.TestCase):
    def test_progress(self):
        self.assertEqual(g.parse_progress('[RouteDL-PROGRESS] {"done": 12, "of": 50}'), (12, 50))
        self.assertEqual(g.parse_progress('[RouteDL-PROGRESS] {"done": 3, "of": null}'), (3, None))

    def test_progress_bad(self):
        for s in ("", "x", "[RouteDL-PROGRESS] ", "[RouteDL-PROGRESS] {bad", '[RouteDL-PROGRESS] {"done": "a"}',
                  '[RouteDL-PROGRESS] {"done": -1, "of": 5}', '[RouteDL-PROGRESS] [1,2]'):
            self.assertIsNone(g.parse_progress(s), s)

    def test_progress_text(self):
        self.assertEqual(g.progress_text(12, 50), "Получено сведений о файлах: 12 из 50")
        self.assertEqual(g.progress_text(3, None), "Получено сведений о файлах: 3")
        self.assertEqual(g.progress_pct(12, 50), 24)
        self.assertIsNone(g.progress_pct(3, None))
        self.assertEqual(g.progress_pct(60, 50), 100)

    def test_result(self):
        r = g.parse_result('[RouteDL-RESULT] {"selected": 3, "saved": 2, "failed": 1}')
        self.assertEqual((r["selected"], r["saved"], r["failed"]), (3, 2, 1))
        for s in ("", "[RouteDL-RESULT] ", "[RouteDL-RESULT] {bad", "[RouteDL-RESULT] [1]", "x"):
            self.assertIsNone(g.parse_result(s), s)

    def test_result_text_full(self):
        self.assertEqual(g.result_text({"selected": 3, "saved": 3}), "Сохранено 3 из 3")

    def test_result_text_partial(self):
        r = {"selected": 10, "saved": 6, "skipped_existing": 2, "skipped_collision": 1, "failed": 1, "unconfirmed": 0}
        self.assertEqual(g.result_text(r), "Сохранено 6 из 10; уже были: 2; совпали имена: 1; не удалось: 1")

    def test_result_text_unconfirmed(self):
        self.assertEqual(g.result_text({"selected": 4, "saved": 3, "unconfirmed": 1}),
                         "Сохранено 3 из 4; не подтверждено: 1")

    def test_result_text_no_selected(self):
        self.assertEqual(g.result_text({"saved": 5}), "Сохранено 5")


if __name__ == "__main__":
    unittest.main()
