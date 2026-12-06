"""C2: чистая логика области активности и шапки галереи (без Qt; тесты tests/test_gact.py).

Область активности (очередь и ход загрузки) занимает место, только когда есть задания, загрузка или сообщение
статуса; очередь растёт до трёх строк; высота окна отдаётся галерее."""

QUEUE_MAX_ROWS = 3


def _count(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and x > 0 else 0


def queue_rows(n):
    """Сколько строк очереди видно: по числу заданий, не больше трёх (дальше внутренняя прокрутка)."""
    return min(_count(n), QUEUE_MAX_ROWS)


def queue_height(n, row_h, extra):
    """Высота списка очереди в пикселях: строки плюс рамка и отступы; пустая очередь высоты не имеет."""
    rows = queue_rows(n)
    return rows * row_h + extra if rows else 0


def activity_state(jobs, dl_active, status_idle):
    """Что показывать в области активности: очередь, полосу статуса, и всю карточку целиком."""
    queue = _count(jobs) > 0
    strip = bool(dl_active) or not status_idle
    return {"queue": queue, "strip": strip, "visible": queue or strip}


def stretch_plan(gallery, diag_open):
    """Веса растяжки главного столбца: (карточка содержимого, диагностика, пустая растяжка внизу)."""
    if gallery:
        return (3, 1, 0) if diag_open else (1, 0, 0)
    return (0, 1, 0) if diag_open else (0, 0, 1)


def gallery_title(total):
    """Заголовок галереи: «Галерея изображений · N файлов» с верным склонением; число неизвестно: пояснение."""
    n = _count(total)
    if not n:
        return "Галерея изображений (число файлов узнать не удалось)"
    if n % 10 == 1 and n % 100 != 11:
        word = "файл"
    elif 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        word = "файла"
    else:
        word = "файлов"
    return "Галерея изображений · %d %s" % (n, word)
