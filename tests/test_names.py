"""Уникальные имена файлов галереи: тесты модуля routedl_names без сети и Qt.

Контракт модуля:
  KEYS = ("token", "id", "hash", "md5")
  PROBE_EVENT                      строка для --print-to-file: "after:A|{_path}|{token}|{id}|{hash}|{md5}"
  parse_probe(text)                -> [{"path": str, "keys": {ключ: значение | None}}]
  find_groups(entries, norm)       -> [[индексы]] группы с одинаковым итоговым путём (только размером >= 2)
  pick_key(entries, groups, order) -> ключ | None
  make_plan(entries, norm)         -> {"groups","lost","key","values","rule","warnings"}
  build_rule(key, values, fmt, default) -> словарь для extractor.filename
  settings_json(rule), write_settings(path, rule)
  cache_get(folder, key, now, ttl), cache_put(folder, key, plan, now)
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import routedl_names as nm  # noqa: E402


def E(path, **keys):
    return {"path": path, "keys": {k: keys.get(k) for k in nm.KEYS}}


class ParseProbe(unittest.TestCase):
    def test_basic(self):
        text = "A|C:\\d\\a.jpg|t1|5|None|\nA|C:\\d\\b.jpg|t2|6|h|m\n"
        got = nm.parse_probe(text)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]["path"], "C:\\d\\a.jpg")
        self.assertEqual(got[0]["keys"], {"token": "t1", "id": "5", "hash": None, "md5": None})
        self.assertEqual(got[1]["keys"]["md5"], "m")

    def test_none_and_empty_are_absent(self):
        got = nm.parse_probe("A|x.jpg|None||None|  \n")
        self.assertEqual(got[0]["keys"], {"token": None, "id": None, "hash": None, "md5": None})

    def test_noise_ignored(self):
        text = "P|x\ngarbage\nA|only\n\nS|x|1|2|3|4\nA|ok.jpg|t|1|h|m\n"
        got = nm.parse_probe(text)
        self.assertEqual([g["path"] for g in got], ["ok.jpg"])

    def test_crlf_and_spaces(self):
        got = nm.parse_probe("A|C:\\my dir\\a b.jpg|t|1|h|m\r\n")
        self.assertEqual(got[0]["path"], "C:\\my dir\\a b.jpg")
        self.assertEqual(got[0]["keys"]["md5"], "m")


class FindGroups(unittest.TestCase):
    def test_no_conflicts(self):
        es = [E("a"), E("b"), E("c")]
        self.assertEqual(nm.find_groups(es, norm=str.lower), [])

    def test_case_insensitive(self):
        es = [E("C:\\D\\X.jpg"), E("c:\\d\\x.jpg")]
        self.assertEqual(nm.find_groups(es, norm=str.lower), [[0, 1]])

    def test_case_sensitive_when_norm_identity(self):
        es = [E("A"), E("a")]
        self.assertEqual(nm.find_groups(es, norm=lambda s: s), [])

    def test_two_groups_ordered_singles_excluded(self):
        es = [E("a"), E("b"), E("a"), E("c"), E("b")]
        self.assertEqual(nm.find_groups(es, norm=str.lower), [[0, 2], [1, 4]])

    def test_empty_path_not_grouped(self):
        es = [E(""), E("")]
        self.assertEqual(nm.find_groups(es, norm=str.lower), [])


class PickKey(unittest.TestCase):
    def setUp(self):
        self.es = [E("a", token="t1", id="1"), E("a", token="t2", id="2"), E("b")]
        self.groups = [[0, 1]]

    def test_priority_token(self):
        self.assertEqual(nm.pick_key(self.es, self.groups), "token")

    def test_missing_in_member_falls_to_next(self):
        es = [E("a", token="t1", id="1"), E("a", id="2")]
        self.assertEqual(nm.pick_key(es, [[0, 1]]), "id")

    def test_duplicate_inside_group_skipped(self):
        es = [E("a", token="same", id="1"), E("a", token="same", id="2")]
        self.assertEqual(nm.pick_key(es, [[0, 1]]), "id")

    def test_duplicate_across_groups_allowed(self):
        es = [E("a", token="x"), E("a", token="y"), E("b", token="x"), E("b", token="y")]
        self.assertEqual(nm.pick_key(es, [[0, 1], [2, 3]]), "token")

    def test_key_absent_in_non_members_is_fine(self):
        self.assertEqual(nm.pick_key(self.es, self.groups), "token")  # третий элемент без ключей

    def test_string_none_and_empty_are_absent(self):
        es = [E("a", token="None", id="1"), E("a", token="", id="2")]
        self.assertEqual(nm.pick_key(es, [[0, 1]]), "id")

    def test_all_group_members_must_have_key(self):
        es = [E("a", token="t1"), E("a", token="t2"), E("a")]
        self.assertIsNone(nm.pick_key(es, [[0, 1, 2]]))

    def test_none_when_nothing_fits(self):
        es = [E("a"), E("a")]
        self.assertIsNone(nm.pick_key(es, [[0, 1]]))

    def test_one_key_for_all_groups(self):
        es = [E("a", token="1", id="9"), E("a", token="2", id="8"), E("b", id="7"), E("b", id="6")]
        self.assertEqual(nm.pick_key(es, [[0, 1], [2, 3]]), "id")  # token нет у второй группы


class MakePlan(unittest.TestCase):
    def test_no_conflicts_no_rule(self):
        p = nm.make_plan([E("a", token="1"), E("b", token="2")], norm=str.lower)
        self.assertEqual((p["groups"], p["lost"], p["key"], p["rule"], p["warnings"]), (0, 0, None, None, []))

    def test_conflict_with_key_renames_all_members(self):
        es = [E("a", token="t1"), E("a", token="t2"), E("a", token="t3"), E("b", token="t9")]
        p = nm.make_plan(es, norm=str.lower)
        self.assertEqual((p["groups"], p["lost"], p["key"]), (1, 2, "token"))
        self.assertEqual(sorted(p["values"]), ["t1", "t2", "t3"])  # включая первый, без постороннего t9
        self.assertIsNotNone(p["rule"])
        self.assertEqual(p["warnings"], [])

    def test_conflict_without_key_warns(self):
        p = nm.make_plan([E("a"), E("a"), E("a")], norm=str.lower)
        self.assertIsNone(p["key"])
        self.assertIsNone(p["rule"])
        self.assertEqual(p["warnings"], ["names_collide:2"])

    def test_windows_case_only_difference_does_not_resolve_collision(self):
        entries = [E("a", token="ABC", id="21"), E("a", token="abc", id="22")]
        self.assertEqual(nm.make_plan(entries)["key"], "id")

    def test_lost_counts_all_groups(self):
        p = nm.make_plan([E("a"), E("a"), E("b"), E("b"), E("b")], norm=str.lower)
        self.assertEqual((p["groups"], p["lost"]), (2, 3))
        self.assertEqual(p["warnings"], ["names_collide:3"])

    def test_order_independent(self):
        es = [E("a", token="t1"), E("a", token="t2"), E("b", token="t3")]
        p1 = nm.make_plan(es, norm=str.lower)
        p2 = nm.make_plan(list(reversed(es)), norm=str.lower)
        self.assertEqual((p1["key"], sorted(p1["values"]), p1["rule"]), (p2["key"], sorted(p2["values"]), p2["rule"]))

    def test_uses_norm(self):
        es = [E("A", token="1"), E("a", token="2")]
        self.assertEqual(nm.make_plan(es, norm=str.lower)["groups"], 1)
        self.assertEqual(nm.make_plan(es, norm=lambda s: s)["groups"], 0)


class BuildRule(unittest.TestCase):
    def test_condition_is_valid_expression(self):
        rule = nm.build_rule("token", ["b", "a"])
        (cond, fmt), = rule.items()
        self.assertTrue(eval(cond, {}, {"token": "a"}))
        self.assertFalse(eval(cond, {}, {"token": "z"}))
        self.assertEqual(fmt, "{filename}_{token}.{extension}")

    def test_quotes_and_backslashes(self):
        vals = ["a'b", 'c"d', "e\\f"]
        (cond, _), = nm.build_rule("token", vals).items()
        for v in vals:
            self.assertTrue(eval(cond, {}, {"token": v}), v)
        self.assertFalse(eval(cond, {}, {"token": "x"}))

    def test_deterministic_and_deduplicated(self):
        self.assertEqual(nm.build_rule("id", ["2", "1", "2"]), nm.build_rule("id", ["1", "2"]))

    def test_numeric_id_matches_its_text_in_the_probe(self):
        cond, = nm.build_rule("id", ["10", "20"])
        for value in (10, "10", 20, "20"):
            self.assertTrue(eval(cond, {}, {"id": value}))
        self.assertFalse(eval(cond, {}, {"id": 12}))
        with self.assertRaises(ValueError):
            nm.build_rule("unknown", ["1"])

    def test_default_entry_only_when_given(self):
        self.assertNotIn("", nm.build_rule("token", ["a"]))
        self.assertEqual(nm.build_rule("token", ["a"], default="{num}.{extension}")[""], "{num}.{extension}")

    def test_custom_format(self):
        (_, fmt), = nm.build_rule("md5", ["a"], fmt="{num}_{md5}.{extension}").items()
        self.assertEqual(fmt, "{num}_{md5}.{extension}")

    def test_rejects_absent_values(self):
        for bad in (None, "", "None"):
            with self.assertRaises(ValueError):
                nm.build_rule("token", ["a", bad])

    def test_rejects_empty_values_list(self):
        with self.assertRaises(ValueError):
            nm.build_rule("token", [])


class Settings(unittest.TestCase):
    def test_structure(self):
        rule = nm.build_rule("token", ["a"])
        self.assertEqual(nm.settings_json(rule), {"extractor": {"filename": rule}})

    def test_write_roundtrip_utf8(self):
        rule = nm.build_rule("token", ["ключ"])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.json")
            self.assertEqual(nm.write_settings(path, rule), path)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"extractor": {"filename": rule}})


class PlanCache(unittest.TestCase):
    PLAN = {"groups": 1, "lost": 2, "key": "token", "values": ["a", "b"], "rule": {"x": "y"}, "warnings": []}

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            nm.cache_put(d, "c:0123456789ab", self.PLAN, now=1000)
            self.assertEqual(nm.cache_get(d, "c:0123456789ab", now=1500), self.PLAN)

    def test_expired(self):
        with tempfile.TemporaryDirectory() as d:
            nm.cache_put(d, "k", self.PLAN, now=1000)
            self.assertIsNone(nm.cache_get(d, "k", now=1000 + 86400 + 1))
            self.assertEqual(nm.cache_get(d, "k", now=1000 + 86400 - 1), self.PLAN)

    def test_other_key_misses(self):
        with tempfile.TemporaryDirectory() as d:
            nm.cache_put(d, "k1", self.PLAN, now=1000)
            self.assertIsNone(nm.cache_get(d, "k2", now=1000))

    def test_missing_folder_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(nm.cache_get(os.path.join(d, "nope"), "k", now=1))
            nm.cache_put(d, "k", self.PLAN, now=1000)
            (name,) = os.listdir(d)
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write("{не json")
            self.assertIsNone(nm.cache_get(d, "k", now=1001))

    def test_unsafe_key_stays_inside_folder(self):
        with tempfile.TemporaryDirectory() as d:
            nm.cache_put(d, "..\\..\\evil/../x:y", self.PLAN, now=1)
            names = os.listdir(d)
            self.assertEqual(len(names), 1)
            self.assertTrue(os.path.isfile(os.path.join(d, names[0])))

    def test_put_removes_expired_files(self):
        with tempfile.TemporaryDirectory() as d:
            nm.cache_put(d, "old", self.PLAN, now=1000)
            nm.cache_put(d, "new", self.PLAN, now=1000 + 2 * 86400)
            self.assertEqual(len(os.listdir(d)), 1)
            self.assertIsNone(nm.cache_get(d, "old", now=1000))


if __name__ == "__main__":
    unittest.main()
