"""P3a: подпись списка галереи (чистый модуль routedl_sig, без сети и Qt). Тесты написаны ДО реализации и сейчас красные.

Контракт модуля:
  norm_url(url)          схема и хост в нижнем регистре, без userinfo, без стандартного порта, пустой путь = "/", путь с учётом регистра,
                         без параметров запроса и фрагмента
  make_sig(mode, urls)   mode "c" или "r": "<mode>:" + первые 12 hex SHA-1 от "\\n".join(norm_url(u) for u in urls) в UTF-8
                         (ValueError для пустого списка и неизвестного режима)
  parse_sig(s)           ("c"|"r", 12 hex) или None;  valid_sig(s) -> bool (строго: нижний регистр, без пробелов и перевода строки)
  mode_flag(sig)         "--child-range" для c:, "--range" для r: (ValueError для неверной подписи)
  list_flag(mode)        "-g" для c (элементы страницы), "-G" для r (файлы)
"""
import hashlib
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_sig as sg  # noqa: E402

U = ["https://a.com/1", "https://a.com/2", "https://a.com/3"]


class Norm(unittest.TestCase):
    def test_scheme_and_host_lowercase_path_case_kept(self):
        self.assertEqual(sg.norm_url("HTTPS://Cdn.P.com/a/B.jpg"), "https://cdn.p.com/a/B.jpg")

    def test_query_and_fragment_dropped(self):
        self.assertEqual(sg.norm_url("https://a.com/x.jpg?token=1&b=2#top"), "https://a.com/x.jpg")

    def test_empty_path_is_slash(self):
        self.assertEqual(sg.norm_url("https://a.com"), "https://a.com/")
        self.assertEqual(sg.norm_url("https://a.com?x=1"), "https://a.com/")

    def test_default_ports_dropped_other_kept(self):
        self.assertEqual(sg.norm_url("https://a.com:443/x"), "https://a.com/x")
        self.assertEqual(sg.norm_url("http://a.com:80/x"), "http://a.com/x")
        self.assertEqual(sg.norm_url("http://a.com:8080/x"), "http://a.com:8080/x")
        self.assertEqual(sg.norm_url("https://a.com:80/x"), "https://a.com:80/x")

    def test_userinfo_dropped(self):
        self.assertEqual(sg.norm_url("https://user:pass@a.com/x"), "https://a.com/x")

    def test_trailing_slash_is_significant(self):
        self.assertNotEqual(sg.norm_url("https://a.com/x/"), sg.norm_url("https://a.com/x"))

    def test_idempotent(self):
        once = sg.norm_url("HTTP://A.com:80/Q?z=1#f")
        self.assertEqual(sg.norm_url(once), once)


class Sig(unittest.TestCase):
    def test_format(self):
        self.assertRegex(sg.make_sig("c", U), r"^c:[0-9a-f]{12}$")
        self.assertRegex(sg.make_sig("r", U), r"^r:[0-9a-f]{12}$")

    def test_algorithm_is_pinned(self):
        want = hashlib.sha1("\n".join(U).encode("utf-8")).hexdigest()[:12]
        self.assertEqual(sg.make_sig("c", U), "c:" + want)
        self.assertEqual(sg.make_sig("r", U), "r:" + want)

    def test_deterministic(self):
        self.assertEqual(sg.make_sig("c", U), sg.make_sig("c", list(U)))

    def test_order_sensitive(self):
        self.assertNotEqual(sg.make_sig("c", U), sg.make_sig("c", [U[1], U[0], U[2]]))

    def test_insert_delete_sensitive(self):
        base = sg.make_sig("c", U)
        self.assertNotEqual(base, sg.make_sig("c", U[:2]))
        self.assertNotEqual(base, sg.make_sig("c", U + ["https://a.com/4"]))
        self.assertNotEqual(base, sg.make_sig("c", [U[0], "https://a.com/new", U[1], U[2]]))

    def test_duplicates_sensitive(self):
        self.assertNotEqual(sg.make_sig("c", U), sg.make_sig("c", U + [U[2]]))

    def test_ignores_query_fragment_host_and_scheme_case(self):
        a = ["https://a.com/1?x=1", "HTTPS://A.COM/2#f", "https://a.com:443/3"]
        self.assertEqual(sg.make_sig("c", a), sg.make_sig("c", U))

    def test_path_case_matters(self):
        self.assertNotEqual(sg.make_sig("c", ["https://a.com/A"]), sg.make_sig("c", ["https://a.com/a"]))

    def test_empty_list_and_bad_mode_rejected(self):
        with self.assertRaises(ValueError):
            sg.make_sig("c", [])
        for bad in ("x", "", "child-range", None):
            with self.assertRaises(ValueError):
                sg.make_sig(bad, U)


class Parse(unittest.TestCase):
    GOOD = ("c:0123456789ab", "r:ffffffffffff")
    BAD = ("", None, "c:", "c:0123456789a", "c:0123456789abc", "x:0123456789ab", "c:0123456789AB", "c0123456789ab",
           " c:0123456789ab", "c:0123456789ab\n", "c:0123456789ag", 5)

    def test_valid(self):
        for s in self.GOOD:
            self.assertTrue(sg.valid_sig(s), s)

    def test_invalid(self):
        for s in self.BAD:
            self.assertFalse(sg.valid_sig(s), repr(s))
            self.assertIsNone(sg.parse_sig(s), repr(s))

    def test_parse(self):
        self.assertEqual(sg.parse_sig("c:0123456789ab"), ("c", "0123456789ab"))
        self.assertEqual(sg.parse_sig("r:ffffffffffff"), ("r", "ffffffffffff"))

    def test_roundtrip_with_make_sig(self):
        for mode in ("c", "r"):
            self.assertEqual(sg.parse_sig(sg.make_sig(mode, U))[0], mode)

    def test_flags(self):
        self.assertEqual(sg.mode_flag("c:0123456789ab"), "--child-range")
        self.assertEqual(sg.mode_flag("r:0123456789ab"), "--range")
        with self.assertRaises(ValueError):
            sg.mode_flag("z:0123456789ab")
        self.assertEqual(sg.list_flag("c"), "-g")
        self.assertEqual(sg.list_flag("r"), "-G")
        with self.assertRaises(ValueError):
            sg.list_flag("x")


if __name__ == "__main__":
    unittest.main()
