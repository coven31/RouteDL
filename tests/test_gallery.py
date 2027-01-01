"""Контракт данных галереи (R3, бэкенд): список адресов, режим выбора, сжатие диапазонов, ключи gallery-dl."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_cli as c
import routedl_sel as sel

PAGES = "https://p.com/show/1\nhttps://p.com/show/2\nhttps://p.com/show/3\n"
FILES = "https://cdn.p.com/a.jpg\nhttps://cdn.p.com/b.jpg\nhttps://cdn.p.com/c.jpg\n"


class Contract(unittest.TestCase):
    def test_url_list(self):
        self.assertEqual(c.url_list("| https://a/1\nnoise\nftp://x\nhttps://a/2 \n"), ["https://a/1", "https://a/2"])

    def test_flat(self):
        r = c.gallery_info(FILES, FILES)
        self.assertEqual((r["entries"], r["count"], r["granularity"], r["select"]), (3, 3, "file", "range"))
        self.assertEqual(len(r["items"]), 3)

    def test_nested_one_to_one(self):
        r = c.gallery_info(PAGES, FILES)
        self.assertEqual((r["granularity"], r["select"]), ("file", "child-range"))
        self.assertEqual(r["items"][0], "https://cdn.p.com/a.jpg")

    def test_container_is_all(self):
        r = c.gallery_info("https://p.com/g/1\n", FILES)
        self.assertEqual((r["entries"], r["count"], r["granularity"]), (1, 3, "all"))
        self.assertNotIn("items", r)

    def test_entries_unknown(self):
        r = c.gallery_info("", FILES)
        self.assertEqual((r["granularity"], r["count"], r["select"]), ("all", 3, "range"))

    def test_nothing(self):
        r = c.gallery_info("", "")
        self.assertEqual((r["count"], r["granularity"]), (None, "all"))

    def test_truncated(self):
        r = c.gallery_info(FILES, FILES, limit=2)
        self.assertEqual((r["granularity"], r["truncated"]), ("all", True))  # решение 4: обрезанный список даёт режим all
        self.assertNotIn("items", r)


class Select(unittest.TestCase):
    def test_compress(self):
        self.assertEqual(sel.compress_ranges([1, 2, 3, 5, 7, 8, 8, 0]), "1-3,5,7-8")
        self.assertEqual(sel.compress_ranges([]), "")
        self.assertEqual(sel.compress_ranges({4}), "4")

    def test_valid(self):
        for ok in ("1", "1-3,5", "2-2"):
            self.assertTrue(sel.valid_select(ok), ok)
        for bad in ("", "0", "3-1", "a", "1,,2", "1-", "-1"):
            self.assertFalse(sel.valid_select(bad), bad)

    def test_cmd(self):
        cmd = c.build_cmd("gallery", "https://x/", None, None, False, "1080", select=["--child-range", "2-3"])
        self.assertEqual(cmd[-3:], ["--child-range", "2-3", "https://x/"])
        info = c.build_cmd("gallery", "https://x/", None, None, False, "1080", info=True, select=["--range", "1"])
        self.assertNotIn("--range", info)
        self.assertNotIn("--child-range", c.build_cmd("gallery", "https://x/", None, None, False, "1080"))


if __name__ == "__main__":
    unittest.main()
