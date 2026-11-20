"""B2: высота плитки с миниатюрой (routedl_ggrid.tile_h, без Qt). Компактный режим B1 не меняется."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import routedl_ggrid as gg  # noqa: E402


class TileHeight(unittest.TestCase):
    def test_compact_unchanged(self):
        for w in (145, 160, 175):
            self.assertEqual(gg.tile_h(w, False), gg.TILE_H)
        self.assertEqual(gg.tile_h(150), gg.TILE_H)
        self.assertEqual(gg.TILE_H, 34)
        self.assertEqual(gg.grid_metrics(1000), (6, 166))  # геометрия по ширине не менялась

    def test_thumb_tile_is_4_3_plus_caption(self):
        for w in (145, 160, 175):
            inner = w - 2 * gg.PAD
            self.assertEqual(gg.tile_h(w, True), 2 * gg.PAD + inner * 3 // 4 + gg.CAP_H)
        self.assertEqual((gg.PAD, gg.CAP_H), (3, 30))
        self.assertEqual(gg.tile_h(145, True), 140)
        self.assertEqual(gg.tile_h(175, True), 162)

    def test_monotonic(self):
        hs = [gg.tile_h(w, True) for w in range(gg.MIN_W, gg.MAX_W + 1)]
        self.assertEqual(hs, sorted(hs))

    def test_bad_width(self):
        for w in (0, -5, None, True):
            self.assertEqual(gg.tile_h(w, True), gg.TILE_H)


if __name__ == "__main__":
    unittest.main()
