"""C2.1: причина отказа Cloudflare в маршруте и компактная карточка галереи без выбора файлов (Qt offscreen)."""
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
import routedl_groute as gr
import routedl_gui as gui
import routedl_i18n as i18n

APP = QApplication.instance() or QApplication([])
URL = "https://example.com/gallery/1"
CYR = re.compile("[А-Яа-яЁё]")
REASON = "Сайт требует проверку Cloudflare"
SIG = "c:0123456789ab"
ALL = {"tool": "gallery", "count": 1500, "entries": 1500, "granularity": "all", "select": "range", "truncated": True}
NOCOUNT = {"tool": "gallery", "count": None, "entries": None, "granularity": "all", "select": "range",
           "truncated": False}


def info(n=5):
    return {"tool": "gallery", "count": n, "entries": n, "granularity": "file", "select": "child-range",
            "truncated": False, "items": [f"img_{k}.jpg" for k in range(1, n + 1)], "sig": SIG}


class CloudflareReason(unittest.TestCase):
    LINES = ("[site-a][error] ChallengeError: Cloudflare challenge (403 Forbidden) for 'https://site-a.example/x/'",
             "[site-a][warning] Cloudflare challenge")

    def test_reason_from_log_line(self):
        for line in self.LINES:
            r = gr.RouteInfo()
            r.start()
            self.assertTrue(r.feed(line), line)
            self.assertEqual(r.reason, REASON, line)
            self.assertEqual(r.kind, "checking", line)  # вид маршрута не меняется

    def test_route_kind_is_kept(self):
        r = gr.RouteInfo()
        r.feed("[RouteDL +1с] маршрут: локальный DPI-обход (ByeDPI)")
        kind = r.kind
        r.feed(self.LINES[0])
        self.assertEqual(r.kind, kind)
        self.assertEqual(r.reason, REASON)

    def test_reason_is_translated(self):
        i18n.set_lang("en")
        try:
            out = i18n.tr(REASON)
            self.assertNotEqual(out, REASON)
            self.assertFalse(CYR.search(out))
        finally:
            i18n.set_lang("ru")


class CompactGalleryCard(unittest.TestCase):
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

    def stretches(self):
        w = self.w
        lay = w.main_lay
        return (lay.stretch(lay.indexOf(w.content_card)), lay.stretch(lay.indexOf(w.diag_box)),
                lay.stretch(w.spacer_idx))

    def test_all_mode_card_does_not_take_free_height(self):
        self.load(ALL)
        self.assertTrue(self.w.gal_list.isHidden())
        self.assertFalse(self.w.gal_hint.isHidden())
        self.assertEqual(self.stretches(), ga.stretch_plan(False, False))

    def test_unknown_count_card_does_not_take_free_height(self):
        self.load(NOCOUNT)
        self.assertTrue(self.w.gal_list.isHidden())
        self.assertEqual(self.stretches(), ga.stretch_plan(False, False))

    def test_all_mode_with_diagnostics_open(self):
        self.load(ALL)
        self.w.diag_btn.setChecked(True)
        self.assertEqual(self.stretches(), ga.stretch_plan(False, True))

    def test_selectable_gallery_still_takes_free_height(self):
        self.load(info(5))
        self.assertFalse(self.w.gal_list.isHidden())
        self.assertEqual(self.stretches(), ga.stretch_plan(True, False))

    def test_switch_between_modes(self):
        self.load(info(5))
        self.load(ALL)
        self.assertEqual(self.stretches(), ga.stretch_plan(False, False))
        self.load(info(5))
        self.assertEqual(self.stretches(), ga.stretch_plan(True, False))


if __name__ == "__main__":
    unittest.main()
