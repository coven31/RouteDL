"""Иконка RouteDL: несколько маршрутов сходятся в одну стрелку загрузки.

`python routedl_icon.py` сохраняет routedl.ico и routedl.png рядом со скриптом (для ярлыка и README).
"""
from pathlib import Path
import struct

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPen, QPixmap

# 16, 24 и 32 логических пикселя при масштабе панели задач 100–200 %, плюс Проводник.
ICON_SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 56, 64, 96, 128, 256)


def draw_icon(size=256):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 256
    g = QLinearGradient(0, 0, size * 0.7, size)
    g.setColorAt(0, QColor("#68BEFF"))
    g.setColorAt(0.5, QColor("#397DFA"))
    g.setColorAt(1, QColor("#214EC6"))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 52 * s, 52 * s)
    p.setPen(QPen(QColor("white"), max(1.5, 18 * s), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for a, b in [((66, 48), (128, 98)), ((190, 48), (128, 98)), ((128, 98), (128, 160)),
                 ((92, 126), (128, 162)), ((164, 126), (128, 162)),
                 ((64, 186), (64, 212)), ((64, 212), (192, 212)), ((192, 212), (192, 186))]:
        p.drawLine(QPointF(a[0] * s, a[1] * s), QPointF(b[0] * s, b[1] * s))
    p.end()
    return img


def application_icon():
    """Используем тот же набор размеров, что и у Windows EXE и ярлыков."""
    icon = QIcon(str(Path(__file__).with_name("routedl.ico")))
    if not icon.availableSizes():
        for size in ICON_SIZES:
            icon.addPixmap(QPixmap.fromImage(draw_icon(size)))
    return icon


def windows_icon():
    """Qt пишет по одному размеру ICO. Объединяем кадры без зависимости от Pillow."""
    entries, images = [], []
    offset = 6 + 16 * len(ICON_SIZES)
    for size in ICON_SIZES:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        fmt = "PNG" if size >= 96 else "ICO"
        if not draw_icon(size).save(buf, fmt):
            raise OSError(f"Cannot encode {size}px icon")
        image = bytes(buf.data())
        if fmt == "ICO":
            # Пропускаем заголовок и единственную запись каталога Qt.
            image = image[struct.unpack_from("<I", image, 18)[0]:]
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), offset))
        images.append(image)
        offset += len(image)
    return struct.pack("<HHH", 0, 1, len(entries)) + b"".join(entries + images)


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    (here / "routedl.ico").write_bytes(windows_icon())
    if not draw_icon().save(str(here / "routedl.png")):
        raise SystemExit("Cannot write routedl.png")
