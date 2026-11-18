"""B1: плитки галереи. TileDelegate рисует рамку, галочку и подпись (виджета на элемент нет), GalList перестраивает сетку.

Состояние плитки берётся из Qt.CheckStateRole элемента (его выставляет окно по модели routedl_gsel);
клики обрабатывает окно (itemClicked). Цвета берутся из палитры: Highlight (акцент темы) и Text."""
from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QListView, QListWidget, QStyle, QStyledItemDelegate

import routedl_ggrid as gg

PAD = 3   # отступ видимой плитки внутри ячейки сетки
BOX = 16  # размер индикатора выбора


def is_checked(index):
    v = index.data(Qt.ItemDataRole.CheckStateRole)
    return int(getattr(v, "value", v) or 0) == 2


class TileDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self._view = view

    def sizeHint(self, option, index):
        return self._view.gridSize()

    def paint(self, p, option, index):
        pal = option.palette
        accent, text = QColor(pal.color(pal.ColorRole.Highlight)), QColor(pal.color(pal.ColorRole.Text))
        on = is_checked(index)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        r = option.rect.adjusted(PAD, PAD, -PAD, -PAD)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if on:
            fill = QColor(accent)
            fill.setAlpha(40)
            pen = QPen(accent, 2)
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
    """Сетка плиток без горизонтальной прокрутки; ширина плитки и число столбцов следуют за шириной окна."""
    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWrapping(True)
        self.setUniformItemSizes(False)  # размер даёт делегат по текущей сетке
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSpacing(0)
        self.setGridSize(QSize(gg.MIN_W, gg.TILE_H))
        self.setItemDelegate(TileDelegate(self))

    def avail_width(self):
        bar = self.verticalScrollBar()
        sbw = bar.sizeHint().width()
        return self.viewport().width() - (0 if bar.isVisible() else sbw) - 1  # место под полосу резервируется всегда

    def relayout(self):
        _cols, w = gg.grid_metrics(self.avail_width())
        size = QSize(w, gg.TILE_H)
        if size != self.gridSize():
            self.setGridSize(size)
            self.viewport().update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()

    def showEvent(self, e):
        super().showEvent(e)
        self.relayout()
