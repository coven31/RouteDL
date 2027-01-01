"""C1: шапка окна: знак и имя, бейдж маршрута с popover, кнопки темы и языка (тесты tests/test_ghead.py).

Состояние маршрута и тексты берутся из routedl_groute (чистая модель); здесь только Qt-представление."""
import math
import time

from PySide6.QtCore import QPoint, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import routedl_i18n as i18n
import routedl_theme as theme
from routedl_art import dot
from routedl_groute import (BTN, FIELD_H, LOGO, ROUTE_RE, START_SIZE, RouteInfo, badge_of, details_of,  # noqa: F401
                            title_of)
from routedl_i18n import L, tr


def theme_icon(dark, color):
    """Иконка перехода к другой теме: на тёмной теме солнце, на светлой луна (рисуется кистью, без файлов)."""
    px = QPixmap(48, 48)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(color)
    if dark:
        pen = QPen(c, 3.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(24, 24), 7, 7)
        for k in range(8):
            a = k * 0.7853981634
            dx, dy = math.cos(a), math.sin(a)
            p.drawLine(QPointF(24 + 12 * dx, 24 + 12 * dy), QPointF(24 + 17 * dx, 24 + 17 * dy))
    else:
        outer, cut = QPainterPath(), QPainterPath()
        outer.addEllipse(QPointF(24, 24), 12, 12)
        cut.addEllipse(QPointF(31, 18), 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPath(outer.subtracted(cut))
    p.end()
    px.setDevicePixelRatio(2)
    return QIcon(px)


class RoutePopover(QFrame):
    """Подробности маршрута: маршрут, причина выбора, стратегия. Закрывается кликом вне панели."""
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        self.title = QLabel()
        self.title.setObjectName("title")
        self.body = QLabel()
        self.body.setWordWrap(True)
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setMaximumWidth(380)
        lay.addWidget(self.title)
        lay.addWidget(self.body)

    def text(self):
        return self.body.text()

    def set_route(self, info):
        names = {"route": L("Маршрут", "Route"), "reason": L("Причина", "Reason"),
                 "strategy": L("Стратегия", "Strategy")}
        rows = ["%s: %s" % (names[k], v if k == "strategy" else tr(v)) for k, v in details_of(info)]
        if info.kind == "idle":
            rows.append(L("Маршрут подбирается при первой загрузке.", "The route is chosen on the first download."))
        self.title.setText(L("Подробности маршрута", "Route details"))
        self.body.setText("\n".join(rows))
        self.adjustSize()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.closed.emit()


class HeaderBar(QWidget):
    """Шапка: знак и имя слева; бейдж маршрута, тема и язык справа."""
    theme_clicked = Signal()
    lang_clicked = Signal()

    def __init__(self, logo=None, parent=None):
        super().__init__(parent)
        self._dark = True
        self._route = RouteInfo()
        self._closed_at = 0.0
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.logo = QLabel()
        self.logo.setFixedSize(LOGO, LOGO)
        if logo is not None:
            mark = logo.scaled(LOGO * 2, LOGO * 2, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            mark.setDevicePixelRatio(2)
            self.logo.setPixmap(mark)
        self.name = QLabel("RouteDL")
        self.name.setObjectName("h1")
        self.badge = QPushButton()
        self.badge.setObjectName("badge")
        self.badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.badge.setFixedHeight(30)
        self.badge.setIconSize(QSize(12, 12))
        self.badge.clicked.connect(self.toggle_popover)
        self.theme_btn = QPushButton()
        self.lang_btn = QPushButton()
        for b in (self.theme_btn, self.lang_btn):
            b.setObjectName("iconbtn")
            b.setFixedSize(BTN, BTN)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.setIconSize(QSize(20, 20))
        self.theme_btn.clicked.connect(self.theme_clicked)
        self.lang_btn.clicked.connect(self.lang_clicked)
        self.popover = RoutePopover(self)
        self.popover.closed.connect(self._on_closed)
        lay.addWidget(self.logo)
        lay.addWidget(self.name)
        lay.addStretch(1)
        lay.addWidget(self.badge)
        line = QFrame()
        line.setObjectName("divider")
        line.setFixedSize(1, 21)
        lay.addSpacing(3)
        lay.addWidget(line)
        lay.addSpacing(3)
        lay.addWidget(self.theme_btn)
        lay.addWidget(self.lang_btn)
        self.set_theme(True)
        self.set_route(self._route)
        self.retranslate()

    # ---------- состояние ----------
    def set_route(self, info):
        self._route = info
        text, color = badge_of(info.kind)
        t = theme.tokens(self._dark)
        role = {"direct": "ok", "dpi": "accent_text", "checking": "accent_text",
                "error": "err", "nodes": "warn"}.get(info.kind, "text2")
        ink = t[role]
        self.badge.setIcon(dot(ink))
        self.badge.setText(tr(text))
        self.badge.setStyleSheet(
            "QPushButton { background:%s; color:%s; border:1px solid %s; border-radius:15px; padding:0 12px;"
            " font-size:9.75pt; } QPushButton:hover, QPushButton:focus { border-color:%s; }"
            % (t["surface"], ink, t["border"], color))
        self.badge.setToolTip(L("Нажмите, чтобы увидеть подробности маршрута", "Click for route details"))
        self.badge.setAccessibleName(L("Маршрут: ", "Route: ") + self.badge.text())
        self.popover.set_route(info)

    def set_theme(self, dark):
        self._dark = bool(dark)
        color = theme.tokens(dark)["text2"]
        self.theme_btn.setIcon(theme_icon(self._dark, color))
        self.theme_btn.setToolTip(L("Светлая тема", "Light theme") if self._dark else L("Тёмная тема", "Dark theme"))
        self.theme_btn.setAccessibleName(self.theme_btn.toolTip())

    def retranslate(self):
        en = i18n.LANG == "en"
        self.lang_btn.setText("RU" if en else "EN")
        self.lang_btn.setToolTip(L("Переключить на English", "Switch to Russian"))
        self.lang_btn.setAccessibleName(self.lang_btn.toolTip())
        self.set_theme(self._dark)
        self.set_route(self._route)

    # ---------- popover ----------
    def _on_closed(self):
        self._closed_at = time.monotonic()

    def toggle_popover(self):
        if self.popover.isVisible():
            self.popover.hide()
            return
        if time.monotonic() - self._closed_at < 0.25:  # клик по бейджу закрыл popover: заново не открываем
            return
        self.popover.set_route(self._route)
        pos = self.badge.mapToGlobal(QPoint(self.badge.width() - self.popover.sizeHint().width(), self.badge.height() + 6))
        screen = self.badge.screen().availableGeometry()
        x = max(screen.left(), min(pos.x(), screen.right() - self.popover.width()))
        if pos.y() + self.popover.height() > screen.bottom():
            pos = self.badge.mapToGlobal(QPoint(0, -self.popover.height() - 6))
        self.popover.move(x, max(screen.top(), pos.y()))
        self.popover.show()
