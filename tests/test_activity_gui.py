"""C2: область активности, единая карточка галереи и распределение высоты в окне (Qt offscreen).
Сеть и процессы не запускаются. Видимость проверяется через isHidden(): окно не показывается."""
import os
import re
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_fd, QPATH = tempfile.mkstemp(suffix=".json")
os.close(_fd)
os.remove(QPATH)
os.environ["ROUTEDL_QUEUE"] = QPATH
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

import routedl_gact as ga
import routedl_gui as gui
import routedl_i18n as i18n

APP = QApplication.instance() or QApplication([])
URL = "https://example.com/gallery/1"
SIG = "c:0123456789ab"
CYR = re.compile("[А-Яа-яЁё]")
IDLE = "Готов к работе"


def info(n=5, **kw):
    d = {"tool": "gallery", "count": n, "entries": n, "granularity": "file", "select": "child-range",
         "truncated": False, "items": [f"img_{k}.jpg" for k in range(1, n + 1)], "sig": SIG}
    d.update(kw)
    return d


ALL = {"tool": "gallery", "count": 1500, "entries": 1500, "granularity": "all", "select": "range", "truncated": True}


def job(state="wait"):
    return {"state": state, "title": "t", "url": URL, "args": ["-u", "x", URL], "gallery": True, "total": 3,
            "sub": "gallery"}


