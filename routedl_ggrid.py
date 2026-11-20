"""B1: геометрия сетки плиток галереи (чистая функция без Qt; тесты tests/test_ggrid.py).

Плитка 145-175 px: число столбцов растёт с шириной окна, ширина плитки подбирается так, чтобы ряд заполнял область."""
MIN_W, MAX_W, TILE_H = 145, 175, 34
PAD, CAP_H = 3, 30  # B2: отступ плитки в ячейке и высота строки подписи под миниатюрой
TILE_SIZES, DEFAULT_SIZE = ("s", "m", "l"), "s"  # B2.1: мелкие / средние / крупные плитки
_RANGES = {"s": (100, 125), "m": (MIN_W, MAX_W), "l": (220, 270)}


def tile_range(key):
    """(мин., макс. ширина) плитки для размера s / m / l; неизвестный ключ даёт размер по умолчанию."""
    return _RANGES.get(key if isinstance(key, str) else None, _RANGES[DEFAULT_SIZE])


def grid_metrics(avail, min_w=MIN_W, max_w=MAX_W):
    """(столбцов, ширина плитки) для доступной ширины avail в пикселях."""
    if isinstance(avail, bool) or not isinstance(avail, (int, float)) or avail <= 0:
        return 1, min_w  # область ещё не измерена
    avail = int(avail)
    if avail < min_w:
        return 1, avail  # окно уже минимальной плитки: лучше уже, чем обрезать
    cols = avail // min_w
    return cols, min(avail // cols, max_w)


def tile_h(w, thumbs=False):
    """Высота ячейки: компактная полоса B1 или миниатюра 4:3 (по ширине плитки без отступов) плюс строка подписи."""
    if not thumbs or isinstance(w, bool) or not isinstance(w, (int, float)) or w <= 0:
        return TILE_H
    return 2 * PAD + (int(w) - 2 * PAD) * 3 // 4 + CAP_H
