"""B1: делегат плиток и сетка (нужен PySide6, offscreen; без PySide6 тесты пропускаются)."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPalette
    from PySide6.QtWidgets import QApplication, QListWidgetItem, QStyleOptionViewItem
    ACCENT, TEXT, BG = QColor("#3B82F6"), QColor("#E6EDF3"), QColor("#161D27")
    HAVE = True
except ImportError:
    HAVE = False


def dist(a, b):
    return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue()))


@unittest.skipUnless(HAVE, "нет PySide6")
class Tiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self, n=3, width=700):
        import routedl_gtile as gt
        lst = gt.GalList()
        for i in range(n):
            it = QListWidgetItem("file_%d.jpg" % i)
            it.setCheckState(Qt.CheckState.Unchecked)
            lst.addItem(it)
        lst.resize(width, 300)
        lst.show()
        self.app.processEvents()
        return lst

    def render(self, lst, checked):
        import routedl_gtile as gt
        it = lst.item(0)
        it.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        pal = QPalette()
        pal.setColor(QPalette.ColorRole.Highlight, ACCENT)
        pal.setColor(QPalette.ColorRole.Text, TEXT)
        opt = QStyleOptionViewItem()
        opt.initFrom(lst.viewport())
        opt.palette = pal
        opt.rect = QRect(0, 0, 170, gt.gg.TILE_H)
        img = QImage(170, gt.gg.TILE_H, QImage.Format.Format_ARGB32)
        img.fill(BG)
        p = QPainter(img)
        gt.TileDelegate(lst).paint(p, opt, lst.model().index(0, 0))
        p.end()
        return img

    def test_grid_follows_width(self):
        for width in (400, 700, 1100):
            lst = self.make(width=width)
            w = lst.gridSize().width()
            self.assertTrue(145 <= w <= 175, (width, w))
            self.assertLessEqual(w, lst.viewport().width())

    def test_no_horizontal_scrollbar_and_no_item_widgets(self):
        lst = self.make(n=300)
        self.assertEqual(lst.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for i in (0, 150, 299):
            self.assertIsNone(lst.indexWidget(lst.model().index(i, 0)))

    def test_selected_tile_has_accent_border(self):
        lst = self.make()
        on, off = self.render(lst, True), self.render(lst, False)
        self.assertLess(dist(QColor(on.pixel(4, 17)), ACCENT), 45)
        self.assertGreater(dist(QColor(off.pixel(4, 17)), ACCENT), 60)

    def test_check_mark_only_when_selected(self):
        lst = self.make()
        on, off = self.render(lst, True), self.render(lst, False)

        def whites(img):
            return sum(1 for x in range(11, 27) for y in range(8, 26) if min(QColor(img.pixel(x, y)).getRgb()[:3]) >= 250)
        self.assertGreaterEqual(whites(on), 3)
        self.assertEqual(whites(off), 0)

    def test_excluded_text_is_dimmed_not_struck(self):
        lst = self.make()
        on, off = self.render(lst, True), self.render(lst, False)

        def brightest(img):
            return max(QColor(img.pixel(x, y)).lightness() for x in range(40, 160) for y in range(8, 26))
        self.assertGreater(brightest(on), brightest(off) + 25)
        row = [QColor(off.pixel(x, 17)).lightness() for x in range(40, 160)]
        self.assertLess(sum(1 for v in row if v > BG.lightness() + 60) , 100)  # сплошной линии зачёркивания нет


if __name__ == "__main__":
    unittest.main()
