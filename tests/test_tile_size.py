"""B2.1: выбор размера плиток галереи (мелкие / средние / крупные). Диапазоны ширины и выбор из конфига: без Qt; смена размера в GalList: offscreen."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import routedl_ggrid as gg  # noqa: E402
import routedl_gthumb as gt  # noqa: E402

try:
    from PySide6.QtWidgets import QApplication, QListWidgetItem
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


class TileRange(unittest.TestCase):
    def test_keys_and_default(self):
        self.assertEqual(gg.TILE_SIZES, ("s", "m", "l"))
        self.assertEqual(gg.DEFAULT_SIZE, "s")

    def test_medium_is_the_b1_size(self):
        self.assertEqual(gg.tile_range("m"), (gg.MIN_W, gg.MAX_W))

    def test_ranges_ordered(self):
        s, m, l = (gg.tile_range(k) for k in gg.TILE_SIZES)
        for lo, hi in (s, m, l):
            self.assertLessEqual(lo, hi)
        self.assertLess(s[1], m[0] + 1)
        self.assertLess(m[1], l[0] + 1)
        self.assertEqual(s, (100, 125))
        self.assertEqual(l, (220, 270))

    def test_unknown_key_falls_back(self):
        for bad in (None, "x", 5, "", "S", True):
            self.assertEqual(gg.tile_range(bad), gg.tile_range(gg.DEFAULT_SIZE), repr(bad))

    def test_columns_follow_size(self):
        cs = [gg.grid_metrics(1000, *gg.tile_range(k))[0] for k in gg.TILE_SIZES]
        self.assertEqual(cs, [10, 6, 4])
        for k in gg.TILE_SIZES:
            lo, hi = gg.tile_range(k)
            _c, w = gg.grid_metrics(1000, lo, hi)
            self.assertTrue(lo <= w <= hi, k)

    def test_cache_resolution_covers_largest_tile(self):
        self.assertGreaterEqual(gt.THUMB_W, gg.tile_range("l")[1] + 50)


class ConfigSize(unittest.TestCase):
    def test_valid(self):
        for k in ("s", "m", "l"):
            self.assertEqual(gt.tile_size({"tile_size": k}), k)

    def test_default_and_garbage(self):
        for cfg in ({}, None, {"tile_size": "xl"}, {"tile_size": 3}, {"tile_size": None}, "s", []):
            self.assertEqual(gt.tile_size(cfg), "s", repr(cfg))


@unittest.skipUnless(HAVE_QT, "нет PySide6")
class ListSize(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self):
        from routedl_gtile import GalList
        lst = GalList()
        lst.resize(720, 520)
        for k in range(8):
            lst.addItem(QListWidgetItem("n%d" % k))
        lst.set_thumbs(True)
        lst.show()
        QApplication.processEvents()
        lst.relayout()
        self.addCleanup(lst.close)
        return lst

    def test_default_is_small(self):
        lst = self.make()
        self.assertEqual(lst.size_key, "s")
        lo, hi = gg.tile_range("s")
        self.assertTrue(lo <= lst.gridSize().width() <= hi)

    def test_switch_sizes(self):
        lst = self.make()
        lst.set_tile_size("l")
        lo, hi = gg.tile_range("l")
        self.assertEqual(lst.size_key, "l")
        self.assertTrue(lo <= lst.gridSize().width() <= hi)
        self.assertEqual(lst.gridSize().height(), gg.tile_h(lst.gridSize().width(), True))
        lst.set_tile_size("m")
        lo, hi = gg.tile_range("m")
        self.assertTrue(lo <= lst.gridSize().width() <= hi)

    def test_unknown_key_ignored(self):
        lst = self.make()
        before = lst.gridSize()
        lst.set_tile_size("zzz")
        self.assertEqual(lst.size_key, "s")
        self.assertEqual(lst.gridSize(), before)

    def test_change_notifies_view(self):
        lst = self.make()
        seen = []
        lst.view_changed.connect(lambda: seen.append(1))
        lst.set_tile_size("m")
        self.assertTrue(seen)

    def test_compact_mode_unaffected_by_size(self):
        lst = self.make()
        lst.set_thumbs(False)
        lst.set_tile_size("l")
        self.assertEqual(lst.gridSize().height(), gg.TILE_H)


if __name__ == "__main__":
    unittest.main()
