"""B1: геометрия сетки плиток галереи (чистая функция без Qt; тесты tests/test_ggrid.py).

Плитка 145-175 px: число столбцов растёт с шириной окна, ширина плитки подбирается так, чтобы ряд заполнял область."""
MIN_W, MAX_W, TILE_H = 145, 175, 34


def grid_metrics(avail, min_w=MIN_W, max_w=MAX_W):
    """(столбцов, ширина плитки) для доступной ширины avail в пикселях."""
    if isinstance(avail, bool) or not isinstance(avail, (int, float)) or avail <= 0:
        return 1, min_w  # область ещё не измерена
    avail = int(avail)
    if avail < min_w:
        return 1, avail  # окно уже минимальной плитки: лучше уже, чем обрезать
    cols = avail // min_w
    return cols, min(avail // cols, max_w)
