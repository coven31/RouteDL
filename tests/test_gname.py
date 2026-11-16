"""Этап A редизайна: имена плиток галереи из адресов (routedl_gname, без Qt и без сети)."""
import os
import re
import socket
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_gname as gn

FB = "Изображение {}"


class UrlFilename(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(gn.url_filename("https://site.example/a/b/27bc46.jpg"), "27bc46.jpg")

    def test_extension_and_case_kept(self):
        self.assertEqual(gn.url_filename("https://h.example/IMG_0001.JPEG"), "IMG_0001.JPEG")
        self.assertEqual(gn.url_filename("https://h.example/a.tar.gz"), "a.tar.gz")

    def test_query_and_fragment_dropped(self):
        self.assertEqual(gn.url_filename("https://h.example/p/x.png?w=100&sig=a/b.c#top/z.gif"), "x.png")
        self.assertEqual(gn.url_filename("https://h.example/p/x.png#frag"), "x.png")

    def test_percent_decoded(self):
        self.assertEqual(gn.url_filename("https://h.example/i/%D1%84%D0%BE%D1%82%D0%BE%20%D0%B1.jpg"), "фото б.jpg")
        self.assertEqual(gn.url_filename("https://h.example/a%20b%2Bc.jpg"), "a b+c.jpg")

    def test_plus_stays_plus(self):
        self.assertEqual(gn.url_filename("https://h.example/a+b.jpg"), "a+b.jpg")

    def test_no_extension_name_kept(self):
        self.assertEqual(gn.url_filename("https://h.example/image/12345"), "12345")

    def test_no_file_name(self):
        for u in ("https://h.example", "https://h.example/", "https://h.example/gallery/", "https://h.example/?a=1"):
            self.assertEqual(gn.url_filename(u), "", u)

    def test_empty_and_wrong_types(self):
        for v in ("", "   ", None, 123, b"x.jpg", [], {}, 1.5):
            self.assertEqual(gn.url_filename(v), "", repr(v))

    def test_malformed_no_exception(self):
        self.assertEqual(gn.url_filename("http://[::1/x.jpg"), "")
        for v in ("%%%", "http://", "://x", "https://h.example/%", "https://h.example/%zz.jpg", "\x00\x01", "????", "#"):
            self.assertIsInstance(gn.url_filename(v), str, v)

    def test_invalid_utf8_percent_has_no_replacement_char(self):
        r = gn.url_filename("https://h.example/%FF%FE.jpg")
        self.assertNotIn("�", r)
        self.assertTrue(r.endswith(".jpg"))

    def test_encoded_separators_give_last_component(self):
        self.assertEqual(gn.url_filename("https://h.example/x%2Fy.jpg"), "y.jpg")
        self.assertEqual(gn.url_filename("https://h.example/x%5Cy.jpg"), "y.jpg")
        self.assertEqual(gn.url_filename("https://h.example/..%2F..%2Fevil.jpg"), "evil.jpg")

    def test_control_characters_removed(self):
        self.assertEqual(gn.url_filename("https://h.example/a%0Ab%09c%00.jpg"), "abc.jpg")
        self.assertEqual(gn.url_filename("https://h.example/%00%0A"), "")

    def test_dot_names_are_empty(self):
        for u in ("https://h.example/.", "https://h.example/..", "https://h.example/%2e%2e", "https://h.example/a/..."):
            self.assertEqual(gn.url_filename(u), "", u)

    def test_spaces_trimmed_and_blank_is_empty(self):
        self.assertEqual(gn.url_filename("https://h.example/%20a.jpg%20"), "a.jpg")
        self.assertEqual(gn.url_filename("https://h.example/%20%20"), "")

    def test_long_name_not_truncated(self):
        name = "a" * 300 + ".jpg"
        self.assertEqual(gn.url_filename("https://h.example/" + name), name)

    def test_hidden_file_kept(self):
        self.assertEqual(gn.url_filename("https://h.example/.hidden"), ".hidden")


class DisplayNames(unittest.TestCase):
    def test_plain_list(self):
        urls = ["https://h/a/1.jpg", "https://h/a/2.jpg", "https://h/b/3.png"]
        self.assertEqual(gn.display_names(urls, FB), ["1.jpg", "2.jpg", "3.png"])

    def test_empty_inputs(self):
        self.assertEqual(gn.display_names([], FB), [])
        self.assertEqual(gn.display_names(None, FB), [])

    def test_default_fallback_is_russian(self):
        self.assertEqual(gn.display_names(["https://h/"]), ["Изображение 1"])

    def test_fallback_uses_position(self):
        urls = ["https://h/a.jpg", "https://h/", "https://h/b.jpg", "https://h/"]
        self.assertEqual(gn.display_names(urls, FB), ["a.jpg", "Изображение 2", "b.jpg", "Изображение 4"])

    def test_custom_fallback(self):
        self.assertEqual(gn.display_names(["", None], "Image {}"), ["Image 1", "Image 2"])

    def test_duplicates_get_suffix_before_extension(self):
        urls = ["https://a/x.jpg", "https://b/x.jpg", "https://c/x.jpg"]
        self.assertEqual(gn.display_names(urls, FB), ["x.jpg", "x (2).jpg", "x (3).jpg"])

    def test_duplicates_are_case_insensitive(self):
        r = gn.display_names(["https://a/X.JPG", "https://b/x.jpg"], FB)
        self.assertEqual(r[0], "X.JPG")
        self.assertEqual(r[1], "x (2).jpg")

    def test_suffix_does_not_collide_with_real_name(self):
        urls = ["https://a/x.jpg", "https://a/x (2).jpg", "https://b/x.jpg"]
        self.assertEqual(gn.display_names(urls, FB), ["x.jpg", "x (2).jpg", "x (3).jpg"])

    def test_no_extension_duplicates(self):
        self.assertEqual(gn.display_names(["https://a/1", "https://b/1"], FB), ["1", "1 (2)"])

    def test_all_results_unique_casefold(self):
        urls = ["https://a/A.JPG", "https://a/a.jpg", "https://a/a (2).jpg", "https://a/A (2).JPG", "https://a/a.jpg"]
        r = gn.display_names(urls, FB)
        self.assertEqual(len(r), len(urls))
        self.assertEqual(len({x.casefold() for x in r}), len(urls))
        self.assertEqual(r[0], "A.JPG")

    def test_fallback_collides_with_real_name(self):
        r = gn.display_names(["https://a/Изображение 2", "https://a/"], FB)
        self.assertEqual(len({x.casefold() for x in r}), 2)
        self.assertEqual(r[0], "Изображение 2")

    def test_input_not_mutated_and_any_iterable(self):
        urls = ["https://a/x.jpg", "https://b/x.jpg"]
        copy = list(urls)
        gn.display_names(urls, FB)
        self.assertEqual(urls, copy)
        self.assertEqual(gn.display_names(tuple(urls), FB), ["x.jpg", "x (2).jpg"])
        self.assertEqual(gn.display_names(iter(urls), FB), ["x.jpg", "x (2).jpg"])

    def test_scale_5000_identical_names(self):
        t = time.monotonic()
        r = gn.display_names(["https://h/%d/x.jpg" % i for i in range(5000)], FB)
        self.assertLess(time.monotonic() - t, 2.0)
        self.assertEqual(len(set(r)), 5000)
        self.assertEqual(r[0], "x.jpg")
        self.assertEqual(r[-1], "x (5000).jpg")


class NoNetwork(unittest.TestCase):
    def test_functions_do_not_touch_network(self):
        def boom(*a, **k):
            raise AssertionError("сетевой вызов из чистой функции")
        with mock.patch.object(socket, "socket", boom), mock.patch.object(socket, "getaddrinfo", boom):
            self.assertEqual(gn.url_filename("https://nohost.invalid/a.jpg"), "a.jpg")
            self.assertEqual(gn.display_names(["https://nohost.invalid/a.jpg"], FB), ["a.jpg"])

    def test_module_has_no_network_imports(self):
        with open(gn.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertIsNone(re.search(r"^\s*(import|from)\s+(socket|ssl|http|requests|urllib\.request)\b", src, re.M))


if __name__ == "__main__":
    unittest.main()
