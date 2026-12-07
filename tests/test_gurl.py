"""B2.2: приём ссылок без схемы (routedl_gurl.normalize_url, чистая функция без Qt).

Правило: строка без схемы, без пробелов, чей хост выглядит как домен (метки через точку, буквенная зона от 2 знаков,
необязательный порт), получает https://. Всё остальное возвращается без изменений (после strip) и остаётся ошибкой окна."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import routedl_gurl as gu  # noqa: E402


class AddsScheme(unittest.TestCase):
    def test_bare_domains(self):
        cases = {
            "site-a.example/user1": "https://site-a.example/user1",
            "site-a.example/user1/": "https://site-a.example/user1/",
            "site-b.example/u/user2": "https://site-b.example/u/user2",
            "www.youtube.com/watch?v=abc": "https://www.youtube.com/watch?v=abc",
            "example.com": "https://example.com",
            "example.com:8080/x": "https://example.com:8080/x",
            "sub.domain.example.co.uk/p#f": "https://sub.domain.example.co.uk/p#f",
            "example.com?q=1": "https://example.com?q=1",
            "//example.com/x": "https://example.com/x",
            "  site-a.example/x  ": "https://site-a.example/x",
            "\tsite-b.example/u/a\n": "https://site-b.example/u/a",
        }
        for src, want in cases.items():
            self.assertEqual(gu.normalize_url(src), want, repr(src))

    def test_international_domains(self):
        self.assertEqual(gu.normalize_url("пример.рф/путь"), "https://пример.рф/путь")
        self.assertEqual(gu.normalize_url("xn--e1afmkfd.xn--p1ai/"), "https://xn--e1afmkfd.xn--p1ai/")

    def test_idempotent(self):
        for src in ("site-a.example/user1", "example.com:8080/x", "//example.com/x", "пример.рф"):
            once = gu.normalize_url(src)
            self.assertEqual(gu.normalize_url(once), once, src)

    def test_result_is_accepted_by_window_check(self):
        out = gu.normalize_url("site-a.example/user1")
        self.assertTrue(out.lower().startswith(("http://", "https://")))


class KeepsAsIs(unittest.TestCase):
    def test_already_valid(self):
        self.assertEqual(gu.normalize_url("https://a.com/x"), "https://a.com/x")
        self.assertEqual(gu.normalize_url("HTTP://A.com"), "HTTP://A.com")
        self.assertEqual(gu.normalize_url("  https://a.com  "), "https://a.com")

    def test_not_a_domain(self):
        for src in ("localhost", "localhost:8080/x", "foo", "a.b", "1.2.3", "192.168.0.1/x", ".com", "a..com",
                    "com.", "C:\\dir\\file", "user@host.com/x", "mailto:a@b.com", "example.com:80abc",
                    "example.com:", "http:/a.com", "https:/a.com"):
            self.assertEqual(gu.normalize_url(src), src, repr(src))

    def test_other_schemes(self):
        for src in ("ftp://a.com/x", "file:///C:/x", "magnet:?xt=urn:btih:abc", "ws://a.com"):
            self.assertEqual(gu.normalize_url(src), src, repr(src))

    def test_whitespace_inside(self):
        for src in ("foo bar.com", "a.com b", "a.com\nb.com", "a.com/x y"):
            self.assertEqual(gu.normalize_url(src), src.strip(), repr(src))

    def test_empty_and_garbage_types(self):
        self.assertEqual(gu.normalize_url(""), "")
        self.assertEqual(gu.normalize_url("   "), "")
        for bad in (None, 5, [], b"a.com", True):
            self.assertEqual(gu.normalize_url(bad), "", repr(bad))


if __name__ == "__main__":
    unittest.main()
