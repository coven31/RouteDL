"""Небольшие Qt-компоненты для окна загрузки и истории."""
from html import escape
from urllib.parse import urlsplit

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
    QSizePolicy, QStyle, QStyleOptionButton, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from routedl_art import artwork, icon
from routedl_gurl import display_url, redact_links
from routedl_i18n import L, tr_title
import routedl_theme as theme


def colors(widget):
    return theme.tokens(widget.palette().window().color().lightness() < 128)


def plain_tip(text):
    """Qt сам распознаёт HTML в подсказках. Названия с сайта показываем как текст."""
    if "<" in text:
        return "<qt>" + escape(text).replace("\n", "<br>") + "</qt>"
    return text


class LinkEdit(QLineEdit):
    paste_requested = Signal()

    def keyPressEvent(self, event):
        # У поля ввода Ctrl+V имеет приоритет над QShortcut окна.
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ChoiceBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        icon("down", colors(self)["text2"]).paint(p, self.width() - 24, (self.height() - 16) // 2, 16, 16)
        p.end()


class CheckBox(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            opts = QStyleOptionButton()
            self.initStyleOption(opts)
            box = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opts, self)
            p = QPainter(self)
            icon("check", "#FFFFFF").paint(p, box.adjusted(1, 1, -1, -1))
            p.end()


class PathLabel(QLabel):
    """Длинный путь не задаёт минимальную ширину окна."""

    def __init__(self):
        super().__init__()
        self.path = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setObjectName("sub")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def set_path(self, path):
        self.path = path
        self.setToolTip(path)
        self.setAccessibleName(path)
        self._elide()

    def _elide(self):
        self.setText(self.fontMetrics().elidedText(self.path, Qt.TextElideMode.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()


class DropArea(QFrame):
    """Подсказка в пустом окне. Само окно принимает ссылку над любой панелью."""

    def __init__(self):
        super().__init__()
        self.highlighted = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 14, 12, 14)
        lay.setSpacing(6)
        lay.addStretch()
        self.art = QLabel()
        self.art.setPixmap(artwork())
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.art.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.art.setMaximumHeight(160)
        self.art.setMinimumHeight(0)
        lay.addWidget(self.art, 3)
        self.title = QLabel()
        self.title.setObjectName("heading")
        lay.addWidget(self.title, 0, Qt.AlignmentFlag.AlignHCenter)
        hint = QHBoxLayout()
        hint.addStretch()
        self.subtitle = QLabel()
        self.subtitle.setObjectName("secondary")
        hint.addWidget(self.subtitle)
        for key in ("Ctrl", "+", "V"):
            label = QLabel(key)
            label.setObjectName("key" if key != "+" else "secondary")
            hint.addWidget(label)
        hint.addStretch()
        lay.addLayout(hint)
        lay.addSpacing(12)
        lay.addStretch()
        self.setMinimumHeight(104)
        self.retranslate()

    def retranslate(self):
        self.title.setText(L("Перетащите ссылку сюда", "Drop a link here"))
        self.subtitle.setText(L("или вставьте её с помощью", "or paste it using"))

    def highlight(self, on):
        self.highlighted = on
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.art.setVisible(self.height() >= 230)
        if self.height() >= 230:
            height = min(160, self.height() - 112)
            self.art.setMaximumHeight(height)
            self.art.setPixmap(artwork().scaledToHeight(height * 2, Qt.TransformationMode.SmoothTransformation))

    def paintEvent(self, event):
        t = colors(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(t["accent_text" if self.highlighted else "edge"]), 1.4)
        pen.setDashPattern([4, 4])
        painter.setPen(pen)
        painter.setBrush(QColor(t["accent_soft" if self.highlighted else "soft"]))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)
        painter.end()


class FormatSwitch(QWidget):
    """Два видимых варианта, с клавиатурным переключением в группе кнопок."""
    currentIndexChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.group = QButtonGroup(self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        for i in range(2):
            btn = QPushButton()
            btn.setObjectName("format")
            btn.setIconSize(QSize(22, 16))
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(btn, i)
            lay.addWidget(btn)
        self.group.button(0).setChecked(True)
        self.group.idToggled.connect(self._toggled)
        self.retranslate()

    def _toggled(self, index, checked):
        if checked:
            self.retranslate()
            self.currentIndexChanged.emit(index)

    def currentIndex(self):
        return self.group.checkedId()

    def setCurrentIndex(self, i):
        self.group.button(i).setChecked(True)

    def retranslate(self):
        for i, (name, label) in enumerate((("video", L("Видео", "Video")), ("audio", L("Аудио", "Audio")))):
            btn = self.group.button(i)
            btn.setIcon(icon(name, "#FFFFFF" if btn.isChecked() else colors(self)["text2"]))
            btn.setText(label)


def _state(state):
    return {
        "wait": (L("В очереди", "Queued"), "text2"),
        "run": (L("Загрузка", "Downloading"), "accent_text"),
        "restored": (L("Восстановлено", "Restored"), "warn"),
        "ok": (L("Готово", "Done"), "ok"),
        "fail": (L("Ошибка", "Failed"), "err"),
        "cancel": (L("Отменено", "Cancelled"), "text2"),
    }.get(state, ("", "text2"))


def media_row(record, progress=""):
    """Одна модель строки для истории и очереди. Ссылку целиком показывать не нужно."""
    kind = record.get("sub", "video")
    title = record.get("title") or ""
    url = record.get("url") or ""
    name = display_url(url) if title in ("", url) else redact_links(tr_title(title))
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        host = ""
    meta = [record.get("time"), host.removeprefix("www.")]
    args = record.get("args")
    if not isinstance(args, list):
        args = []
    for key in ("--quality", "--audio"):
        if key in args[:-1]:
            val = args[args.index(key) + 1]
            if not isinstance(val, str):
                continue
            meta.append(L("Исходный формат", "Source") if val == "best" else
                        val + "p" if key == "--quality" else val.upper())
    state, color = _state(record["state"])
    return {"title": " ".join(name.split()), "detail": "  ·  ".join(x for x in meta if x),
            "kind": kind, "status": progress or state, "color": color}


def set_media_item(item, data):
    if item.data(Qt.ItemDataRole.UserRole) == data:
        return
    item.setData(Qt.ItemDataRole.UserRole, data)
    item.setText(data["title"])
    description = " · ".join(filter(None, (data["title"], data["detail"], data["status"])))
    item.setData(Qt.ItemDataRole.AccessibleTextRole, description)
    item.setToolTip(plain_tip(description))


class MediaDelegate(QStyledItemDelegate):
    """Рисуем только видимые строки, без QWidget на каждое задание."""

    def sizeHint(self, option, index):
        return QSize(120, max(50, option.fontMetrics.height() * 2 + 12))

    def paint(self, painter, option, index):
        data = index.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = colors(self.parent())
        rect = option.rect.adjusted(0, 1, 0, -1)
        selected = option.state & QStyle.StateFlag.State_Selected
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            painter.setBrush(QColor(t["accent_soft" if selected else "raised"]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 8, 8)
        kind = data["kind"]
        color = t[{"gallery": "ok", "audio": "violet"}.get(kind, "accent_text")]
        fill = QColor(color)
        fill.setAlpha(31)
        box = QRect(rect.left() + 8, rect.center().y() - 16, 34, 34)
        painter.setBrush(fill)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(box, 9, 9)
        icon(kind, color).paint(painter, box.adjusted(7, 7, -7, -7))
        font = QFont(option.font)
        font.setPointSizeF(max(9.0, theme.UI_PT - 1))
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(t[data["color"]]))
        status = data["status"]
        width = painter.fontMetrics().horizontalAdvance(status)
        right = rect.right() - 12
        painter.drawText(QRect(right - width, rect.top(), width + 1, rect.height()),
                         Qt.AlignmentFlag.AlignVCenter, status)
        x = box.right() + 12
        title_width = max(0, right - width - x - 16)
        detail = data["detail"]
        font.setPointSizeF(theme.UI_PT)
        painter.setFont(font)
        painter.setPen(QColor(t["text"]))
        title = painter.fontMetrics().elidedText(data["title"], Qt.TextElideMode.ElideRight, title_width)
        cy = rect.center().y()
        painter.drawText(QRect(x, cy - (20 if detail else 10), title_width, 22), Qt.AlignmentFlag.AlignVCenter, title)
        if detail:
            font.setPointSizeF(theme.UI_PT - 1)
            font.setWeight(QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QColor(t["text2"]))
            value = painter.fontMetrics().elidedText(detail, Qt.TextElideMode.ElideRight, title_width)
            painter.drawText(QRect(x, cy + 1, title_width, 20), Qt.AlignmentFlag.AlignVCenter, value)
        painter.restore()


def media_list():
    view = QListWidget()
    view.setObjectName("jobs")
    view.setUniformItemSizes(True)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    view.setMouseTracking(True)
    view.setItemDelegate(MediaDelegate(view))
    return view
