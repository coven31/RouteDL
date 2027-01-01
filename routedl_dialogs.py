"""Настройки и локальная история RouteDL."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea, QVBoxLayout,
)

from routedl_art import icon
from routedl_config import downloads_dir, load_cfg
from routedl_gthumb import tile_size
from routedl_i18n import L, tr
from routedl_jobs import valid_history
from routedl_paths import data_path
from routedl_storage import read_records
from routedl_widgets import CheckBox, ChoiceBox, colors, media_list, media_row, set_media_item


def audio_formats():
    return (("auto", tr("Автоматически")), ("best", tr("Исходный формат (без перекодировки)")),
            ("mp3", "MP3"), ("flac", "FLAC"), ("wav", "WAV"), ("m4a", "M4A"), ("opus", "Opus"))


def _label(text, style="secondary"):
    label = QLabel(text)
    label.setObjectName(style)
    label.setWordWrap(True)
    return label


def _button(text, slot, style="", symbol=None):
    btn = QPushButton(text)
    btn.setObjectName(style)
    btn.clicked.connect(slot)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if symbol:
        btn.setIcon(icon(symbol, "#FFFFFF" if style == "primary" else colors(btn)["text2"]))
    return btn


def _combo(choices, current):
    box = ChoiceBox()
    for key, name in choices:
        box.addItem(name, key)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Настройки"))
        self.setMinimumWidth(600)
        cfg = load_cfg()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(14)
        lay.addWidget(_label(tr("Настройки"), "heading"))

        panel = QFrame()
        panel.setObjectName("card")
        form = QFormLayout(panel)
        form.setContentsMargins(18, 16, 18, 16)
        form.setVerticalSpacing(14)
        form.setHorizontalSpacing(20)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.initial_folder = cfg.get("downloads") or downloads_dir(cfg)
        self.folder = QLineEdit(self.initial_folder)
        self.folder.setAccessibleName(tr("Папка загрузок"))
        self.folder_btn = _button(tr("Выбрать…"), self._pick_folder)
        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(self.folder_btn)
        form.addRow(tr("Папка загрузок"), folder_row)
        if os.environ.get("ROUTEDL_DOWNLOADS"):
            self.folder.setText(downloads_dir(cfg))
            self.folder.setEnabled(False)
            self.folder_btn.setEnabled(False)
            form.addRow(_label(L("Каталог задан переменной ROUTEDL_DOWNLOADS.",
                                 "The folder is set by ROUTEDL_DOWNLOADS."), "sub"))
        self.gallery_mode = _combo((
            ("off", tr("Выключено")), ("s", L("Мелкие", "Small")), ("m", L("Средние", "Medium")),
            ("l", L("Крупные", "Large")),
        ), "off" if cfg.get("thumbs") is False else tile_size(cfg))
        form.addRow(L("Миниатюры галереи", "Gallery thumbnails"), self.gallery_mode)
        self.audio_fmt = _combo(audio_formats(), cfg.get("audio_fmt", "auto"))
        form.addRow(tr("Формат аудио"), self.audio_fmt)
        self.clipboard = _combo((
            ("off", tr("Выключено")), ("insert", tr("Только подставлять ссылку")),
            ("full", tr("Подставлять и получать сведения")),
        ), cfg.get("clipboard", "off"))
        form.addRow(tr("Буфер обмена"), self.clipboard)
        self.clip_note = _label("", "sub")
        form.addRow(self.clip_note)
        self.clipboard.currentIndexChanged.connect(self._clipboard_note)
        self._clipboard_note()
        self.history = CheckBox(L("Сохранять историю загрузок на этом компьютере",
                                  "Save download history on this computer"))
        self.history.setChecked(cfg.get("history") is not False)
        form.addRow(self.history)
        form.addRow(_label(L("В истории хранятся полные ссылки и названия. Удалить записи можно в разделе «История».",
                             "History includes full links and titles. You can clear it in History."), "sub"))
        available = self.screen().availableGeometry().height() - 56
        if available < 520:
            # На небольшом экране действия «Сохранить» и «Отмена» всегда видны.
            scroll = QScrollArea()
            scroll.setObjectName("workspaceScroll")
            scroll.setWidgetResizable(True)
            scroll.setWidget(panel)
            lay.addWidget(scroll, 1)
            self.resize(600, max(320, available))
        else:
            lay.addWidget(panel)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(_button(tr("Отмена"), self.reject, "quiet"))
        save = _button(L("Сохранить", "Save"), self.accept, "primary")
        save.setDefault(True)
        buttons.addWidget(save)
        lay.addLayout(buttons)

    def _clipboard_note(self, *_):
        self.clip_note.setText({
            "off": L("RouteDL читает буфер только по команде «Вставить ссылку».",
                     "RouteDL reads the clipboard only when you paste."),
            "insert": L("Скопированные ссылки попадут в поле без обращения к сайту.",
                        "Copied links will appear in the field without contacting the site."),
            "full": L("При копировании ссылки RouteDL автоматически обратится к сайту.",
                      "When you copy a link, RouteDL will contact the site automatically."),
        }[self.clipboard.currentData()])

    def _pick_folder(self):
        path = QFileDialog.getExistingDirectory(self, tr("Папка загрузок"), self.folder.text())
        if path:
            self.folder.setText(os.path.normpath(path))

    def values(self):
        size = self.gallery_mode.currentData()
        vals = {"tile_size": size, "thumbs": size != "off", "clipboard": self.clipboard.currentData(),
                "audio_fmt": self.audio_fmt.currentData(), "history": self.history.isChecked()}
        if self.folder.isEnabled() and self.folder.text() != self.initial_folder:
            path = self.folder.text().strip()
            vals["downloads"] = os.path.normpath(path) if path else ""
        return vals


class HistoryDialog(QDialog):
    """Поиск выполняется локально. Повтор возвращает ссылку для выбора параметров."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("История загрузок"))
        self.setMinimumSize(560, 330)
        area = self.screen().availableGeometry()
        self.resize(min(740, area.width() - 24), min(490, area.height() - 56))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)
        row = QHBoxLayout()
        row.addWidget(_label(tr("История загрузок"), "heading"), 1)
        self.clear = _button(L("Очистить историю", "Clear history"), self._clear, "danger")
        row.addWidget(self.clear)
        lay.addLayout(row)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(L("Поиск по названию или сайту · последние 200 записей",
                                         "Search by title or site · most recent 200 items"))
        self.search.addAction(icon("search", colors(self)["text2"]), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.list = media_list()
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)
        self.list.itemDoubleClicked.connect(lambda _item: self._retry())
        self.list.currentRowChanged.connect(self._update_actions)
        lay.addWidget(self.list, 1)
        self.empty = _label("")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.empty, 1)
        actions = QHBoxLayout()
        self.copy = _button(tr("Скопировать ссылку"), self._copy, "quiet", "copy")
        self.retry = _button(tr("Повторить"), self._retry, "", "refresh")
        actions.addWidget(self.copy)
        actions.addWidget(self.retry)
        actions.addStretch()
        actions.addWidget(_button(L("Закрыть", "Close"), self.reject, "primary"))
        lay.addLayout(actions)
        self._load()

    def _load(self):
        path = data_path("history.jsonl")
        self._records = read_records(path, 200, valid_history)[::-1]
        self.clear.setEnabled(os.path.isfile(path))
        self.list.clear()
        for rec in self._records:
            item = QListWidgetItem(self.list)
            set_media_item(item, media_row(rec))
        self._filter(self.search.text())

    def _filter(self, value):
        text = value.strip().casefold()
        first = -1
        for index in range(self.list.count()):
            item = self.list.item(index)
            data = item.data(Qt.ItemDataRole.UserRole)
            match = text in (data["title"] + " " + data["detail"]).casefold()
            item.setHidden(not match)
            if match and first < 0:
                first = index
        self.list.setCurrentRow(first)
        self.list.setVisible(first >= 0)
        self.empty.setVisible(first < 0)
        self.empty.setText(L("Ничего не найдено", "No matches") if self._records
                           else L("История пока пуста", "No downloads yet"))
        self._update_actions()

    def _current(self):
        row = self.list.currentRow()
        return self._records[row] if 0 <= row < len(self._records) else None

    def _update_actions(self, *_):
        for btn in (self.copy, self.retry):
            btn.setEnabled(self._current() is not None)

    def _show_menu(self, pos):
        item = self.list.itemAt(pos)
        if item is None:
            return
        self.list.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction(tr("Скопировать ссылку"), self._copy)
        menu.addAction(tr("Открыть папку"), self._open_folder)
        menu.addAction(tr("Повторить"), self._retry)
        menu.exec(self.list.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _open_folder(self):
        rec = self._current()
        if rec and self.parent() is not None:
            self.parent().open_folder(sub=rec.get("sub", "video"))

    def _copy(self):
        rec = self._current()
        if rec:
            QGuiApplication.clipboard().setText(rec["url"])

    def _retry(self):
        rec = self._current()
        if rec and self.parent() is not None:
            self.parent().accept_link(rec["url"])
            self.accept()

    def _clear(self):
        reply = QMessageBox.question(
            self, tr("История загрузок"),
            L("Удалить все записи истории? Скачанные файлы и очередь сохранятся.",
              "Delete all history entries? Downloaded files and the queue will be kept."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            os.remove(data_path("history.jsonl"))
        except FileNotFoundError:
            pass
        except OSError as exc:
            QMessageBox.warning(self, tr("История загрузок"), str(exc))
            return
        self._load()
