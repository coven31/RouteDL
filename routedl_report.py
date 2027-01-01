"""Формат отчёта для публикации. Выводим только известные поля и значения."""
import hashlib
import re

ROUTES = ("direct", "dpi", "proxy")


def _seconds(value):
    return type(value) in (int, float) and 0 <= value <= 10 ** 9


def valid_record(row):
    return (isinstance(row.get("domain"), str) and bool(row["domain"])
            and isinstance(row.get("trace"), list) and isinstance(row.get("ok"), bool)
            and type(row.get("rc")) is int and _seconds(row.get("sec"))
            and isinstance(row.get("time"), str)
            and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", row["time"]) is not None)


def format_record(row, salt, strategies):
    domain = row["domain"]
    if salt:
        key = (salt + domain).encode("utf-8", "replace")
        domain = "site-" + hashlib.sha256(key).hexdigest()[:8]
    steps = []
    for step in row["trace"]:
        if not isinstance(step, dict) or step.get("rung") not in ROUTES or not _seconds(step.get("sec")):
            continue
        status = step.get("status")
        text = f'{step["rung"]}:' + (status if status in ("ran", "skip") else "?")
        if step.get("strategy") in strategies:
            text += f'[{step["strategy"]}]'
        if isinstance(step.get("cc"), str) and re.fullmatch("[A-Z]{2}", step["cc"]):
            text += "/" + step["cc"]
        if step.get("err") in ("net", "http", "disk", "other"):
            text += "!" + step["err"]
        steps.append(f'{text}({step["sec"]}с)')
    start = row["start"] if row.get("start") in ROUTES else "direct"
    result = "OK" if row["ok"] else f'СБОЙ rc={row["rc"]}'
    prefix = "" if salt else f'{row["time"]} | '
    return f'{prefix}{domain} | {result} | {row["sec"]} с | старт: {start} | ' + " → ".join(steps)
