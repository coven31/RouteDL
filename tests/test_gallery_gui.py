"""R3a: карточка выбора файлов галереи в окне (Qt offscreen). Сеть и процессы не запускаются."""
import json
import os
import re
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

import routedl_gui as gui
import routedl_i18n as i18n
from gui_profile import isolate

APP = QApplication.instance() or QApplication([])
URL = "https://example.com/gallery/1"
SIG = "c:0123456789ab"
CYR = re.compile("[А-Яа-яЁё]")


def info(n=5, **kw):
    d = {"tool": "gallery", "count": n, "entries": n, "granularity": "file", "select": "child-range",
         "truncated": False, "items": [f"img_{k}.jpg" for k in range(1, n + 1)], "sig": SIG}
    d.update(kw)
    return d


ALL = {"tool": "gallery", "count": 1500, "entries": 1500, "granularity": "all", "select": "range", "truncated": True}


class GalleryWindow(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        isolate(self)
        self.w = gui.Window()
        self.w.jobs = []

    def tearDown(self):
        self.w.info_timer.stop()
        self.w.deleteLater()
        i18n.set_lang("ru")

    def load(self, d, url=URL):
        w = self.w
        w.url.setText(url)
        w.info_for = w.info_url = url
        w.apply_info(d)

    # ---- карточка ----
    def test_card_hidden_by_default(self):
        self.assertTrue(self.w.gal_card.isHidden())

    def test_card_filled(self):
        self.load(info(5))
        w = self.w
        self.assertFalse(w.gal_card.isHidden())
        self.assertEqual(w.gal_list.count(), 5)
        self.assertEqual(w.gal_count.text(), "Выбрано 5 из 5")
        self.assertEqual(w.go.text(), "Скачать 5 файлов")
        self.assertTrue(w.go.isEnabled())
        self.assertTrue(all(w.gal_list.item(i).checkState() == gui.Qt.CheckState.Checked for i in range(5)))
        self.assertTrue(w.gal_hint.isHidden())

    def test_name_collisions_are_visible_before_download(self):
        self.load(info(warnings=["names_collide:2", "unknown"]))
        w = self.w
        self.assertFalse(w.gal_warning.isHidden())
        self.assertIn("пропущенных файлов: 2", w.gal_warning.text())
        self.assertTrue(w.go.isEnabled())
        w.gal_select_none()
        self.assertEqual(w.gal_hint.text(), "Выберите хотя бы один файл")
        i18n.set_lang("en")
        w.retranslate()
        self.assertIn("may be skipped: 2", w.gal_warning.text())
        self.load(info(warnings=[None, "names_collide:0", "names_collide:???"]), URL + "2")
        self.assertTrue(w.gal_warning.isHidden())

    def test_click_toggles(self):
        self.load(info(5))
        w = self.w
        w.on_gal_click(w.gal_list.item(1))
        self.assertEqual(w.gal_count.text(), "Выбрано 4 из 5")
        self.assertEqual(w.go.text(), "Скачать 4 файла")
        self.assertEqual(w.gal_list.item(1).checkState(), gui.Qt.CheckState.Unchecked)
        w.on_gal_click(w.gal_list.item(1))
        self.assertEqual(w.gal_list.item(1).checkState(), gui.Qt.CheckState.Checked)

    def test_clear_disables_and_explains(self):
        self.load(info(5))
        w = self.w
        w.gal_select_none()
        self.assertEqual(w.gal_count.text(), "Выбрано 0 из 5")
        self.assertFalse(w.go.isEnabled())
        self.assertFalse(w.gal_hint.isHidden())
        self.assertEqual(w.gal_hint.text(), "Выберите хотя бы один файл")
        w.gal_select_all()
        self.assertTrue(w.go.isEnabled())
        self.assertEqual(w.go.text(), "Скачать 5 файлов")

    def test_excluded_tile_is_dimmed(self):
        self.load(info(3))
        w = self.w
        w.on_gal_click(w.gal_list.item(0))
        a, b = w.gal_list.item(0), w.gal_list.item(1)
        self.assertNotEqual(a.foreground().color().rgba(), b.foreground().color().rgba())
        self.assertFalse(a.font().strikeOut())  # решение владельца: без зачёркивания

    def test_all_mode(self):
        self.load(ALL)
        w = self.w
        self.assertFalse(w.gal_card.isHidden())
        self.assertTrue(w.gal_list.isHidden())
        self.assertTrue(w.gal_all.isHidden() and w.gal_none.isHidden())
        self.assertEqual(w.gal_count.text(), "Вся галерея: 1500 файлов")
        self.assertEqual(w.go.text(), "Скачать 1500 файлов")
        self.assertTrue(w.go.isEnabled())
        self.assertIn("ограничения списка", w.gal_hint.text())

    def test_card_hidden_for_video(self):
        self.load(info(3))
        self.w.url.setText("https://example.com/other")
        self.assertTrue(self.w.gal_card.isHidden())  # ссылка изменилась: сведения устарели

    def test_reset_info_clears(self):
        self.load(info(3))
        self.w.reset_info()
        self.assertIsNone(self.w.gsel)
        self.assertEqual(self.w.gal_list.count(), 0)
        self.assertTrue(self.w.gal_card.isHidden())

    def test_window_resizable(self):
        self.assertEqual(self.w.gal_list.maximumHeight(), 16777215)
        self.assertEqual(self.w.maximumWidth(), 16777215)

    # ---- задание ----
    def test_job_has_select_and_sig(self):
        self.load(info(5))
        w = self.w
        w.on_gal_click(w.gal_list.item(1))
        job = w.build_job()
        self.assertEqual(job["args"][-4:], ["--select", "1,3-5", "--expect-sig", SIG])
        self.assertEqual(job["total"], 4)
        self.assertTrue(job["title"].startswith("Галерея (4 файла): "))

    def test_job_all_selected_still_has_sig(self):
        self.load(info(5))
        job = self.w.build_job()
        self.assertEqual(job["args"][-4:], ["--select", "1-5", "--expect-sig", SIG])

    def test_job_zero_refused(self):
        self.load(info(5))
        self.w.gal_select_none()
        self.assertIsNone(self.w.build_job())

    def test_job_all_mode_has_no_select(self):
        self.load(ALL)
        job = self.w.build_job()
        self.assertNotIn("--select", job["args"])
        self.assertNotIn("--expect-sig", job["args"])
        self.assertEqual(job["total"], 1500)

    def test_queue_keeps_selection(self):
        self.load(info(5))
        w = self.w
        w.on_gal_click(w.gal_list.item(0))
        job = w.build_job()
        w.jobs.append(job)
        w.save_queue()
        with open(gui.QUEUE, encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved[0]["args"][-4:], ["--select", "2-5", "--expect-sig", SIG])

    # ---- протокол ----
    def test_list_progress_not_in_log(self):
        self.load(info(3))
        self.w.url.setText(URL + "2")
        self.w.handle_line("info", '[RouteDL-PROGRESS] {"done": 12, "of": 50}')
        self.assertEqual(self.w.title_lbl.text(), "Получено сведений о файлах: 12 из 50")
        self.assertEqual(self.w.bar.value(), 24)
        self.assertEqual(self.w.log.toPlainText(), "")

    def test_progress_unknown_total_is_busy_bar(self):
        self.w.handle_line("info", '[RouteDL-PROGRESS] {"done": 3, "of": null}')
        self.assertEqual(self.w.title_lbl.text(), "Получено сведений о файлах: 3")
        self.assertEqual((self.w.bar.minimum(), self.w.bar.maximum()), (0, 0))

    def test_progress_does_not_touch_running_download_bar(self):
        w = self.w
        w.dl = object()
        w.bar.setRange(0, 10)
        w.bar.setValue(7)
        w.handle_line("info", '[RouteDL-PROGRESS] {"done": 12, "of": 50}')
        self.assertEqual((w.bar.maximum(), w.bar.value()), (10, 7))

    def test_result_captured(self):
        w = self.w
        w.run = {"gallery": True, "total": 3, "done": 0, "item": None, "pct": None}
        w.handle_line("dl", '[RouteDL-RESULT] {"selected": 3, "saved": 2, "failed": 1}')
        self.assertEqual(w.run["result"]["saved"], 2)

    # ---- завершение ----
    def finish(self, code, result=None):
        w = self.w
        w.dl = object()
        w.cur = {"state": "run", "title": "t", "url": URL, "args": ["-u", "x", URL], "gallery": True, "total": 3, "sub": "gallery"}
        w.jobs = [w.cur]
        w.lines = []
        w.cancelled = False
        w.run = {"gallery": True, "total": 3, "done": 2, "item": None, "pct": None}
        if result:
            w.run["result"] = result
        w.on_finished(w.dl, code)

    def test_code6_after(self):
        self.finish(6, {"selected": 3, "saved": 2, "failed": 1})
        w = self.w
        self.assertIn("Галерея изменилась во время загрузки: проверьте файлы", w.status.text())
        self.assertIn("Сохранено 2 из 3", w.status.text())
        self.assertEqual(w.info_url, "")  # сведения запрашиваются заново
        self.assertEqual(w.jobs[0]["state"], "fail")

    def test_code6_before(self):
        self.finish(6)
        self.assertEqual(self.w.status.text(), "Галерея изменилась: обновите сведения и повторите")
        self.assertNotIn("Ошибка (код", self.w.status.text())

    def test_code0_with_result(self):
        self.finish(0, {"selected": 3, "saved": 3})
        self.assertEqual(self.w.status.text(), "Готово: файлы в папке загрузок. Сохранено 3 из 3")

    def test_code0_without_result_unchanged(self):
        self.finish(0)
        self.assertEqual(self.w.status.text(), "Готово: файлы в папке загрузок")

    def test_partial_download_shows_counts_in_both_languages(self):
        self.finish(7, {"selected": 3, "saved": 1, "skipped_existing": 1, "failed": 1})
        w = self.w
        self.assertIn("Сохранено 1 из 3; уже были: 1; не удалось: 1", w.status.text())
        self.assertEqual(w.jobs[0]["state"], "fail")
        i18n.set_lang("en")
        w.retranslate()
        self.assertIn("Saved 1 of 3; already present: 1; failed: 1", w.status.text())
        self.assertFalse(CYR.search(w.status.text()))

    def test_english(self):
        i18n.set_lang("en")
        w = self.w
        w.retranslate()
        self.load(info(5))
        w.on_gal_click(w.gal_list.item(0))
        for s in (w.gal_count.text(), w.go.text(), w.gal_all.text(), w.gal_none.text()):
            self.assertFalse(CYR.search(s), s)
        w.gal_select_none()
        self.assertFalse(CYR.search(w.gal_hint.text()), w.gal_hint.text())
        self.load(ALL, URL + "x")
        for s in (w.gal_count.text(), w.go.text(), w.gal_hint.text()):
            self.assertFalse(CYR.search(s), s)
        self.finish(6, {"selected": 3, "saved": 2, "failed": 1})
        self.assertFalse(CYR.search(w.status.text()), w.status.text())


if __name__ == "__main__":
    unittest.main()
