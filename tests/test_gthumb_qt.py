"""B2, отрисовка плиток с миниатюрой (offscreen, без экрана): режим «миниатюры» меняет высоту ячейки и рисует картинку из роли THUMB_ROLE,
компактный режим B1 остаётся прежним. Без PySide6 тесты пропускаются."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication, QListWidgetItem
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

import routedl_ggrid as gg  # noqa: E402


def red_pixmap():
    pm = QPixmap(320, 240)
    pm.fill(QColor(255, 0, 0))
    return pm


def is_red(c):
    return c.red() > 200 and c.green() < 60 and c.blue() < 60


@unittest.skipUnless(HAVE_QT, "нет PySide6")
class TileThumbs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, thumbs=True, n=6):
        from routedl_gtile import GalList
        lst = GalList()
        lst.resize(720, 520)
        for k in range(n):
            it = QListWidgetItem("name%d" % k)
            it.setCheckState(Qt.CheckState.Checked)  # выбранная плитка не приглушается
            lst.addItem(it)
        if thumbs:
            lst.set_thumbs(True)
        lst.show()
        QApplication.processEvents()
        lst.relayout()
        QApplication.processEvents()
        self.addCleanup(lst.close)
        return lst

    def shot(self, lst):
        QApplication.processEvents()
        return lst.viewport().grab().toImage()

    def test_off_by_default(self):
        from routedl_gtile import GalList
        lst = GalList()
        self.assertFalse(lst.thumbs_on)
        self.assertEqual(lst.gridSize().height(), gg.TILE_H)

    def test_height_follows_mode(self):
        lst = self.make()
        self.assertTrue(lst.thumbs_on)
        self.assertEqual(lst.gridSize().height(), gg.tile_h(lst.gridSize().width(), True))
        lst.set_thumbs(False)
        QApplication.processEvents()
        self.assertFalse(lst.thumbs_on)
        self.assertEqual(lst.gridSize().height(), gg.TILE_H)

    def test_thumbnail_painted_and_placeholder_differs(self):
        from routedl_gtile import THUMB_ROLE
        lst = self.make()
        lst.item(0).setData(THUMB_ROLE, red_pixmap())
        img = self.shot(lst)
        gs = lst.gridSize()
        y = gg.PAD + (gs.width() - 2 * gg.PAD) * 3 // 4 // 2
        self.assertTrue(is_red(img.pixelColor(gs.width() // 2, y)))  # плитка 0: картинка
        self.assertFalse(is_red(img.pixelColor(gs.width() + gs.width() // 2, y)))  # плитка 1: заглушка

    def test_compact_mode_ignores_thumbnail_data(self):
        from routedl_gtile import THUMB_ROLE
        lst = self.make(thumbs=False)
        lst.item(0).setData(THUMB_ROLE, red_pixmap())
        img = self.shot(lst)
        gs = lst.gridSize()
        self.assertFalse(is_red(img.pixelColor(gs.width() // 2, gs.height() // 2)))

    def test_selected_tile_still_marked_in_thumb_mode(self):
        from PySide6.QtCore import Qt
        lst = self.make()
        lst.item(0).setCheckState(Qt.CheckState.Unchecked)
        before = self.shot(lst)
        lst.item(0).setCheckState(Qt.CheckState.Checked)
        after = self.shot(lst)
        self.assertNotEqual(before, after)  # рамка и галочка рисуются поверх миниатюры


if __name__ == "__main__":
    unittest.main()
