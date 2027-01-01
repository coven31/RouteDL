"""R3a: строки модели выбора переводятся на английский (без Qt)."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_i18n as i18n
import routedl_gsel as g

CYR = re.compile("[А-Яа-яЁё]")
FULL = {"selected": 10, "saved": 6, "skipped_existing": 2, "skipped_collision": 1, "failed": 1, "unconfirmed": 1}


class GselI18n(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")

    def tearDown(self):
        i18n.set_lang("ru")

    def check(self, s):
        self.assertFalse(CYR.search(i18n.tr(s)), f"{s!r} -> {i18n.tr(s)!r}")

    def test_static(self):
        for s in (g.HINT_ZERO, g.HINT_TRUNC, g.HINT_ALL, "Вся галерея", "Выбрать все", "Снять выбор",
                  "Галерея изменилась: обновите сведения и повторите",
                  "Галерея изменилась во время загрузки: проверьте файлы"):
            self.check(s)

    def test_numeric(self):
        for n in (0, 1, 2, 4, 5, 11, 12, 21, 22, 100, 1500):
            self.check(f"Скачать {g.files_word(n)}")
            self.check(f"Вся галерея: {g.files_word(n)}")
            self.check(f"Выбрано {n} из 1500")
        self.check(g.progress_text(12, 50))
        self.check(g.progress_text(3, None))

    def test_results(self):
        self.check(g.result_text(FULL))
        self.check(g.result_text({"saved": 5}))
        self.check("Готово: файлы в папке загрузок. " + g.result_text(FULL))
        self.check("Галерея изменилась во время загрузки: проверьте файлы. " + g.result_text(FULL))

    def test_result_exact(self):
        self.assertEqual(i18n.tr("Готово: файлы в папке загрузок. Сохранено 3 из 3"),
                         "Done: files are in the downloads folder. Saved 3 of 3")
        self.assertEqual(i18n.tr("Сохранено 6 из 10; уже были: 2; не удалось: 1"),
                         "Saved 6 of 10; already present: 2; failed: 1")

    def test_titles(self):
        for n in (1, 4, 5, 21):
            noun = "file" if n == 1 else "files"
            self.assertEqual(i18n.tr_title(f"Галерея ({g.files_word(n)}): x.com/a"), f"Gallery ({n} {noun}): x.com/a")

    def test_ru_unchanged(self):
        i18n.set_lang("ru")
        self.assertEqual(i18n.tr(g.HINT_ZERO), g.HINT_ZERO)


if __name__ == "__main__":
    unittest.main()
