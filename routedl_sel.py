"""Выбор файлов галереи: номера вида «1-3,5» (без Qt, тестируется отдельно). Индекс = позиция в списке, который вернул --info."""
import re

_VALID = re.compile(r"^\d+(-\d+)?(,\d+(-\d+)?)*$")


def valid_select(s):
    """True для «1-3,5»: номера с единицы, в диапазоне начало не больше конца."""
    if not _VALID.match(s or ""):
        return False
    for part in s.split(","):
        a, _, b = part.partition("-")
        if int(a) < 1 or (b and int(b) < int(a)):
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
    out = set()
    for part in s.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return sorted(out)