class ActivityWindow(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("ru")
        gui.QUEUE = QPATH
        self.w = gui.Window()
        self.w.jobs = []

    def tearDown(self):
        self.w.info_timer.stop()
        self.w.deleteLater()
        i18n.set_lang("ru")
        if os.path.exists(QPATH):
            os.remove(QPATH)

    def load(self, d, url=URL):
        w = self.w
        w.url.setText(url)
        w.info_for = w.info_url = url
        w.apply_info(d)

    def finish(self, code):
        w = self.w
        w.dl = object()
        w.cur = job("run")
        w.jobs = [w.cur]
        w.lines = []
        w.cancelled = False
        w.run = {"gallery": True, "total": 3, "done": 2, "item": None, "pct": None}
        w.on_finished(w.dl, code)

    # ---- простой ----
    def test_idle_area_is_hidden_from_start(self):
        w = self.w
        self.assertEqual(w.status.text(), IDLE)
        for name in ("activity_card", "q_box", "prog_card"):
            self.assertTrue(getattr(w, name).isHidden(), name)

    def test_structure(self):
        w = self.w
        self.assertTrue(w.activity_card.isAncestorOf(w.q_box))
        self.assertTrue(w.activity_card.isAncestorOf(w.prog_card))
        for name in ("status", "cancel"):
            self.assertTrue(w.prog_card.isAncestorOf(getattr(w, name)), name)
        self.assertTrue(w.q_box.isAncestorOf(w.qlist))

    def test_open_folder_is_always_reachable(self):
        w = self.w
        APP.processEvents()
        self.assertFalse(w.prog_card.isAncestorOf(w.open_btn))
        self.assertFalse(w.open_btn.isHidden())

    # ---- очередь ----
    def test_queue_height_follows_job_count(self):
        w = self.w
        hs = {}
        for n in (1, 2, 3, 4, 7):
            w.jobs = [job() for _ in range(n)]
            w.refresh_list()
            self.assertFalse(w.activity_card.isHidden(), n)
            self.assertFalse(w.q_box.isHidden(), n)
            hs[n] = w.qlist.maximumHeight()
        self.assertLess(hs[1], hs[2])
        self.assertLess(hs[2], hs[3])
        self.assertEqual(hs[3], hs[4])
        self.assertEqual(hs[4], hs[7])
        self.assertLess(hs[1], 70)  # раньше минимум был 90 px при одном задании

    def test_queue_alone_does_not_show_progress_strip(self):
        w = self.w
        w.jobs = [job()]
        w.refresh_list()
        self.assertTrue(w.prog_card.isHidden())

    def test_clearing_jobs_hides_area_again(self):
        w = self.w
        w.jobs = [job()]
        w.refresh_list()
        w.jobs = []
        w.refresh_list()
        self.assertTrue(w.activity_card.isHidden())

    # ---- статус и полоса ----
    def test_message_shows_strip_and_idle_hides_it(self):
        w = self.w
        w.set_status("Загрузка…")
        self.assertFalse(w.prog_card.isHidden())
        self.assertFalse(w.activity_card.isHidden())
        w.set_status(IDLE)
        self.assertTrue(w.prog_card.isHidden())
        self.assertTrue(w.activity_card.isHidden())

    def test_finished_run_keeps_result_and_bar(self):
        self.finish(0)
        w = self.w
        self.assertFalse(w.prog_card.isHidden())
        self.assertFalse(w.bar.isHidden())
        self.assertIn("Готово", w.status.text())

    def test_new_link_hides_bar_of_previous_run(self):
        self.finish(0)
        self.w.reset_info()
        self.assertTrue(self.w.bar.isHidden())

    # ---- галерея ----
    def test_gallery_inside_single_content_card(self):
        w = self.w
        self.load(info(5))
        self.assertFalse(w.gal_card.isHidden())
        self.assertTrue(w.content_card.isAncestorOf(w.gal_card))

    def test_gallery_header_is_one_row(self):
        w = self.w
        self.load(info(5))
        for name in ("title_lbl", "gal_count", "gal_size", "gal_all", "gal_none"):
            self.assertGreaterEqual(w.gal_head.indexOf(getattr(w, name)), 0, name)
        self.assertEqual(w.title_lbl.text(), "Галерея изображений · 5 файлов")
        self.assertEqual(w.gal_count.text(), "Выбрано 5 из 5")

    def test_gallery_title_plural(self):
        self.load(info(1))
        self.assertEqual(self.w.title_lbl.text(), "Галерея изображений · 1 файл")

    def test_gallery_title_english(self):
        w = self.w
        i18n.set_lang("en")
        w.retranslate()
        self.load(info(5))
        self.assertEqual(w.title_lbl.text(), "Image gallery · 5 files")
        self.assertFalse(CYR.search(w.title_lbl.text()))

    def test_all_mode_has_no_duplicate_counter(self):
        w = self.w
        self.load(ALL)
        self.assertEqual(w.gal_count.text(), "Вся галерея: 1500 файлов")  # текст прежний, контракт R3a
        self.assertTrue(w.gal_count.isHidden())
        self.assertTrue(w.gal_all.isHidden())
        self.assertTrue(w.gal_none.isHidden())
        self.assertFalse(w.gal_hint.isHidden())

    # ---- получение списка ----
    def test_list_progress_bar_sits_under_gallery_header(self):
        w = self.w
        w.url.setText(URL)
        w.on_list_progress(12, 50)
        self.assertEqual(w.title_lbl.text(), "Получено сведений о файлах: 12 из 50")
        self.assertEqual(w.bar.value(), 24)
        self.assertTrue(w.content_card.isAncestorOf(w.bar))
        self.assertFalse(w.bar.isHidden())

    def test_bar_returns_to_strip_when_list_is_ready(self):
        w = self.w
        w.url.setText(URL)
        w.on_list_progress(12, 50)
        self.load(info(5))
        self.assertTrue(w.prog_card.isAncestorOf(w.bar))
        self.assertTrue(w.bar.isHidden())  # в простое полоса места не занимает

    # ---- распределение высоты ----
    def stretches(self):
        w = self.w
        lay = w.main_lay
        return (lay.stretch(lay.indexOf(w.content_card)), lay.stretch(lay.indexOf(w.diag_box)),
                lay.stretch(w.spacer_idx))

    def test_stretch_follows_plan(self):
        w = self.w
        self.assertEqual(self.stretches(), ga.stretch_plan(False, False))
        self.load(info(5))
        self.assertFalse(w.gal_card.isHidden())
        self.assertEqual(self.stretches(), ga.stretch_plan(True, False))
        w.diag_btn.setChecked(True)
        self.assertEqual(self.stretches(), ga.stretch_plan(True, True))
        w.diag_btn.setChecked(False)
        self.assertEqual(self.stretches(), ga.stretch_plan(True, False))


if __name__ == "__main__":
    unittest.main()
