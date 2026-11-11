"""Целостность загрузки галереи (пакет P1): итог по событиям gallery-dl. Тесты написаны ДО реализации и сейчас красные.
Ожидаемый API в routedl_cli:
  parse_events(text) -> (items, orphans)    items: [{"ev": [(метка, путь), ...]}], метки P (prepare), A (after), S (skip), E (error)
  classify_events(items, selected, exists=..., size=..., norm=...) -> dict(saved, skipped_existing, skipped_collision, failed, unconfirmed)
  result_exit(res, selected) -> 0 или 7
  new_event_log(folder) -> путь нового (ещё не существующего) файла событий"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_cli as c

OK = dict(exists=lambda p: True, size=lambda p: 10, norm=str.lower)


def run(text, selected, **kw):
    items, _ = c.parse_events(text)
    return c.classify_events(items, selected, **{**OK, **kw})


class Parse(unittest.TestCase):
    def test_basic(self):
        items, orphans = c.parse_events("P|d/\nA|d/a.jpg\nnoise\n\nP|d/\nS|d/a.jpg\n")
        self.assertEqual(orphans, 0)
        self.assertEqual(items, [{"ev": [("A", "d/a.jpg")]}, {"ev": [("S", "d/a.jpg")]}])

    def test_orphan_events_counted(self):
        items, orphans = c.parse_events("A|x\nP|d/\nA|y\n")
        self.assertEqual((len(items), orphans), (1, 1))

    def test_unique_logs(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = c.new_event_log(d), c.new_event_log(d)
            self.assertNotEqual(a, b)
            self.assertFalse(os.path.exists(a))


class Classify(unittest.TestCase):
    def test_clean(self):
        r = run("P|d/\nA|d/1.jpg\nP|d/\nA|d/2.jpg\n", 2)
        self.assertEqual(r, dict(saved=2, skipped_existing=0, skipped_collision=0, failed=0, unconfirmed=0))
        self.assertEqual(c.result_exit(r, 2), 0)

    def test_collision_first_run(self):
        r = run("P|d/\nA|d/img.jpg\nP|d/\nS|d/img.jpg\nP|d/\nS|d/img.jpg\n", 3)
        self.assertEqual((r["saved"], r["skipped_collision"], r["skipped_existing"]), (1, 2, 0))
        self.assertEqual(c.result_exit(r, 3), 7)

    def test_existing_from_previous_run(self):
        r = run("P|d/\nS|d/1.jpg\nP|d/\nS|d/2.jpg\n", 2)
        self.assertEqual((r["skipped_existing"], r["skipped_collision"]), (2, 0))
        self.assertEqual(c.result_exit(r, 2), 0)

    def test_collision_found_on_rerun(self):  # на диске один файл, элементов три: потеря видна и без события A
        r = run("P|d/\nS|d/img.jpg\nP|d/\nS|d/img.jpg\nP|d/\nS|d/img.jpg\n", 3)
        self.assertEqual((r["skipped_collision"], r["skipped_existing"]), (3, 0))
        self.assertEqual(c.result_exit(r, 3), 7)

    def test_case_insensitive_paths(self):
        r = run("P|d/\nA|D/Img.jpg\nP|d/\nS|d/img.JPG\n", 2)
        self.assertEqual((r["saved"], r["skipped_collision"]), (1, 1))

    def test_failed(self):
        r = run("P|d/\nE|d/1.jpg\nP|d/\nA|d/2.jpg\n", 2)
        self.assertEqual((r["failed"], r["saved"]), (1, 1))
        self.assertEqual(c.result_exit(r, 2), 7)

    def test_interrupted_and_not_started(self):
        r = run("P|d/\nA|d/1.jpg\nP|d/\n", 5)
        self.assertEqual((r["saved"], r["unconfirmed"]), (1, 4))
        self.assertEqual(c.result_exit(r, 5), 7)

    def test_saved_but_file_missing_or_empty(self):
        self.assertEqual(run("P|d/\nA|d/1.jpg\n", 1, exists=lambda p: False)["unconfirmed"], 1)
        self.assertEqual(run("P|d/\nA|d/1.jpg\n", 1, size=lambda p: 0)["unconfirmed"], 1)

    def test_last_terminal_event_wins_and_counts_once(self):
        r = run("P|d/\nE|d/1.jpg\nA|d/1.jpg\n", 1)
        self.assertEqual((r["saved"], r["failed"]), (1, 0))
        self.assertEqual(sum(r.values()), 1)

    def test_no_events_at_all(self):
        r = run("", 3)
        self.assertEqual(r["unconfirmed"], 3)
        self.assertEqual(c.result_exit(r, 3), 7)


if __name__ == "__main__":
    unittest.main()
