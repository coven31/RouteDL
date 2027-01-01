"""Выбор файлов галереи: номера вида «1-3,5» (без Qt, тестируется отдельно). Индекс = позиция в списке, который вернул --info."""
import re

MAX_ITEMS = 1000  # больший список --info отдаёт только в режиме «вся галерея»
_VALID = re.compile(r"[0-9]{1,4}(?:-[0-9]{1,4})?(?:,[0-9]{1,4}(?:-[0-9]{1,4})?)*")


def valid_select(s):
    """True для «1-3,5»: номера с единицы, в диапазоне начало не больше конца."""
    if not isinstance(s, str) or len(s) > MAX_ITEMS * 10 or not _VALID.fullmatch(s):
        return False
    for part in s.split(","):
        a, _, b = part.partition("-")
        if not 1 <= int(a) <= int(b or a) <= MAX_ITEMS:
            return False
    return True


def compress_ranges(indices):
    """{1,2,3,5} -> «1-3,5». Нули и дубликаты отбрасываются."""
    nums = sorted({int(i) for i in indices if int(i) > 0})
    out, start, prev = [], None, None
    for n in nums + [None]:
        if start is not None and (n is None or n != prev + 1):
            out.append(str(start) if prev == start else f"{start}-{prev}")
            start = None
        if n is not None and start is None:
            start = n
        prev = n
    return ",".join(out)


def expand_select(s):
    """«1-3,5» -> [1, 2, 3, 5]: номера по возрастанию, без повторов."""
    if not valid_select(s):
        raise ValueError("invalid gallery selection")
    out = set()
    for part in s.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return sorted(out)
