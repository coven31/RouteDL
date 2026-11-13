"""P2: уникальные имена файлов галереи (чистые функции, без сети и Qt; тесты tests/test_names.py).

Идея: холостой проход gallery-dl даёт итоговый путь и ключи каждого элемента. Элементы с одинаковым путём (сравнение по правилам
Windows) образуют группу. Для группы берётся ключ (token, id, hash, md5): непустой, уникальный внутри каждой группы, есть у всех
членов. Правило extractor.filename переименовывает ВСЕХ членов групп; остальные элементы остаются с обычными именами."""
import hashlib
import json
import os
import time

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
            if not all(_ok(v) for v in vals) or len(set(vals)) != len(vals):
                good = False
                break
        if good:
            return k
    return None


def build_rule(key, values, fmt=None, default=None):
    """Словарь для extractor.filename: {условие по значениям ключа: формат}. Запись «» (формат по умолчанию) только если default задан."""
    if not values or not all(_ok(v) for v in values):
        raise ValueError("значения ключа должны быть непустыми")
    uniq = sorted(set(values))
    cond = f"{key} in ({', '.join(repr(v) for v in uniq)},)"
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


def write_settings(path, rule):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(settings_json(rule), f, ensure_ascii=False)
    return path


def _cache_path(folder, key):
    return os.path.join(folder, hashlib.sha1(key.encode("utf-8")).hexdigest()[:16] + ".json")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("ts"), (int, float)) and isinstance(d.get("plan"), dict) else None
    except (OSError, ValueError):
        return None


def cache_get(folder, key, now=None, ttl=TTL):
    d = _read(_cache_path(folder, key))
    now = time.time() if now is None else now
    return d["plan"] if d and now - d["ts"] <= ttl else None


def cache_put(folder, key, plan, now=None, ttl=TTL):
    """Пишет план; заодно удаляет просроченные и битые файлы кэша."""
    now = time.time() if now is None else now
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        p = os.path.join(folder, name)
        if name.endswith(".json"):
            d = _read(p)
            if d is None or now - d["ts"] > ttl:
                try:
                    os.remove(p)
                except OSError:
                    pass
    path = _cache_path(folder, key)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"ts": now, "plan": plan}, f, ensure_ascii=False)
    os.replace(tmp, path)
