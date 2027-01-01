"""B1: плитки галереи. TileDelegate рисует рамку, галочку и подпись (виджета на элемент нет), GalList перестраивает сетку.

Состояние плитки берётся из Qt.CheckStateRole элемента (его выставляет окно по модели routedl_gsel);
клики обрабатывает окно (itemClicked). Цвета берутся из палитры: Highlight (акцент темы) и Text."""
from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QListView, QListWidget, QStyle, QStyledItemDelegate

import routedl_ggrid as gg
import routedl_gthumb as gt

PAD = 3   # отступ видимой плитки внутри ячейки сетки
BOX = 16  # размер индикатора выбора
THUMB_ROLE = int(getattr(Qt.ItemDataRole.UserRole, "value", Qt.ItemDataRole.UserRole)) + 1  # миниатюра плитки (QPixmap): её кладёт ThumbManager


def is_checked(index):
    v = index.data(Qt.ItemDataRole.CheckStateRole)
    return int(getattr(v, "value", v) or 0) == 2


class TileDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self._view = view

    def sizeHint(self, option, index):
        return self._view.gridSize()

    def paint_thumb(self, p, option, index):
        """B2: плитка с миниатюрой 4:3 (обрезка по центру), галочка слева сверху на тёмной подложке, подпись под картинкой.
        Нет картинки: нейтральная заглушка. Исключённая плитка приглушена. Рамки B1 сохраняются."""
        pal = option.palette
        accent, text = QColor(pal.color(pal.ColorRole.Highlight)), QColor(pal.color(pal.ColorRole.Text))
        on = is_checked(index)
        hover = bool(option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_HasFocus))
        r = option.rect.adjusted(PAD, PAD, -PAD, -PAD)
        area = QRect(r.left(), r.top(), r.width(), r.width() * 3 // 4)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if on:
            fill = QColor(accent)
            fill.setAlpha(40)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 6, 6)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(area), 6, 6)
        p.setClipPath(clip)
        pm = index.data(THUMB_ROLE)
        if isinstance(pm, QPixmap) and not pm.isNull():
            sx, sy, sw, sh = gt.cover_rect(pm.width(), pm.height(), area.width(), area.height())
            p.drawPixmap(area, pm, QRect(sx, sy, sw, sh))
        else:
            ph = QColor(text)
            ph.setAlpha(24)
            p.fillRect(area, ph)
        if not on:
            veil = QColor(pal.color(pal.ColorRole.Window))
            veil.setAlpha(120)
            p.fillRect(area, veil)
        p.setClipping(False)
        if on:
            pen = QPen(accent, 3 if hover else 2)
        else:
            edge = QColor(text)
            edge.setAlpha(110 if hover else 60)
            pen = QPen(edge, 1)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 6, 6)
        box = QRect(area.left() + 8, area.top() + 8, BOX, BOX)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 140))
        p.drawRoundedRect(QRectF(box.adjusted(-3, -3, 3, 3)), 6, 6)
        if on:
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(box), 4, 4)
            p.setPen(QPen(QColor("#FFFFFF"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x, y = box.left(), box.top()
            p.drawLine(x + 4, y + 8, x + 7, y + 11)
            p.drawLine(x + 7, y + 11, x + 12, y + 5)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 210), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(box).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        ink = QColor(text)
        if not on:
            ink.setAlpha(130)
        cap = QRect(r.left() + 6, r.top() + area.height(), r.width() - 12, r.height() - area.height())
        caption = option.fontMetrics.elidedText(str(index.data(Qt.ItemDataRole.DisplayRole) or ""),
                                                Qt.TextElideMode.ElideMiddle, cap.width())
        p.setPen(ink)
        p.drawText(cap, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), caption)
        p.restore()

    def paint(self, p, option, index):
        if getattr(self._view, "thumbs_on", False):
            return self.paint_thumb(p, option, index)
        pal = option.palette
        accent, text = QColor(pal.color(pal.ColorRole.Highlight)), QColor(pal.color(pal.ColorRole.Text))
        on = is_checked(index)
        hover = bool(option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_HasFocus))
        r = option.rect.adjusted(PAD, PAD, -PAD, -PAD)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if on:
            fill = QColor(accent)
            fill.setAlpha(40)
            pen = QPen(accent, 3 if hover else 2)
        else:
            fill = QColor(0, 0, 0, 0)
            edge = QColor(text)
            edge.setAlpha(110 if hover else 60)
            pen = QPen(edge, 1)
        p.setPen(pen)
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), 6, 6)
        box = QRect(r.left() + 8, r.top() + (r.height() - BOX) // 2, BOX, BOX)
        if on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(box), 4, 4)
            p.setPen(QPen(QColor("#FFFFFF"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x, y = box.left(), box.top()
            p.drawLine(x + 4, y + 8, x + 7, y + 11)
            p.drawLine(x + 7, y + 11, x + 12, y + 5)
        else:
            edge = QColor(text)
            edge.setAlpha(110)
            p.setPen(QPen(edge, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(box).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        ink = QColor(text)
        if not on:
            ink.setAlpha(130)  # исключённая плитка приглушена, текст не зачёркнут
        x0 = box.right() + 8
        w = max(0, r.right() - 8 - x0)
        caption = option.fontMetrics.elidedText(str(index.data(Qt.ItemDataRole.DisplayRole) or ""),
                                                Qt.TextElideMode.ElideMiddle, w)
        p.setPen(ink)
        p.drawText(QRect(x0, r.top(), w, r.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), caption)
        p.restore()


class GalList(QListWidget):
    """Сетка плиток без горизонтальной прокрутки; ширина плитки и число столбцов следуют за шириной окна.
    B2: режим thumbs_on (set_thumbs) рисует миниатюры 4:3; view_changed сообщает о прокрутке, ресайзе и показе."""
    view_changed = Signal()
    thumbs_toggled = Signal(bool)  # B2.1: режим миниатюр включён / выключен (показ селектора размера)
    thumbs_on = False
    size_key = gg.DEFAULT_SIZE

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWrapping(True)
        self.setUniformItemSizes(False)  # размер даёт делегат по текущей сетке
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSpacing(0)
        self.setGridSize(QSize(gg.MIN_W, gg.TILE_H))
        self.setItemDelegate(TileDelegate(self))
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(24)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self.view_changed.emit())

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem() is not None:
            if not event.isAutoRepeat():
                self.itemClicked.emit(self.currentItem())
            event.accept()
            return
        super().keyPressEvent(event)

    def sizeHint(self):
        # QScrollArea учитывает рекомендуемую высоту даже при наличии свободной
        # прокрутки внутри списка. Лишнее место основная раскладка отдаст галерее.
        return QSize(super().sizeHint().width(), self.minimumHeight())

    def avail_width(self):
        bar = self.verticalScrollBar()
        sbw = bar.sizeHint().width()
        return self.viewport().width() - (0 if bar.isVisible() else sbw) - 1  # место под полосу резервируется всегда

    def relayout(self):
        lo, hi = gg.tile_range(self.size_key if self.thumbs_on else "m")  # компактные полосы B1 держат ширину под имя файла
        _cols, w = gg.grid_metrics(self.avail_width(), lo, hi)
        size = QSize(w, gg.tile_h(w, self.thumbs_on))
        if size != self.gridSize():
            self.setGridSize(size)
            self.viewport().update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()
        self.view_changed.emit()

    def showEvent(self, e):
        super().showEvent(e)
        self.relayout()
        self.view_changed.emit()

    def set_thumbs(self, on):
        """Режим миниатюр: высота ячейки по tile_h, плитки рисует paint_thumb."""
        on = bool(on)
        if on != self.thumbs_on:
            self.thumbs_on = on
            self.relayout()
            self.viewport().update()
            self.thumbs_toggled.emit(on)

    def set_tile_size(self, key):
        """B2.1: размер плиток s / m / l; неизвестный ключ игнорируется."""
        if key not in gg.TILE_SIZES or key == self.size_key:
            return
        self.size_key = key
        self.relayout()
        self.viewport().update()
        self.view_changed.emit()

    def visible_info(self):
        """(прокрутка px, высота области, высота ряда, столбцов) для routedl_gthumb.visible_range."""
        gs = self.gridSize()
        return (self.verticalScrollBar().value(), self.viewport().height(), gs.height(),
                max(1, self.viewport().width() // max(1, gs.width())))
