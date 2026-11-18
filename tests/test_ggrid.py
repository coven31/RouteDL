"""B1: геометрия сетки плиток (routedl_ggrid, без Qt)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_ggrid as gg


class GridMetrics(unittest.TestCase):
    def test_constants_match_spec(self):
        self.assertEqual((gg.MIN_W, gg.MAX_W), (145, 175))

    def test_unmeasured_area(self):
        for v in (0, -5, None, "x", True, float("-inf")):
            self.assertEqual(gg.grid_metrics(v), (1, 145), repr(v))

    def test_narrower_than_min_tile(self):
        self.assertEqual(gg.grid_metrics(100), (1, 100))
        self.assertEqual(gg.grid_metrics(1), (1, 1))

    def test_known_values(self):
        for avail, exp in ((145, (1, 145)), (289, (1, 175)), (290, (2, 145)), (500, (3, 166)),
                           (870, (6, 145)), (1000, (6, 166)), (1400, (9, 155))):
            self.assertEqual(gg.grid_metrics(avail), exp, avail)

    def test_invariants_over_widths(self):
        prev = 1
        for avail in range(145, 3001):
            cols, w = gg.grid_metrics(avail)
            self.assertGreaterEqual(cols, prev, avail)  # столбцов не становится меньше при росте ширины
            prev = cols
            self.assertLessEqual(cols * w, avail, avail)
            self.assertTrue(145 <= w <= 175, (avail, w))
            if avail >= 145 * 2:
                self.assertLess(avail - cols * w, cols * 30 + 145, avail)  # ряд заполняет область, пустое место невелико

    def test_float_input(self):
        self.assertEqual(gg.grid_metrics(500.9), (3, 166))

    def test_custom_limits(self):
        self.assertEqual(gg.grid_metrics(1000, 200, 250), (5, 200))
        self.assertEqual(gg.grid_metrics(450, 200, 250), (2, 225))


if __name__ == "__main__":
    unittest.main()
