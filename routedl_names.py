"""P2: уникальные имена файлов галереи (чистые функции, без сети и Qt; тесты tests/test_names.py).

Идея: холостой проход gallery-dl даёт итоговый путь и ключи каждого элемента. Элементы с одинаковым путём (сравнение по правилам
Windows) образуют группу. Для группы берётся ключ (token, id, hash, md5): непустой, уникальный внутри каждой группы, есть у всех
членов. Правило extractor.filename переименовывает ВСЕХ членов групп; остальные элементы остаются с обычными именами."""
import hashlib
import json
import math
import os
import re
import time

from routedl_storage import load_json, save_json

KEYS = ("token", "id", "hash", "md5")
PROBE_EVENT = "after:A|{_path}|{token}|{id}|{hash}|{md5}"
TTL = 86400


def _ok(v):
    return isinstance(v, str) and v.strip() not in ("", "None")


def parse_probe(text):
    """Строки «A|путь|token|id|hash|md5» -> [{"path", "keys"}]. Пустое и «None» значит «ключа нет»; прочие строки игнорируются."""
    out = []
    for line in text.splitlines():
        tag, sep, rest = line.partition("|")
        if tag != "A" or not sep:
            continue
        parts = rest.rsplit("|", len(KEYS))
        if len(parts) != len(KEYS) + 1:
            continue
        out.append({"path": parts[0], "keys": {k: (v if _ok(v) else None) for k, v in zip(KEYS, parts[1:])}})
    return out


def find_groups(entries, norm=os.path.normcase):
    """Группы индексов с одинаковым итоговым путём (только размером от 2), в порядке первого элемента."""
    by = {}
    for i, e in enumerate(entries):
        if e["path"]:
            by.setdefault(norm(e["path"]), []).append(i)
    return [g for g in by.values() if len(g) >= 2]


def pick_key(entries, groups, order=KEYS):
    """Первый ключ, который у всех членов всех групп непустой и уникален внутри группы; иначе None."""
    if not groups:
        return None
    for k in order:
        good = True
        for g in groups:
            vals = [entries[i]["keys"].get(k) for i in g]
            # В Windows имена с разным регистром обычно указывают на один файл.
            if not all(_ok(v) for v in vals) or len({v.casefold() for v in vals}) != len(vals):
                good = False
                break
        if good:
            return k
    return None


def build_rule(key, values, fmt=None, default=None):
    """Словарь для extractor.filename: {условие по значениям ключа: формат}. Запись «» (формат по умолчанию) только если default задан."""
    if key not in KEYS:
        raise ValueError("неизвестный ключ для имени файла")
    if not values or not all(_ok(v) for v in values):
        raise ValueError("значения ключа должны быть непустыми")
    uniq = sorted(set(values))
    # --print-to-file выдаёт строки, а в момент загрузки тот же id бывает числом.
    # Константное множество позволяет проверять принадлежность без перебора всех имён.
    cond = f"str({key}) in {{{', '.join(repr(v) for v in uniq)}}}"
    rule = {cond: fmt or "{filename}_{%s}.{extension}" % key}
    if default is not None:
        rule[""] = default
    return rule


def make_plan(entries, norm=os.path.normcase, order=KEYS):
    """План имён по ВСЕЙ галерее (не по выбору): groups, lost (сколько файлов потерялось бы), key, values, rule, warnings."""
    groups = find_groups(entries, norm)
    plan = {"groups": len(groups), "lost": sum(len(g) - 1 for g in groups), "key": None, "values": [],
            "rule": None, "warnings": []}
    if not groups:
        return plan
    key = pick_key(entries, groups, order)
    if key is None:
        plan["warnings"] = [f"names_collide:{plan['lost']}"]
        return plan
    plan["key"] = key
    plan["values"] = sorted({entries[i]["keys"][key] for g in groups for i in g})
    plan["rule"] = build_rule(key, plan["values"])
    return plan


def settings_json(rule):
    return {"extractor": {"filename": rule}}


def valid_plan(plan):
    """В настройках загрузчика допустимы только правила, которые строим сами."""
    if (not isinstance(plan, dict) or not {"key", "values", "rule", "warnings"} <= plan.keys()
            or not all(type(plan.get(k)) is int and plan[k] >= 0 for k in ("groups", "lost"))):
        return False
    key, values = plan.get("key"), plan.get("values")
    if key is None:
        return (values == [] and plan.get("rule") is None
                and plan.get("warnings") == ([f"names_collide:{plan['lost']}"] if plan["lost"] else []))
    return (key in KEYS and isinstance(values, list) and bool(values) and all(_ok(v) for v in values)
            and plan.get("warnings") == [] and plan.get("rule") == build_rule(key, values))


def write_settings(path, rule):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings_json(rule), f, ensure_ascii=False)
    return path


def _cache_path(folder, key):
    return os.path.join(folder, hashlib.sha1(key.encode("utf-8")).hexdigest()[:16] + ".json")


def _read(path):
    d = load_json(path, {})
    stamp = d.get("ts")
    if (type(stamp) is int or type(stamp) is float and math.isfinite(stamp)) and isinstance(d.get("plan"), dict):
        return d
    return None


def cache_get(folder, key, now=None, ttl=TTL):
    d = _read(_cache_path(folder, key))
    now = time.time() if now is None else now
    return d["plan"] if d and now - ttl <= d["ts"] <= now else None


def cache_put(folder, key, plan, now=None, ttl=TTL):
    """Удаляем старые планы по времени записи, без открытия и разбора всего кэша."""
    stamp = time.time() if now is None else now
    os.makedirs(folder, exist_ok=True)
    with os.scandir(folder) as entries:
        for entry in entries:
            if not re.fullmatch(r"[a-f0-9]{16}\.json", entry.name):
                continue
            try:
                if entry.is_file(follow_symlinks=False) and entry.stat(follow_symlinks=False).st_mtime < stamp - ttl:
                    os.remove(entry.path)
            except OSError:
                continue
    path = _cache_path(folder, key)
    if not save_json(path, {"ts": stamp, "plan": plan}):
        raise OSError("не удалось сохранить план имён")
    if now is not None:
        os.utime(path, (stamp, stamp))
