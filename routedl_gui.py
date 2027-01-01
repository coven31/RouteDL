"""RouteDL GUI (S4.4): окно с очередью загрузок поверх консольного ядра routedl_cli.py.

Ядро запускается отдельными процессами, окно читает их вывод. Сначала `--info` узнаёт, что реально
доступно (качества, исходное аудио, плейлист, число файлов галереи), потом ссылка добавляется в очередь.
Очередь идёт строго по одной загрузке (порты и маршрут общие). Сведения о новой ссылке запрашиваются
параллельно с загрузкой, на сдвинутых портах (ROUTEDL_PORT_OFFSET), чтобы не мешать идущей загрузке.
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import codecs
from collections import deque

from PySide6.QtCore import QSize, Qt, QProcess, QProcessEnvironment, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QPalette, QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget)

from routedl_icon import draw_icon
import routedl_theme as th
import routedl_i18n as i18n
from routedl_config import load_cfg, save_cfg, downloads_dir  # 5: конфиг вынесен в отдельный модуль
from routedl_paths import get_data_dir, data_path  # 11: portable / installed data dirs
import routedl_gsel as gs
import routedl_gname as gn
import routedl_gthumb as gt
import routedl_ggrid as _gg
import routedl_gurl as gurl
import routedl_ghead as gh
import routedl_gact as ga
from routedl_gthumbmgr import ThumbManager
from routedl_gtile import GalList
from routedl_i18n import L, tr, tr_line, tr_title
from PySide6.QtCore import QLocale

BASE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(BASE, "routedl_cli.py")


class TLabel(QLabel):
    """QLabel помнит исходный (русский) текст и переводится при смене языка."""
    def __init__(self, text=""):
        super().__init__()
        self.src = ""
        self.setText(text)

    def setText(self, text):
        self.src = text
        super().setText(tr(text))

    def retr(self):
        super().setText(tr(self.src))


class TButton(QPushButton):
    def __init__(self, text=""):
        super().__init__()
        self.src = self.tip = ""
        self.setText(text)

    def setText(self, text):
        self.src = text
        super().setText(tr(text))

    def setToolTip(self, tip):
        self.tip = tip
        super().setToolTip(tr(tip))

    def retr(self):
        super().setText(tr(self.src))
        super().setToolTip(tr(self.tip))


class TCheck(QCheckBox):
    def __init__(self, text=""):
        super().__init__()
        self.src = self.tip = ""
        self.setText(text)

    def setText(self, text):
        self.src = text
        super().setText(tr(text))

    def setToolTip(self, tip):
        self.tip = tip
        super().setToolTip(tr(tip))

    def retr(self):
        super().setText(tr(self.src))
        super().setToolTip(tr(self.tip))


def hide_console(a):
    """Дочерние процессы без мигающего окна консоли (CREATE_NO_WINDOW)."""
    try:
        a.flags |= 0x08000000
    except Exception:
        pass


def child_python():
    """Для дочерних процессов нужен консольный python.exe: у pythonw нет stdio."""
    cand = os.path.join(os.path.dirname(sys.executable), "python.exe")
    return cand if os.name == "nt" and os.path.exists(cand) else sys.executable


PY = child_python()
QUEUE = os.environ.get("ROUTEDL_QUEUE") or data_path("queue.json")  # 11: data dir, переменная нужна автотестам

BUCKETS = [(2160, "4K"), (1440, "2K"), (1080, "1080"), (720, "720"), (480, "480"), (360, "360"), (240, "240")]
CODEC_NAMES = {"mp4a": "AAC", "aac": "AAC", "opus": "Opus", "mp3": "MP3", "vorbis": "Vorbis",
               "flac": "FLAC", "alac": "ALAC", "ac-3": "AC3", "ec-3": "E-AC3"}
INFO_PREFIX = "[RouteDL-INFO] "
EVENT_PREFIX = "[RouteDL-EVENT] "  # 6: структурированный протокол событий
INFO_PORT_OFFSET = "300"  # запрос сведений живёт на портах +300 от рабочих
PERCENT_RE = re.compile(r"^\[download\]\s+(\d+(?:\.\d+)?)%")
ITEM_RE = re.compile(r"^\[download\]\s+Downloading item (\d+) of (\d+)")
FILE_RE = re.compile(r"^[A-Za-z]:\\")
MARK = {"wait": "⏳", "run": "▶", "ok": "✔", "fail": "✖", "cancel": "■", "restored": "⏸"}
HINT_COLOR = th.DARK["warn"]
OK_COLOR = th.DARK["ok"]
ERR_COLOR = th.DARK["err"]
GREEN_BAR = th.progress_qss(th.DARK)
GAL_TILE_W, GAL_TILE_H = 170, 34  # плитка галереи; число плиток в ряду зависит от ширины окна
NODES_WARNING = ("Резервные узлы это публичные анонимные серверы.\n\n"
                 "Через них не передаются логины и cookies, но не вводите там пароли и личные данные.\n\n"
                 "Повторить загрузку через них один раз?")


EXPLAIN = [
    (r"not a bot|Sign in to confirm you", "Сайт просит подтвердить, что вы не бот. Подождите несколько минут или смените сеть: вход в аккаунт RouteDL не поддерживает."),
    (r"age.restricted|confirm your age", "Ролик с ограничением по возрасту: без входа в аккаунт его не скачать, а RouteDL логины и cookies не использует."),
    (r"Private video", "Приватное видео: доступно только владельцу или по приглашению."),
    (r"members.only|Join this channel", "Видео только для участников канала."),
    (r"Video unavailable|video is unavailable|has been removed|no longer available", "Видео удалено или недоступно."),
    (r"not available in your country|blocked it in your country|geo.restrict", "Видео недоступно в вашем регионе."),
    (r"HTTP Error 429|Too Many Requests", "Сайт ограничил частоту запросов (429): подождите и повторите."),
    (r"requested format is not available", "Выбранное качество недоступно: выберите «Авто»."),
    (r"Premieres in|live event will begin|is upcoming", "Трансляция или премьера ещё не началась."),
    (r"ffmpeg.{0,40}not found|ffmpeg is not installed", "Не найден ffmpeg: запустите install.bat."),
    (r"Unable to extract|Signature extraction failed|nsig extraction failed|JavaScript runtime",
     "Сайт, вероятно, сменил защиту. Нажмите «Обновить движки» и повторите."),
    (r"Requested image could not be found", "Страница картинки не найдена: файл удалён или gallery-dl не читает разметку сайта. Нажмите «Обновить движки» и повторите."),
    (r"у файлов совпали имена", "У части файлов совпали имена, сохранён только первый из группы."),
    (r"результат неполный", "Не все выбранные файлы сохранены: часть пропущена или не удалась."),
    (r"DRM", "Поток защищён DRM: скачать его нельзя."),
]


def explain(text):
    """Понятная причина сбоя по тексту ошибки yt-dlp (None, если не распознана)."""
    for pat, msg in EXPLAIN:
        if re.search(pat, text, re.I):
            return msg
    return None


def nearest_bucket(h):
    return min(BUCKETS, key=lambda b: abs(math.log(h / b[0])))[0]


def fmt_duration(sec):
    try:
        sec = int(sec)
    except (TypeError, ValueError):
        return ""
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def valid_url(text):
    t = (text or "").strip().lower()
    return t.startswith(("http://", "https://")) and "\n" not in t


CFG_PATH = data_path("routedl.json")  # 11: data dir (совместимость)


def apply_theme(app, dark=True):
    global HINT_COLOR, OK_COLOR, ERR_COLOR, GREEN_BAR
    t = th.tokens(dark)
    app.setStyle("Fusion")
    app.setPalette(th.palette(t))
    font = QFont()
    font.setFamilies(list(th.UI_FONTS))
    font.setPointSizeF(th.UI_PT)
    app.setFont(font)
    app.setStyleSheet(th.qss(t))
    HINT_COLOR, OK_COLOR, ERR_COLOR = t["warn"], t["ok"], t["err"]
    GREEN_BAR = th.progress_qss(t)


def make_card():
    f = QFrame()
    f.setObjectName("card")
    return f


class SettingsDialog(QDialog):
    """9.3: окно настроек приложения."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Настройки"))
        self.setMinimumWidth(420)
        cfg = load_cfg()
        lay = QFormLayout(self)

        self.folder = QLineEdit(cfg.get("downloads") or downloads_dir())
        self.folder_btn = QPushButton(tr("Выбрать…"))
        self.folder_btn.clicked.connect(self._pick_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(self.folder_btn)
        lay.addRow(tr("Папка загрузок"), folder_row)

        self.gallery_mode = QComboBox()  # 9.3: мини-галерея: off/s/m/l
        for val, label in (("off", tr("Выкл")), ("s", tr("мелкие")), ("m", tr("средние")), ("l", tr("макс"))):
            self.gallery_mode.addItem(label, val)
        idx = self.gallery_mode.findData(gt.tile_size(cfg))
        self.gallery_mode.setCurrentIndex(max(idx, 0))
        lay.addRow(tr("Мини-галерея"), self.gallery_mode)

        self.clipboard = QComboBox()
        for val, label in (("off", tr("Выключено")), ("insert", tr("Только подставлять ссылку")),
                           ("full", tr("Подставлять и получать сведения"))):
            self.clipboard.addItem(label, val)
        idx = self.clipboard.findData(cfg.get("clipboard", "full"))
        self.clipboard.setCurrentIndex(max(idx, 0))
        lay.addRow(tr("Буфер обмена"), self.clipboard)

        self.audio_fmt = QComboBox()
        for val, label in (("auto", tr("Автоматически")), ("best", tr("Исходный формат")),
                           ("mp3", "MP3"), ("flac", "FLAC"), ("wav", "WAV"), ("m4a", "M4A"), ("opus", "OPUS")):
            self.audio_fmt.addItem(label, val)
        idx = self.audio_fmt.findData(cfg.get("audio_fmt", "auto"))
        self.audio_fmt.setCurrentIndex(max(idx, 0))
        lay.addRow(tr("Формат аудио"), self.audio_fmt)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addRow(buttons)

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("Папка загрузок"), self.folder.text())
        if d:
            self.folder.setText(d)

    def values(self):
        return {"downloads": self.folder.text().strip(), "tile_size": self.gallery_mode.currentData(),
                "clipboard": self.clipboard.currentData(), "audio_fmt": self.audio_fmt.currentData()}


class HistoryDialog(QDialog):
    """9.2: история загрузок из history.jsonl (полные URL и названия, контекстное меню)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("История загрузок"))
        self.setMinimumSize(680, 360)
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_menu)
        lay.addWidget(self.list)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)
        self._records = []
        self._load()

    def _load(self):
        from collections import deque
        path = data_path("history.jsonl")
        dq = deque(maxlen=200)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        dq.append(json.loads(line))
                    except ValueError:
                        continue
        except OSError:
            pass
        self._records = list(reversed(list(dq)))
        marks = {"ok": "✓", "fail": "✖", "cancel": "■", "wait": "⏳", "run": "▶"}
        for r in self._records:
            mark = marks.get(r.get("state"), "?")
            title = r.get("title") or r.get("url") or "?"
            sub = r.get("sub") or "video"
            when = r.get("time") or ""
            self.list.addItem(f"{mark} {when}  [{sub}]  {title}")

    def _show_menu(self, pos):
        item = self.list.itemAt(pos)
        if item is None:
            return
        row = self.list.row(item)
        if not 0 <= row < len(self._records):
            return
        rec = self._records[row]
        menu = QMenu(self)
        menu.addAction(tr("Скопировать ссылку"), lambda: QGuiApplication.clipboard().setText(rec.get("url", "")))
        menu.addAction(tr("Открыть папку"), self._open_folder)
        menu.addAction(tr("Повторить"), lambda: self._retry(rec))
        menu.exec(self.list.mapToGlobal(pos))

    def _open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(downloads_dir()))

    def _retry(self, rec):
        """Передать ссылку в главное окно для повторной загрузки."""
        url = rec.get("url", "")
        if not url:
            return
        win = self.parent()
        if win is not None and hasattr(win, "url"):
            win.url.setText(url)
            win.set_status("Ссылка из истории: нажмите «Проверить ссылку»", HINT_COLOR, hold=True)
        self.accept()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RouteDL")
        self.setWindowIcon(QIcon(QPixmap.fromImage(draw_icon(256))))
        self.resize(*gh.START_SIZE)
        self.dl = None            # процесс текущей загрузки
        self.cur = None           # задание, которое сейчас качается
        self.run = {}             # состояние текущей загрузки: gallery, total, done, item
        self.jobs = []            # очередь: {url, args, title, sub, gallery, total, state}
        self.retry_job = None     # задание, которое можно повторить через резервные узлы
        self.info = None          # процесс получения сведений
        self.info_data = None
        self.info_url = ""        # ссылка, для которой запрошены сведения
        self.info_for = ""        # ссылка запущенного запроса
        self.info_done_url = ""   # ссылка, по которой запрос завершён (успешно или нет)
        self.bufs = {}
        self.decoders = {}
        self.lines = deque(maxlen=3000)  # 4.3: ограничение накопления логов в RAM
        self.cancelled = False
        self.type_forced = False  # «Видео» заблокировано, т.к. у ссылки нет видеодорожки
        self.gallery = False      # текущая ссылка в поле это галерея изображений
        self.total = 0            # сколько файлов в галерее (0 = неизвестно)
        self.gsel = None          # модель выбора файлов галереи (routedl_gsel) по последним сведениям
        self.last_sub = ""        # video / audio / gallery: что открывать кнопкой «Открыть папку»
        self.last_clip = ""
        self.saved_q = None       # что записано в queue.json
        self.hold_until = 0.0     # до этого момента важное сообщение статуса не затирается прогрессом
        self.status_priority = 0  # 12: 0=прогресс, 1=hold, 2=ошибка/итог (не затирать)
        self.url_err = False      # B2.2: в статусе висит ошибка «ссылка не http(s)»
        self.status_idle = True   # C2: в статусе «Готов к работе»: статус и полоса места не занимают
        self.result_shown = False  # C2: итог последней загрузки на экране, полоса остаётся видимой
        self.bar_in_list = False   # C2: полоса стоит под шапкой галереи (идёт получение списка файлов)
        self.gallery_loading = False  # 3.2: идёт получение полного списка файлов галереи
        self._clipboard_insert = False  # 9.4: программная вставка из буфера (не авто-запрашивать сведения)
        self.queue_paused = False  # 9.1: пауза очереди между заданиями

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        self.main_lay = lay
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)

        # шапка (C1, routedl_ghead): знак и имя, бейдж маршрута с popover, тема и язык
        self.route = gh.RouteInfo()
        self.head = gh.HeaderBar(QPixmap.fromImage(draw_icon(96)))
        self.badge = self.head.badge
        self.theme_btn = self.head.theme_btn
        self.lang_btn = self.head.lang_btn
        self.head.theme_clicked.connect(self.toggle_theme)
        self.head.lang_clicked.connect(self.toggle_lang)
        lay.addWidget(self.head)

        # ссылка и главная кнопка (D1: «Проверить ссылку» / «Скачать» / «Скачать N файлов»)
        urow = QHBoxLayout()
        urow.setSpacing(8)
        self.url = QLineEdit()
        self.url.returnPressed.connect(self.add_job)
        self.url.textChanged.connect(self.on_url_changed)
        self.go = TButton("Скачать")
        self.go.setObjectName("primary")
        self.go.setMinimumHeight(gh.FIELD_H)
        self.url.setMinimumHeight(gh.FIELD_H)
        self.go.setToolTip("Скачать. Несколько ссылок встанут в очередь и пойдут по одной")
        self.go.clicked.connect(self.add_job)
        urow.addWidget(self.url, 1)
        urow.addWidget(self.go)
        lay.addLayout(urow)
        self.env_note = TLabel()
        self.env_note.setWordWrap(True)
        self.env_note.setStyleSheet(f"color:{HINT_COLOR};")
        self.env_note.hide()
        lay.addWidget(self.env_note)

        self.retry = TButton("Повторить через резервные узлы…")
        self.retry.clicked.connect(self.retry_with_nodes)
        self.retry.setVisible(False)
        lay.addWidget(self.retry)
        self.resume = TButton("Продолжить восстановленную очередь")
        self.resume.clicked.connect(self.resume_queue)
        self.resume.setVisible(False)
        lay.addWidget(self.resume)

        # карточка содержимого: название, плейлист, тип, качества, аудио
        self.content_card = make_card()
        cv = QVBoxLayout(self.content_card)
        cv.setContentsMargins(14, 12, 14, 12)
        cv.setSpacing(8)
        self.title_lbl = TLabel("")
        self.title_lbl.setObjectName("title")
        self.title_lbl.setWordWrap(True)
        self.gal_head = QHBoxLayout()  # C2: одна строка шапки; сюда же встают счётчик и кнопки выбора галереи
        self.gal_head.setSpacing(8)
        self.gal_head.addWidget(self.title_lbl, 1)
        cv.addLayout(self.gal_head)
        self.list_slot = QVBoxLayout()  # C2: сюда встаёт полоса, пока идёт получение списка файлов
        self.list_slot.setContentsMargins(0, 0, 0, 0)
        cv.addLayout(self.list_slot)

        self.pl_row = QWidget()
        pl = QHBoxLayout(self.pl_row)
        pl.setContentsMargins(0, 0, 0, 0)
        self.pl_label = TLabel("")
        self.pl_label.setStyleSheet(f"color:{HINT_COLOR};")
        self.pl_check = TCheck("Скачать весь плейлист")
        self.pl_check.toggled.connect(self.update_go)
        pl.addWidget(self.pl_label, 1)
        pl.addWidget(self.pl_check)
        cv.addWidget(self.pl_row)
        self.pl_row.setVisible(False)

        self.type_row = QWidget()
        row = QHBoxLayout(self.type_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(TLabel("Скачать как:"))
        self.type = QComboBox()
        self.type.addItems(["Видео", "Аудио"])
        self.type.currentIndexChanged.connect(self.on_type_changed)
        row.addWidget(self.type)
        row.addStretch(1)
        cv.addWidget(self.type_row)

        self.video_panel = QWidget()
        vp = QHBoxLayout(self.video_panel)
        vp.setContentsMargins(0, 0, 0, 0)
        vp.addWidget(TLabel("Качество:"))
        self.q_group = QButtonGroup(self)
        self.q_group.setExclusive(True)
        self.q_buttons = {}
        auto = TButton("Авто")
        auto.setToolTip("Лучшее до 1080p")
        self.q_buttons[0] = auto
        for val, label in BUCKETS:
            b = TButton(label)
            b.setEnabled(False)
            self.q_buttons[val] = b
        for b in self.q_buttons.values():
            b.setCheckable(True)
            self.q_group.addButton(b)
            vp.addWidget(b)
        auto.setChecked(True)
        vp.addStretch(1)
        cv.addWidget(self.video_panel)

        # аудио: формат выбирается сам (MP3, а если источник без потерь, то как в источнике)
        self.audio_panel = QWidget()
        ap = QVBoxLayout(self.audio_panel)
        ap.setContentsMargins(0, 0, 0, 0)
        self.audio_src = TLabel("")
        self.audio_src.setWordWrap(True)
        ap.addWidget(self.audio_src)
        self.audio_hint = TLabel("")
        self.audio_hint.setWordWrap(True)
        ap.addWidget(self.audio_hint)
        self.audio_fmt = QComboBox()  # 9.6: выбор формата аудио
        for val, label in (("auto", "Автоматически"), ("best", "Исходный формат (без перекодировки)"),
                           ("mp3", "MP3"), ("flac", "FLAC"), ("wav", "WAV"), ("m4a", "M4A"), ("opus", "OPUS")):
            self.audio_fmt.addItem(tr(label), val)
        self.audio_fmt.currentIndexChanged.connect(self.update_audio_hint)
        ap.addWidget(self.audio_fmt)
        self.cover = TCheck("Встроить обложку (только MP3)")
        ap.addWidget(self.cover)
        cv.addWidget(self.audio_panel)
        self.audio_panel.setVisible(False)
        lay.addWidget(self.content_card)
        self.content_card.setVisible(False)

        # выбор файлов галереи (R3a, C2): панель внутри карточки содержимого, шапка в общей строке gal_head
        self.gal_card = QWidget()
        gv = QVBoxLayout(self.gal_card)
        gv.setContentsMargins(0, 0, 0, 0)
        gv.setSpacing(8)
        self.gal_count = TLabel("")
        self.gal_count.setObjectName("secondary")
        self.gal_all = TButton("Выбрать все")
        self.gal_all.setObjectName("quiet")
        self.gal_all.clicked.connect(self.gal_select_all)
        self.gal_none = TButton("Снять выбор")
        self.gal_none.setObjectName("quiet")
        self.gal_none.clicked.connect(self.gal_select_none)
        self.gal_size = QComboBox()  # B2.1: размер плиток; виден только при включённых миниатюрах
        for k in _gg.TILE_SIZES:
            self.gal_size.addItem("", k)
        self.gal_size.setVisible(False)
        for w_ in (self.gal_count, self.gal_all, self.gal_none):
            w_.setVisible(False)  # видны только при выборе файлов (refresh_gal)
        self.gal_head.addWidget(self.gal_count)
        self.gal_head.addWidget(self.gal_size)
        self.gal_head.addWidget(self.gal_all)
        self.gal_head.addWidget(self.gal_none)
        self.gal_list = GalList()  # плитки рисует TileDelegate, сетка следует за шириной окна (routedl_gtile)
        self.gal_list.setMinimumHeight(140)
        self.gal_list.itemClicked.connect(self.on_gal_click)
        gv.addWidget(self.gal_list, 1)
        self.gal_size_relabel()
        self.gal_size.setCurrentIndex(max(0, self.gal_size.findData(gt.tile_size(load_cfg()))))
        self.gal_list.set_tile_size(self.gal_size.currentData())
        self.gal_size.currentIndexChanged.connect(self.on_gal_size)
        self.gal_list.thumbs_toggled.connect(self.gal_size.setVisible)
        self.thumbs = ThumbManager(self.gal_list, PY, CLI, get_data_dir(), self.kill_tree)  # 11: кэш в data dir
        self.gal_hint = TLabel("")
        self.gal_hint.setWordWrap(True)
        gv.addWidget(self.gal_hint)
        cv.addWidget(self.gal_card, 1)
        self.gal_card.setVisible(False)

        # область активности (C2): очередь и ход загрузки в одной карточке; в простое карточка скрыта целиком
        self.activity_card = make_card()
        av = QVBoxLayout(self.activity_card)
        av.setContentsMargins(14, 10, 14, 10)
        av.setSpacing(8)
        self.q_box = QWidget()
        qv = QVBoxLayout(self.q_box)
        qv.setContentsMargins(0, 0, 0, 0)
        qv.setSpacing(6)
        qhead = QHBoxLayout()
        qtitle = TLabel("Очередь")
        qtitle.setObjectName("title")
        self.rm_btn = TButton("Убрать выбранное")
        self.rm_btn.setObjectName("quiet")
        self.rm_btn.setToolTip("Ожидающее убирается из очереди, текущая загрузка отменяется")
        self.rm_btn.clicked.connect(self.remove_selected)
        self.clear_btn = TButton("Очистить завершённые")
        self.clear_btn.setObjectName("quiet")
        self.clear_btn.clicked.connect(self.clear_done)
        qhead.addWidget(qtitle, 1)
        qhead.addWidget(self.rm_btn)
        qhead.addWidget(self.clear_btn)
        qv.addLayout(qhead)
        self.qlist = QListWidget()  # высоту задаёт refresh_list по числу заданий (до трёх строк)
        self.qlist.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)  # 9.9
        self.qlist.customContextMenuRequested.connect(self.show_queue_menu)  # 9.9
        qv.addWidget(self.qlist)
        av.addWidget(self.q_box)
        self.q_box.setVisible(False)

        # ход загрузки: статус, полоса и отмена одной компактной полосой
        self.prog_card = QWidget()
        pv = QVBoxLayout(self.prog_card)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(6)
        self.status = TLabel("Готов к работе")
        self.status.setWordWrap(True)
        pv.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setVisible(False)
        self.cancel = TButton("Отмена")
        self.cancel.setToolTip("Отменить текущую загрузку (очередь продолжится)")
        self.cancel.clicked.connect(self.stop)
        self.cancel.setEnabled(False)
        self.pause_btn = TButton("⏸ Пауза")  # 9.1: пауза очереди между заданиями
        self.pause_btn.setToolTip("Приостановить очередь: текущая загрузка завершится, следующая не запустится")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.pause_btn.setVisible(False)
        self.bar_row = QHBoxLayout()
        self.bar_row.addWidget(self.bar, 1)
        self.bar_row.addWidget(self.pause_btn)
        self.bar_row.addWidget(self.cancel)
        pv.addLayout(self.bar_row)
        self.open_btn = QToolButton()
        self.open_btn.setText("Открыть папку")
        self.open_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.open_btn.clicked.connect(self.open_folder)
        menu = QMenu(self.open_btn)
        self.folder_act = menu.addAction("Изменить папку загрузок…", self.choose_folder)
        self.open_btn.setMenu(menu)
        av.addWidget(self.prog_card)
        self.prog_card.setVisible(False)
        lay.addWidget(self.activity_card)
        self.activity_card.setVisible(False)

        # диагностика: свёрнута по умолчанию, раскрывается сама при сбое
        self.diag_btn = TButton("▸ Диагностика")
        self.diag_btn.setObjectName("quiet")
        self.diag_btn.setCheckable(True)
        self.diag_btn.toggled.connect(self.toggle_diag)
        drow0 = QHBoxLayout()
        drow0.addWidget(self.diag_btn)
        self.settings_btn = TButton("⚙ Настройки")  # 9.3
        self.settings_btn.clicked.connect(self.show_settings)
        drow0.addWidget(self.settings_btn)
        self.hist_btn = TButton("📜 История")  # 9.2
        self.hist_btn.clicked.connect(self.show_history)
        drow0.addWidget(self.hist_btn)
        drow0.addStretch(1)
        drow0.addWidget(self.open_btn)  # C2: «Открыть папку» всегда под рукой, в простое полоса скрыта
        lay.addLayout(drow0)
        self.diag_box = QWidget()
        dv = QVBoxLayout(self.diag_box)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.setSpacing(8)
        drow = QHBoxLayout()
        self.rep_btn = TButton("Отчёт")
        self.rep_btn.setToolTip("Скопировать анонимный отчёт о последних запусках (для issue)")
        self.rep_btn.clicked.connect(self.copy_report)
        self.upd = None
        self.upd_btn = TButton("Обновить движки")
        self.upd_btn.setToolTip("Обновить yt-dlp и gallery-dl: сайты ломают их раз в 1-3 недели")
        self.upd_btn.clicked.connect(self.update_engines)
        self.st = None
        self.st_btn = TButton("Тест сети")
        self.st_btn.setToolTip("Проверить, какие сайты открываются напрямую и где помогает обход. Результат копируется в буфер")
        self.st_btn.clicked.connect(self.run_selftest)
        self.nodes = TCheck("Резервные узлы (по умолчанию выключено)")
        self.nodes.setToolTip("Публичные анонимные узлы. Нужны, только если сайт отказывает по IP или стране.")
        drow.addWidget(self.rep_btn)
        drow.addWidget(self.upd_btn)
        drow.addWidget(self.st_btn)
        self.versions_btn = TButton("Версии")  # 10: показать версии движков
        self.versions_btn.clicked.connect(self.show_versions)
        drow.addWidget(self.versions_btn)
        drow.addSpacing(12)
        drow.addWidget(self.nodes)
        drow.addStretch(1)
        dv.addLayout(drow)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        self.log.setMinimumHeight(130)
        mono = QFont()
        mono.setFamilies(list(th.MONO_FONTS))
        mono.setStyleHint(QFont.Monospace)
        self.log.setFont(mono)
        dv.addWidget(self.log, 1)
        lay.addWidget(self.diag_box)
        self.diag_idx = lay.indexOf(self.diag_box)
        lay.addStretch(1)
        self.spacer_idx = lay.count() - 1
        self.toggle_diag(False)

        self.info_timer = QTimer(self)
        self.info_timer.setSingleShot(True)
        self.info_timer.timeout.connect(self.fetch_info)

        self.update_audio_hint()
        self.clip = QGuiApplication.clipboard()
        self.clip.dataChanged.connect(self.on_clipboard)
        self.on_clipboard()
        self.check_env()
        # 9.11: горячие клавиши для галереи
        QShortcut(QKeySequence("Ctrl+A"), self, activated=self.gal_select_all)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self.gal_invert)

        self.load_queue()
        self.update_activity()
        self.dark = load_cfg().get("theme") != "light"
        self.retranslate()

    # ---------- карточки ----------
    def toggle_diag(self, on):
        self.diag_btn.setText(f"{'▾' if on else '▸'} Диагностика")
        self.diag_box.setVisible(on)
        self.update_stretch()

    def update_stretch(self):
        """C2: вес растяжки у карточки с галереей, пустая растяжка внизу не отнимает у неё высоту."""
        if getattr(self, "spacer_idx", None) is None:
            return  # окно ещё строится
        # высоту забирает только карточка с плитками; режим «вся галерея» и неизвестное число файлов остаются компактными
        gal = (getattr(self, "gal_card", None) is not None and not self.gal_card.isHidden()
               and not self.gal_list.isHidden())
        c, d, s = ga.stretch_plan(gal, not self.diag_box.isHidden())
        self.main_lay.setStretch(self.main_lay.indexOf(self.content_card), c)
        self.main_lay.setStretch(self.diag_idx, d)
        self.main_lay.setStretch(self.spacer_idx, s)

    def update_activity(self):
        """C2: область активности занимает место, только если есть задания, загрузка или сообщение статуса."""
        if getattr(self, "prog_card", None) is None:
            return
        st = ga.activity_state(len(self.jobs), self.dl is not None, self.status_idle)
        self.q_box.setVisible(st["queue"])
        self.prog_card.setVisible(st["strip"])
        self.activity_card.setVisible(st["visible"])
        self.bar.setVisible(self.bar_in_list or self.dl is not None or self.result_shown)

    def place_bar(self, in_list):
        """C2: одна полоса: под шапкой галереи, пока идёт получение списка, иначе в полосе загрузки."""
        if in_list and not self.bar_in_list:
            self.bar_row.removeWidget(self.bar)
            self.list_slot.addWidget(self.bar)
            self.bar_in_list = True
        elif not in_list and self.bar_in_list:
            self.list_slot.removeWidget(self.bar)
            self.bar_row.insertWidget(0, self.bar, 1)
            self.bar_in_list = False

    # ---------- оформление ----------
    def set_status(self, text, color=None, hold=False):
        now = time.monotonic()
        if color is not None and color in (ERR_COLOR, OK_COLOR):
            self.status_priority = 2  # 12: ошибки и итоги не затираются прогрессом
            self.hold_until = 0
        elif hold:
            self.hold_until = now + 4
            self.status_priority = max(getattr(self, "status_priority", 0), 1)
        elif getattr(self, "status_priority", 0) >= 2:
            return
        elif now < self.hold_until:
            return
        else:
            self.status_priority = 0
        self.url_err = False
        self.status_idle = text == "Готов к работе"
        self.status.setText(text)
        self.update_activity()
        self.status.setStyleSheet(f"color:{color};" if color else "")

    def append(self, line):
        self.log.appendPlainText(tr_line(line))

    def update_go(self, *_):
        if self.gallery_loading:
            self.go.setEnabled(False)
            self.go.setText("Получаю список файлов…")
            return
        blocked = not self.pl_row.isHidden() and not self.pl_check.isChecked()
        self.go.setEnabled(not blocked)
        url = self.url.text().strip()
        if valid_url(url) and url != self.info_done_url:
            self.go.setText("Проверить ссылку")
        elif self.gallery and self.gsel is not None:
            self.go.setText(self.gsel.button_text())
            self.go.setEnabled(self.gsel.button_enabled())
        elif self.gallery and self.total:
            self.go.setText(f"Скачать {self.total} файлов")
        else:
            self.go.setText("Скачать")
        self.content_card.setVisible(valid_url(url))
        if getattr(self, "gal_card", None) is not None:
            self.refresh_gal()

    # ---------- полоса прогресса ----------
    def bar_plain(self):
        self.bar.setStyleSheet("")
        self.bar.setFormat("%p%")
        self.bar.setRange(0, 100)

    def bar_scale(self, n):
        """Зелёная шкала «выполнено / всего» (галерея)."""
        self.bar.setStyleSheet(GREEN_BAR)
        self.bar.setFormat("%v / %m")
        self.bar.setRange(0, max(n, 1))

    def bar_overall(self, i, n, frac):
        """Общий прогресс плейлиста: трек i из n, внутри трека доля frac."""
        self.bar.setStyleSheet(GREEN_BAR)
        self.bar.setFormat(L(f"трек {i} из {n}", f"track {i} of {n}"))
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(((i - 1) + max(0.0, min(frac, 1.0))) / max(n, 1) * 1000))

    def bar_idle(self):
        """Полоса вне загрузки: у галереи с известным числом файлов зелёная шкала 0 / N."""
        if self.dl is not None:
            return  # полоса принадлежит идущей загрузке
        if self.gallery and self.total:
            self.bar_scale(self.total)
        else:
            self.bar_plain()
        self.bar.setValue(0)
        self.place_bar(False)
        self.update_activity()

    def finish_bar(self, full):
        r = self.run
        if r.get("gallery") and r.get("total"):
            self.bar_scale(max(r["total"], r["done"]))
            self.bar.setValue(self.bar.maximum() if full else r["done"])
        elif r.get("item"):
            i, n = r["item"]
            if full:
                self.bar_overall(n, n, 1.0)
                self.bar.setFormat(L(f"треков: {n} из {n}", f"tracks: {n} of {n}"))
        else:
            self.bar_plain()
            self.bar.setValue(100 if full else 0)
            if full:
                self.bar.setStyleSheet(GREEN_BAR)  # успех: зелёная полоса

    # ---------- очередь ----------
    def current_job_index(self):
        """Индекс текущего задания в очереди, или -1 (4.2)."""
        if self.cur is None:
            return -1
        try:
            return self.jobs.index(self.cur)
        except ValueError:
            return -1

    def update_job_row(self, index=None):
        """Обновляет текст одной строки очереди без полной перестройки (4.2)."""
        if index is None:
            index = self.current_job_index()
        if not (0 <= index < self.qlist.count() and index < len(self.jobs)):
            return
        j = self.jobs[index]
        t = f'{MARK[j["state"]]} {tr_title(j["title"])}'
        if j["state"] == "run":
            if self.run.get("item"):
                t += L("  ·  трек {} из {}", "  ·  track {} of {}").format(*self.run["item"])
            elif self.run.get("gallery") and self.run.get("total"):
                t += L(f'  ·  файлов {self.run["done"]} из {self.run["total"]}',
                       f'  ·  files {self.run["done"]} of {self.run["total"]}')
            elif self.run.get("pct") is not None:
                t += f'  ·  {self.run["pct"]:.0f}%'
        item = self.qlist.item(index)
        if item is not None:
            item.setText(t)

    def refresh_list(self):
        row = self.qlist.currentRow()
        self.qlist.clear()
        for j in self.jobs:
            t = f'{MARK[j["state"]]} {tr_title(j["title"])}'
            if j["state"] == "run":
                if self.run.get("item"):
                    t += L("  ·  трек {} из {}", "  ·  track {} of {}").format(*self.run["item"])
                elif self.run.get("gallery") and self.run.get("total"):
                    t += L(f'  ·  файлов {self.run["done"]} из {self.run["total"]}',
                           f'  ·  files {self.run["done"]} of {self.run["total"]}')
                elif self.run.get("pct") is not None:
                    t += f"  ·  {self.run['pct']:.0f}%"
            self.qlist.addItem(t)
        if 0 <= row < len(self.jobs):
            self.qlist.setCurrentRow(row)
        rh = self.qlist.sizeHintForRow(0) if self.jobs else 0
        self.qlist.setFixedHeight(ga.queue_height(len(self.jobs), rh if rh > 0 else 24, 2 * self.qlist.frameWidth() + 12))
        self.update_activity()
        self.save_queue()
        self.update_pause_btn()  # 9.1: обновить кнопку паузы

    def save_queue(self):
        """Ожидающие и идущее задания пишутся в queue.json: после сбоя или закрытия очередь не теряется."""
        keys = ("url", "args", "title", "sub", "gallery", "total")
        items = [{k: j[k] for k in keys} for j in self.jobs if j["state"] in ("wait", "run", "restored")]
        if items == self.saved_q:
            return
        try:
            with open(QUEUE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=1)
            os.replace(QUEUE + ".tmp", QUEUE)
        except OSError as e:
            self.append(f"Не удалось сохранить очередь: {e}")
            return
        self.saved_q = items

    def load_queue(self):
        try:
            with open(QUEUE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, list):
            return
        for d in data:
            try:  # 12: повреждённая запись не прерывает загрузку остальных
                if not (isinstance(d, dict) and isinstance(d.get("args"), list) and len(d["args"]) >= 3):
                    continue
                d["args"][1] = CLI  # папка программы могла измениться
                self.jobs.append({"url": str(d.get("url") or ""), "args": [str(x) for x in d["args"]],
                                  "title": str(d.get("title") or d.get("url") or ""),
                                  "sub": str(d.get("sub") or "video"), "gallery": bool(d.get("gallery")),
                                  "total": int(d.get("total") or 0), "state": "restored"})
            except (TypeError, ValueError):
                continue
        if self.jobs:
            self.refresh_list()
            self.resume.setVisible(True)
            self.set_status(f"Восстановлена очередь: заданий {len(self.jobs)}. Продолжить или убрать лишнее.",
                            HINT_COLOR, hold=True)

    def resume_queue(self, *_):
        self.resume.setVisible(False)
        for j in self.jobs:
            if j["state"] == "restored":
                j["state"] = "wait"
        self.refresh_list()
        self.pump()

    def build_job(self):
        url = self.url.text().strip()
        if not valid_url(url):
            self.set_status("Вставьте ссылку, начинающуюся с http:// или https://", ERR_COLOR)
            self.url_err = True
            return None
        if not os.path.exists(CLI):
            self.set_status(f"Не найден {CLI}", ERR_COLOR)
            return None
        args = ["-u", CLI, url]
        audio = not self.gallery and self.type.currentIndex() == 1
        if audio:
            fmt, _ = self.audio_choice()
            args += ["--audio", fmt]
            if self.cover.isChecked() and fmt == "mp3":
                args.append("--cover")
        elif not self.gallery:
            q = self.selected_quality()
            if q:
                args += ["--quality", str(q)]
        total = self.total
        if self.gallery and self.gsel is not None and self.gsel.selectable:
            if not self.gsel.button_enabled():
                self.set_status("Выберите хотя бы один файл", ERR_COLOR)
                return None
            args += self.gsel.cli_args()  # --select и --expect-sig из последних сведений
            total = self.gsel.n_selected
        playlist = not self.pl_row.isHidden() and self.pl_check.isChecked()
        if playlist:
            args.append("--playlist")
        if self.nodes.isChecked():
            args.append("--nodes")
        title = (self.info_data or {}).get("title") or url
        if self.gallery:
            title = "Галерея" + (f" ({gs.files_word(total)})" if total else "") + ": " + url.split("//", 1)[-1][:60]
        if playlist:
            title += " (плейлист, " + ("аудио)" if audio else "видео)")
        elif audio:
            title += " (аудио)"
        return {"url": url, "args": args, "title": title, "state": "wait",
                "sub": "gallery" if self.gallery else "audio" if audio else "video",
                "gallery": self.gallery, "total": total}

    def add_job(self, *_):
        if not self.go.isEnabled():
            return
        url = self.fix_url()
        if valid_url(url) and url != self.info_done_url:
            self.want_add = True  # клик не теряется: задание добавится, когда придут сведения
            self.set_status("Получаю сведения о ссылке…", HINT_COLOR, hold=True)
            self.info_timer.start(0)
            return
        job = self.build_job()
        if job is None:
            return
        dup = next((k for k, j in enumerate(self.jobs)
                    if j["args"] == job["args"] and j["state"] in ("wait", "run")), None)
        if dup is not None:
            self.qlist.setCurrentRow(dup)
            self.set_status("Эта ссылка с такими же настройками уже в очереди (строка выделена)", HINT_COLOR, hold=True)
            return
        self.jobs.append(job)
        self.refresh_list()
        self.pump()

    def pump(self):
        """Запускает следующее ожидающее задание, если ничего не качается."""
        if self.dl is not None or self.queue_paused or self.upd is not None:  # 9.1/10: пауза или обновление блокируют запуск
            self.update_pause_btn()
            return
        job = next((j for j in self.jobs if j["state"] == "wait"), None)
        if job is not None:
            self.launch(job)

    def toggle_pause(self, *_):
        """9.1: переключает паузу очереди между заданиями."""
        self.queue_paused = not self.queue_paused
        self.update_pause_btn()
        if not self.queue_paused:
            self.pump()

    def update_pause_btn(self):
        """Обновляет видимость и текст кнопки паузы (9.1)."""
        has_jobs = any(j["state"] in ("wait", "run", "restored") for j in self.jobs)
        self.pause_btn.setVisible(has_jobs)
        self.pause_btn.setText("▶ Продолжить" if self.queue_paused else "⏸ Пауза")

    def launch(self, job):
        self.cur = job
        self.thumbs.pause()
        job["state"] = "run"
        self.resume.setVisible(False)
        self.last_sub = job["sub"]
        self.lines = deque(maxlen=3000)  # 4.3: ограничение накопления логов в RAM
        self.cancelled = False
        self.run = {"gallery": job["gallery"], "total": job["total"], "done": 0, "item": None, "pct": None}
        self.log.clear()
        self.route.start()
        self.head.set_route(self.route)
        self.set_status("Загрузка…")
        if job["gallery"] and job["total"]:
            self.bar_scale(job["total"])
            self.bar.setValue(0)
        else:
            self.bar_plain()
            self.bar.setRange(0, 0)  # «занято», пока нет процентов
        self.cancel.setEnabled(True)
        self.dl = self.make_proc(job["args"])
        self.refresh_list()
        self.append("> routedl_cli.py " + " ".join(job["args"][2:]))
        self.dl.start(PY, job["args"])

    def stop(self):
        if self.dl is not None:
            self.cancelled = True
            self.set_status("Отмена…")
            self.kill_tree(self.dl)

    def remove_selected(self, *_):
        row = self.qlist.currentRow()
        if not 0 <= row < len(self.jobs):
            return
        if self.jobs[row]["state"] == "run":
            self.stop()
            return
        del self.jobs[row]
        self.refresh_list()

    def clear_done(self, *_):
        self.jobs = [j for j in self.jobs if j["state"] in ("wait", "run")]
        self.refresh_list()

    # ---------- 9.9: контекстное меню очереди ----------
    def show_queue_menu(self, pos):
        row = self.qlist.row(self.qlist.itemAt(pos))
        if not 0 <= row < len(self.jobs):
            return
        self.qlist.setCurrentRow(row)
        j = self.jobs[row]
        menu = QMenu(self)
        if j["state"] in ("fail", "cancel", "ok"):
            menu.addAction(tr("Повторить"), lambda: self.retry_job_row(row))
        menu.addAction(tr("Открыть папку"), self.open_folder)
        menu.addAction(tr("Скопировать ссылку"), lambda: QGuiApplication.clipboard().setText(j["url"]))
        menu.addSeparator()
        if row > 0:
            menu.addAction(tr("Переместить вверх"), lambda: self.move_job(row, -1))
        if row < len(self.jobs) - 1:
            menu.addAction(tr("Переместить вниз"), lambda: self.move_job(row, 1))
        menu.addSeparator()
        menu.addAction(tr("Удалить из очереди"), lambda: self.remove_job_row(row))
        menu.exec(self.qlist.mapToGlobal(pos))

    def retry_job_row(self, row):
        """9.9: повторить задание заново (state -> wait)."""
        if not 0 <= row < len(self.jobs):
            return
        j = self.jobs[row]
        if j["state"] == "run":
            return
        j["state"] = "wait"
        self.refresh_list()
        self.pump()

    def remove_job_row(self, row):
        """9.9: удалить задание по индексу."""
        if not 0 <= row < len(self.jobs):
            return
        if self.jobs[row]["state"] == "run":
            self.stop()
            return
        del self.jobs[row]
        self.refresh_list()

    def move_job(self, row, delta):
        """9.9: переместить задание на delta позиций."""
        new = row + delta
        if not (0 <= row < len(self.jobs) and 0 <= new < len(self.jobs)):
            return
        if self.jobs[row]["state"] == "run" or self.jobs[new]["state"] == "run":
            return  # не менять местами с идущим заданием
        self.jobs[row], self.jobs[new] = self.jobs[new], self.jobs[row]
        self.refresh_list()
        self.qlist.setCurrentRow(new)

    def retry_with_nodes(self):
        j = self.retry_job
        if j is None:
            return
        if QMessageBox.question(self, tr("Резервные узлы"), tr(NODES_WARNING)) == QMessageBox.StandardButton.Yes:
            nj = dict(j, args=j["args"] + ["--nodes"], state="wait", title=j["title"] + " (через узлы)")
            self.retry.setVisible(False)
            self.retry_job = None
            self.jobs.append(nj)
            self.refresh_list()
            self.pump()

    # ---------- буфер обмена и ссылка ----------
    def on_clipboard(self):
        mode = load_cfg().get("clipboard", "full")  # 9.4: off | insert | full
        if mode == "off":
            return
        text = (self.clip.text() or "").strip()
        if not valid_url(text):
            return
        cur = self.url.text().strip()
        if not cur or cur == self.last_clip:
            self._clipboard_insert = (mode == "insert")  # insert: только подставить, без авто-сведений
            self.url.setText(text)
            self._clipboard_insert = False
        self.last_clip = text

    def fix_url(self):
        """B2.2: «голый» домен в поле получает https:// (видно в поле ввода); возвращает актуальный адрес."""
        cur = self.url.text().strip()
        fixed = gurl.normalize_url(cur)
        if fixed != cur and valid_url(fixed):
            self.url.setText(fixed)
            return fixed
        return cur

    def on_url_changed(self, _text):
        if self._clipboard_insert:  # 9.4: вставка из буфера в режиме «insert» — не авто-запрашивать сведения
            self.update_go()
            return
        self.want_add = False
        if self.url_err and valid_url(gurl.normalize_url(_text)):
            self.url_err = False
            self.hold_until = 0.0
            self.set_status("Готов к работе")
        self.info_timer.start(800)
        self.update_go()

    # ---------- сведения о ссылке ----------
    def reset_info(self):
        self.info_data = None
        self.gallery = False
        self.total = 0
        self.gsel = None
        self.thumbs.stop()
        self.gal_list.clear()
        self.title_lbl.setText("")
        self.pl_row.setVisible(False)
        self.pl_check.setChecked(False)
        for val, b in self.q_buttons.items():
            if val:
                b.setEnabled(False)
        self.q_buttons[0].setChecked(True)
        self.set_type_enabled(True, True)
        if self.type_forced:
            self.type_forced = False
            self.type.setCurrentIndex(0)
        self.type_row.setVisible(True)
        self.video_panel.setVisible(self.type.currentIndex() == 0)
        self.audio_panel.setVisible(self.type.currentIndex() == 1)
        self.audio_src.setText("")
        self.update_audio_hint()
        self.result_shown = False
        self.bar_idle()
        self.update_go()

    def set_type_enabled(self, video, audio):
        model = self.type.model()
        model.item(0).setEnabled(video)
        model.item(1).setEnabled(audio)

    def fetch_info(self):
        url = self.fix_url()
        if not valid_url(url):
            stale, self.info = self.info, None
            self.kill_tree(stale)
            self.info_url = self.info_done_url = ""
            self.reset_info()
            return
        if url == self.info_url:
            return
        stale, self.info = self.info, None
        self.kill_tree(stale)
        self.info_url = self.info_for = url
        self.info_done_url = ""
        self.gallery_loading = False
        self.reset_info()
        self.title_lbl.setText("Получаю информацию о ссылке…")
        args = ["-u", CLI, url, "--info"]
        if gt.enabled(load_cfg()):
            args.append("--with-thumbs")
        if self.nodes.isChecked():
            args.append("--nodes")
        self.info = self.make_proc(args, info=True)
        self.info.start(PY, args)

    def apply_info(self, d):
        if d.get("tool") == "gallery" and d.get("complete") is False:
            # Промежуточное сообщение: галерея ещё считается, ждём полных сведений.
            self.info_data = d
            self.gallery_loading = True
            self.title_lbl.setText("Галерея изображений: считаю файлы…")
            self.go.setEnabled(False)
            self.go.setText("Получаю список файлов…")
            return
        self.gallery_loading = False
        self.info_data = d
        self.info_done_url = self.info_for  # сведения получены: не ждём завершения процесса
        if d.get("tool") != "yt":
            self.gallery = True
            self.total = int(d.get("count") or 0)
            try:
                self.gsel = gs.GallerySel.from_info(d)
            except ValueError:
                self.gsel = None
            self.fill_gal()
            tl = d.get("thumbs")
            if (gt.enabled(load_cfg()) and isinstance(tl, list) and self.gsel is not None and self.gsel.selectable
                    and len(tl) == len(self.gsel.items)):
                self.thumbs.start(self.info_for, tl)
            self.title_lbl.setText(ga.gallery_title(self.total) if self.total
                                   else "Галерея изображений: считаю файлы…")
            self.type_row.setVisible(False)
            self.video_panel.setVisible(False)
            self.audio_panel.setVisible(False)
            self.pl_row.setVisible(False)
            self.bar_idle()
            self.update_go()
            return
        self.type_row.setVisible(True)
        self.video_panel.setVisible(self.type.currentIndex() == 0)
        self.audio_panel.setVisible(self.type.currentIndex() == 1)
        parts = [d.get("title") or "", d.get("uploader") or "", fmt_duration(d.get("duration"))]
        self.title_lbl.setText(" · ".join(p for p in parts if p))

        pl = d.get("playlist")
        if pl:
            self.pl_label.setText(f"Это плейлист: {pl.get('count', '?')} элементов. "
                                  f"Отметьте, если нужно скачать все.")
            self.pl_row.setVisible(True)
            self.update_go()
            return

        heights = d.get("heights") or []
        available = {nearest_bucket(h) for h in heights}
        for val, b in self.q_buttons.items():
            if val:
                b.setEnabled(val in available)
        if available:
            if 1080 in available:
                pick = 1080
            else:
                lower = [v for v in available if v < 1080]
                pick = max(lower) if lower else min(available)
            self.q_buttons[pick].setChecked(True)
        audio = d.get("audio")
        if audio:
            codec = CODEC_NAMES.get(audio.get("codec") or "", (audio.get("codec") or "?").upper())
            if (audio.get("codec") or "").startswith("pcm"):
                codec = "WAV"
            kbps = f" {audio['abr']} кбит/с" if audio.get("abr") else ""
            lossless = codec in ("FLAC", "ALAC", "WAV")
            self.audio_src.setText(f"Источник: {codec}{kbps}, {'без потерь' if lossless else 'сжатый (с потерями)'}")
        if not heights:
            if audio:
                self.type_forced = True
                self.type.setCurrentIndex(1)
                self.set_type_enabled(False, True)
            self.video_panel.setVisible(False)
            self.audio_panel.setVisible(True)
        self.update_audio_hint()
        self.update_go()

    def audio_choice(self):
        """(значение для --audio, подпись): выбор пользователя (9.6) или авто по codec источника."""
        selected = self.audio_fmt.currentData() if hasattr(self, "audio_fmt") else "auto"
        if selected != "auto":
            labels = {"best": "исходный формат", "mp3": "MP3", "flac": "FLAC", "wav": "WAV", "m4a": "M4A", "opus": "OPUS"}
            return selected, labels.get(selected, selected.upper())
        codec = ((self.info_data or {}).get("audio") or {}).get("codec") or ""
        if codec == "alac":
            return "flac", "FLAC (без потерь)"
        if codec == "flac":
            return "best", "FLAC (без потерь, как в источнике)"
        if codec.startswith("pcm"):
            return "best", "WAV (без потерь, как в источнике)"
        return "mp3", "MP3"

    def update_audio_hint(self, *_):
        fmt, label = self.audio_choice()
        self.audio_hint.setText("Сохранится как: " + label)
        self.cover.setEnabled(fmt == "mp3")

    def current_audio_fmt(self):
        """Целевой формат аудио из args текущего задания (12: не всегда MP3)."""
        if self.cur is None:
            return "mp3"
        args = self.cur.get("args", [])
        for i, a in enumerate(args):
            if a == "--audio" and i + 1 < len(args):
                return args[i + 1]
        return "mp3"

    def on_type_changed(self, idx):
        if self.gallery:
            return
        self.video_panel.setVisible(idx == 0)
        self.audio_panel.setVisible(idx == 1)

    def selected_quality(self):
        for val, b in self.q_buttons.items():
            if b.isChecked():
                return val or None
        return None

    # ---------- выбор файлов галереи (R3a) ----------
    def fill_gal(self):
        """Плитки по списку из --info (модель self.gsel); без выбора (режим «вся галерея») список пуст."""
        self.gal_list.clear()
        m = self.gsel
        if m is not None and m.selectable:
            for _ in m.items:
                it = QListWidgetItem("")
                self.gal_list.addItem(it)
        self.gal_relabel()
        self.refresh_gal()

    def gal_relabel(self):
        """Подписи плиток: имя файла из адреса, в подсказке имя и полный адрес (сетевых запросов нет)."""
        m = self.gsel
        if m is not None and m.selectable:
            names = gn.display_names(m.items, L("Изображение {}", "Image {}"))
            for i in range(min(self.gal_list.count(), len(names))):
                it = self.gal_list.item(i)
                it.setText(names[i])
                it.setToolTip(names[i] + "\n" + m.items[i])
        self.gal_style_items()

    def _style_tile(self, i):
        """Обновляет состояние одной плитки из модели выбора (4.1: не проходит всю галерею)."""
        m = self.gsel
        if m is None or not m.selectable:
            return
        it = self.gal_list.item(i)
        if it is None:
            return
        pal = self.gal_list.palette()
        on = pal.color(QPalette.Text)
        off = QColor(on)
        off.setAlpha(110)  # приглушение исключённой плитки
        tint = QColor(pal.color(QPalette.Highlight))
        tint.setAlpha(40)
        chosen = m.is_selected(i)
        it.setCheckState(Qt.CheckState.Checked if chosen else Qt.CheckState.Unchecked)
        it.setForeground(on if chosen else off)
        it.setBackground(tint if chosen else QColor(0, 0, 0, 0))

    def gal_style_items(self):
        """Состояние плитки из модели выбора: галочка, цвет текста и подложка пишутся в данные элемента (контракт R3a,
        его проверяет test_gallery_gui); рамку, галочку и приглушение на экране рисует TileDelegate."""
        m = self.gsel
        if m is None or not m.selectable:
            return
        for i in range(min(self.gal_list.count(), len(m.items))):
            self._style_tile(i)

    def refresh_gal(self):
        m = self.gsel
        url = self.url.text().strip()
        show = m is not None and self.gallery and valid_url(url) and url == self.info_done_url
        self.gal_card.setVisible(show)
        sel = bool(show and m is not None and m.selectable)  # C2: шапка выбора только при выборе файлов
        for w_ in (self.gal_count, self.gal_all, self.gal_none):
            w_.setVisible(sel)
        if m is None:
            self.update_stretch()
            return
        self.gal_count.setText(m.counter_text())
        self.gal_list.setVisible(m.selectable)
        hint = m.hint()
        self.gal_hint.setText(hint)
        self.gal_hint.setStyleSheet(f"color:{HINT_COLOR};")
        self.gal_hint.setVisible(bool(hint))
        self.update_stretch()

    def gal_changed(self):
        self.gal_style_items()
        self.refresh_gal()
        self.update_go()

    def on_gal_click(self, item):
        if self.gsel is not None:
            row = self.gal_list.row(item)
            self.gsel.toggle(row)
            self._style_tile(row)  # 4.1: только одна плитка, не вся галерея
            m = self.gsel
            if m is not None and m.selectable:
                self.gal_count.setText(m.counter_text())
                hint = m.hint()
                self.gal_hint.setText(hint)
                self.gal_hint.setVisible(bool(hint))
            self.update_go()

    def gal_select_all(self, *_):
        if self.gsel is not None:
            self.gsel.select_all()
            self.gal_changed()

    def gal_select_none(self, *_):
        if self.gsel is not None:
            self.gsel.clear()
            self.gal_changed()

    def gal_invert(self, *_):
        """9.11: инвертировать выбор файлов галереи (Ctrl+I)."""
        if self.gsel is not None:
            self.gsel.invert()
            self.gal_changed()

    def on_list_progress(self, done, of):
        """Получение списка файлов галереи: «Получено сведений о файлах: 12 из 50» и полоса по процентам."""
        self.title_lbl.setText(gs.progress_text(done, of))
        if self.dl is None:  # полоса принадлежит идущей загрузке
            self.place_bar(True)
            self.update_activity()
            pct = gs.progress_pct(done, of)
            if pct is None:
                self.bar_plain()
                self.bar.setRange(0, 0)
            else:
                self.bar_plain()
                self.bar.setValue(pct)

    # ---------- процессы ----------
    def make_proc(self, args, info=False):
        p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PATH", os.path.join(BASE, "bin") + os.pathsep + env.value("PATH"))
        if info:
            env.insert("ROUTEDL_PORT_OFFSET", INFO_PORT_OFFSET)
        p.setProcessEnvironment(env)
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.setWorkingDirectory(BASE)
        modifier = getattr(p, "setCreateProcessArgumentsModifier", None)
        if os.name == "nt" and modifier:
            modifier(hide_console)
        self.bufs[p] = ""
        self.decoders[p] = codecs.getincrementaldecoder("utf-8")(errors="replace")
        p.readyReadStandardOutput.connect(lambda pr=p: self.on_output(pr))
        p.finished.connect(lambda code, _st, pr=p: self.on_finished(pr, code))
        p.errorOccurred.connect(lambda err, pr=p: self.on_error(pr, err))
        p.finished.connect(p.deleteLater)
        return p

    def kill_tree(self, p):
        """Убивает процесс вместе с дочерними (yt-dlp, ciadpi, xray)."""
        if p is None or p.state() == QProcess.NotRunning:
            return
        pid = int(p.processId())
        if os.name == "nt" and pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            p.kill()

    # ---------- вывод ядра ----------
    def on_output(self, p):
        kind = "dl" if p is self.dl else "info" if p is self.info else None
        if kind is None:
            p.readAllStandardOutput()
            return
        decoder = self.decoders.get(p)
        raw = bytes(p.readAllStandardOutput())
        data = decoder.decode(raw, final=False) if decoder else raw.decode("utf-8", errors="replace")
        buf = self.bufs.get(p, "") + data.replace("\r\n", "\n").replace("\r", "\n")
        *done, self.bufs[p] = buf.split("\n")
        for line in done:
            self.handle_line(kind, line)

    def handle_line(self, kind, line):
        if not line.strip():
            return
        if line.startswith(INFO_PREFIX):
            if kind == "info":
                try:
                    self.apply_info(json.loads(line[len(INFO_PREFIX):]))
                except ValueError:
                    pass
            return
        if line.startswith(EVENT_PREFIX):  # 6: структурированные события от CLI
            if kind == "dl":
                try:
                    self.on_dl_event(json.loads(line[len(EVENT_PREFIX):]))
                except ValueError:
                    pass
            return
        pg = gs.parse_progress(line)
        if pg is not None:  # прогресс получения списка галереи: только в строку сведений, не в лог
            if kind == "info":
                self.on_list_progress(*pg)
            return
        if kind == "dl":
            self.lines.append(line)
            rs = gs.parse_result(line)
            if rs is not None:
                self.run["result"] = rs  # итог по файлам от ядра
        if kind == "dl" and self.route.feed(line):
            self.head.set_route(self.route)
        r = self.run
        if kind == "dl" and r.get("gallery") and (FILE_RE.match(line) or line.startswith("# ")):
            r["done"] += 1  # скачанный файл или уже существующий («# путь»)
            if r["total"]:
                if r["done"] > self.bar.maximum():
                    self.bar.setMaximum(r["done"])
                self.bar.setValue(r["done"])
            self.set_status(f"Файлов: {r['done']}" + (f" из {r['total']}" if r["total"] else ""))
            self.update_job_row()  # 4.2: только текущая строка
        if kind == "dl":
            im = ITEM_RE.match(line)
            if im:
                r["item"] = (int(im.group(1)), int(im.group(2)))
                self.bar_overall(r["item"][0], r["item"][1], 0.0)
                self.update_job_row()  # 4.2: только текущая строка
        if kind == "dl":
            if line.startswith("[ExtractAudio] Destination"):
                fmt = self.current_audio_fmt()
                label = {"best": "исходный формат"}.get(fmt, fmt.upper())
                self.set_status(f"Конвертация в {label}: у длинных записей занимает несколько минут…")
            elif line.startswith("[Merger]"):
                self.set_status("Склейка видео и звука…")
            elif "30-секундный фрагмент" in line:
                self.set_status("Внимание: сайт отдаёт только 30-секундный фрагмент (трек платный или закрытый)",
                                HINT_COLOR, hold=True)
        pm = PERCENT_RE.match(line) if kind == "dl" else None
        if pm:
            pct = float(pm.group(1))
            item = r.get("item")
            r["pct"] = pct
            if not item:
                self.update_job_row()  # 4.2: только текущая строка
            if item:
                self.bar_overall(item[0], item[1], pct / 100)
            else:
                if self.bar.maximum() == 0:
                    self.bar.setRange(0, 100)
                self.bar.setValue(int(pct))
            prefix = L(f"Трек {item[0]} из {item[1]} · ", f"Track {item[0]} of {item[1]} · ") if item else ""
            self.set_status(prefix + line[len("[download]"):].strip())
            return  # строки прогресса не засоряют лог
        self.append(line)

    def on_dl_event(self, ev):
        """6/9.8: структурированные события загрузки от CLI (progress со скоростью, completed)."""
        etype = ev.get("type")
        if etype == "progress":
            pct = ev.get("percent")
            speed = ev.get("speed")
            eta = ev.get("eta")
            if pct is not None:
                self.run["pct"] = pct
                if self.bar.maximum() == 0:
                    self.bar.setRange(0, 100)
                self.bar.setValue(int(pct))
                # 9.8: показать скорость и оставшееся время структурно
                parts = [f"{pct:.1f}%"]
                if speed:
                    parts.append(speed)
                if eta:
                    parts.append(L("осталось {}", "remaining {}").format(eta))
                self.set_status(" · ".join(parts))
                self.update_job_row()
        elif etype == "completed":
            # Итог синхронизируется в on_finished по коду возврата; здесь ничего не нужно
            pass

    def on_error(self, p, err):
        if err == QProcess.FailedToStart and (p is self.dl or p is self.info):
            self.append(f"Не удалось запустить {PY}: {p.errorString()}")
            self.on_finished(p, 1)  # при FailedToStart сигнал finished не приходит: сбрасываем состояние сами

    def on_finished(self, p, code):
        kind = "dl" if p is self.dl else "info" if p is self.info else None
        decoder = self.decoders.pop(p, None)
        rest = self.bufs.pop(p, "")
        if decoder is not None:
            rest += decoder.decode(b"", final=True)
        if kind is None:
            return
        if rest.strip():
            self.handle_line(kind, rest)
        if kind == "info":
            self.info = None
            self.gallery_loading = False
            self.info_done_url = self.info_for
            self.update_go()
            self.bar_idle()
            QTimer.singleShot(0, self.after_info)
            if self.info_data is None:
                self.info_url = ""
                self.title_lbl.setText("")
                if self.dl is None:
                    self.set_status("Не удалось получить сведения: будут настройки по умолчанию", HINT_COLOR)
            elif self.gallery and not self.total:
                self.title_lbl.setText("Галерея изображений (число файлов узнать не удалось)")
            return
        text = "\n".join(self.lines)
        job, self.cur, self.dl = self.cur, None, None
        self.thumbs.resume()
        self.cancel.setEnabled(False)
        self.result_shown = True
        if self.cancelled:
            self.finish_bar(False)
            self.route.cancel()
            self.head.set_route(self.route)
            self.set_status("Отменено")
            state = "cancel"
        elif code == 0:
            res = self.run.get("result")
            if res and self.run.get("gallery"):  # 12: синхронизировать счётчик с результатом по событиям
                self.run["done"] = res.get("saved", self.run.get("done", 0))
            self.finish_bar(True)
            self.set_status("Готово: файлы в папке загрузок" + (". " + gs.result_text(res) if res else ""), OK_COLOR)
            state = "ok"
        elif code == 6:  # галерея изменилась: до загрузки ничего не скачано, после загрузки файлы остались
            state = "fail"
            self.finish_bar(False)
            self.diag_btn.setChecked(True)
            res = self.run.get("result")
            if res:
                self.set_status("Галерея изменилась во время загрузки: проверьте файлы. " + gs.result_text(res), HINT_COLOR)
            else:
                self.set_status("Галерея изменилась: обновите сведения и повторите", HINT_COLOR)
            self.info_url = self.info_done_url = ""  # список устарел: сведения запрашиваются заново
            self.info_timer.start(0)
        else:
            state = "fail"
            self.finish_bar(False)
            self.diag_btn.setChecked(True)  # причина видна в логе
            if "резервные узлы выключены" in text:
                self.set_status("Сайт отказал по IP или стране. Можно попробовать резервные узлы.", HINT_COLOR)
                self.retry_job = job
                self.retry.setText("Повторить через резервные узлы: " + (job["title"][:50] if job else ""))
                self.retry.setVisible(True)
            elif code == 5:
                self.set_status("Не хватает места на диске: освободите место и повторите", ERR_COLOR)
            elif code == 3:
                self.set_status("Нет интернета или не работает сеть: проверьте подключение", ERR_COLOR)
            elif code == 2 and "ни один движок" in text:
                self.set_status("Эта ссылка не поддерживается", ERR_COLOR)
            elif "stalled" in text and "нет прогресса" in text:
                self.set_status("Нет прогресса, загрузка прервана", ERR_COLOR)
            elif explain(text):
                self.set_status(explain(text) + " Подробности в логе.", ERR_COLOR)
            else:
                self.set_status(f"Ошибка (код {code}), подробности в логе", ERR_COLOR)
        if job is not None:
            job["state"] = state
            self.save_history(job, state)  # 9.2: сохранить полные данные в историю
        self.refresh_list()
        self.update_go()
        self.pump()

    def save_history(self, job, state):
        """9.2: append полных данных загрузки в history.jsonl (URL, название, состояние)."""
        path = data_path("history.jsonl")
        rec = {"time": time.strftime("%Y-%m-%d %H:%M"), "url": job.get("url", ""),
               "title": job.get("title", ""), "sub": job.get("sub", "video"), "state": state}
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    # ---------- папка, отчёт, окружение ----------
    def choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("Папка загрузок"), downloads_dir())
        if not d:
            return
        path = os.path.join(BASE, "routedl.json")
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            cfg = {}
        if not isinstance(cfg, dict):
            cfg = {}
        cfg["downloads"] = os.path.normpath(d)
        save_cfg(downloads=cfg["downloads"])
        self.set_status("Папка загрузок: " + cfg["downloads"])

    def show_settings(self, *_):
        """9.3: открыть окно настроек и применить изменения."""
        dlg = SettingsDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        vals = dlg.values()
        old_tile = gt.tile_size(load_cfg())
        save_cfg(**vals)
        if vals.get("audio_fmt"):
            idx = self.audio_fmt.findData(vals["audio_fmt"])
            if idx >= 0:
                self.audio_fmt.setCurrentIndex(idx)
        self.update_audio_hint()
        # 9.3: при изменении режима мини-галереи перезапросить сведения
        new_tile = gt.tile_size(load_cfg())
        if new_tile != old_tile:
            self.gal_size.setCurrentIndex(max(0, self.gal_size.findData(new_tile if new_tile != "off" else "s")))
            self.gal_list.set_tile_size(new_tile if new_tile != "off" else "s")
            if self.info_done_url:
                self.info_url = ""  # принудительно перезапросить сведения
                self.fetch_info()
        self.set_status("Настройки сохранены", OK_COLOR)

    def show_history(self, *_):
        """9.2: открыть окно истории загрузок."""
        HistoryDialog(self).exec()

    def show_versions(self, *_):
        """10: асинхронно показать версии движков через QProcess."""
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.MergedChannels)
        modifier = getattr(p, "setCreateProcessArgumentsModifier", None)
        if os.name == "nt" and modifier:
            modifier(hide_console)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUTF8", "1")
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(BASE)
        self._versions_buf = []
        p.readyReadStandardOutput.connect(lambda: self._versions_buf.append(bytes(p.readAllStandardOutput())))
        p.finished.connect(lambda *_: self._versions_done(p))
        p.errorOccurred.connect(lambda e: self.set_status(f"Не удалось получить версии: {p.errorString()}", ERR_COLOR))
        p.start(PY, [CLI, "--versions"])

    def _versions_done(self, p):
        data = b"".join(self._versions_buf).decode("utf-8", errors="replace").strip()
        self._versions_buf = []
        self.append(data or "версии недоступны")
        self.set_status("Версии движков выведены в диагностику", OK_COLOR)
        p.deleteLater()

    def copy_report(self):
        """4.9: асинхронное получение отчёта через QProcess, без блокировки GUI."""
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.MergedChannels)
        modifier = getattr(p, "setCreateProcessArgumentsModifier", None)
        if os.name == "nt" and modifier:
            modifier(hide_console)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUTF8", "1")
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(BASE)
        self._report_buf = []
        p.readyReadStandardOutput.connect(lambda: self._report_buf.append(bytes(p.readAllStandardOutput())))
        p.finished.connect(lambda *_: self._report_done(p))
        p.errorOccurred.connect(lambda e: self.set_status(f"Не удалось получить отчёт: {p.errorString()}", ERR_COLOR))
        p.start(PY, [CLI, "--report", "--redact"])

    def _report_done(self, p):
        data = b"".join(self._report_buf).decode("utf-8", errors="replace").strip()
        self._report_buf = []
        QGuiApplication.clipboard().setText(data or "отчёт пуст")
        self.set_status("Отчёт скопирован в буфер обмена: вставьте его в issue")
        p.deleteLater()

    def update_engines(self):
        busy = self.dl is not None or self.upd is not None or self.info is not None \
               or (self.thumbs is not None and self.thumbs.proc is not None)  # 10: не обновлять при активных процессах
        if busy:
            self.set_status("Идёт загрузка, получение сведений или обновление: подождите", HINT_COLOR, hold=True)
            return
        p = self.upd = QProcess(self)
        p.setProcessChannelMode(QProcess.MergedChannels)
        modifier = getattr(p, "setCreateProcessArgumentsModifier", None)
        if os.name == "nt" and modifier:
            modifier(hide_console)
        p.finished.connect(lambda code, _s: self.engines_done(code))
        p.errorOccurred.connect(lambda e: self.engines_done(1) if e == QProcess.FailedToStart else None)
        p.finished.connect(p.deleteLater)
        self.upd_btn.setEnabled(False)
        self.set_status("Обновляю yt-dlp и gallery-dl…")
        p.start(PY, ["-m", "pip", "install", "-U", "yt-dlp[default]", "yt-dlp-ejs", "gallery-dl"])

    def engines_done(self, code):
        self.upd = None
        self.upd_btn.setEnabled(True)
        try:
            from importlib.metadata import version
            v = f"yt-dlp {version('yt-dlp')}, gallery-dl {version('gallery-dl')}"
        except Exception:
            v = ""
        msg = ("Движки обновлены: " + v) if code == 0 else "Не удалось обновить движки (сеть или pip)"
        self.append(msg)
        self.set_status(msg, OK_COLOR if code == 0 else ERR_COLOR, hold=True)

    def gal_size_relabel(self):
        names = {"s": L("Мелкие", "Small"), "m": L("Средние", "Medium"), "l": L("Крупные", "Large")}
        self.gal_size.setToolTip(L("Размер плиток", "Tile size"))
        for i in range(self.gal_size.count()):
            self.gal_size.setItemText(i, names[self.gal_size.itemData(i)])

    def on_gal_size(self, _i):
        key = self.gal_size.currentData()
        self.gal_list.set_tile_size(key)
        save_cfg(tile_size=key)

    def retranslate(self):
        for cls in (TLabel, TButton, TCheck):
            for w in self.findChildren(cls):
                w.retr()
        self.url.setPlaceholderText(tr("Вставьте ссылку на видео, аудио или галерею"))
        self.type.setItemText(0, tr("Видео"))
        self.type.setItemText(1, tr("Аудио"))
        self.open_btn.setText(tr("Открыть папку"))
        self.gal_size_relabel()
        self.folder_act.setText(tr("Изменить папку загрузок…"))
        self.head.set_theme(self.dark)
        self.head.retranslate()
        if self.jobs:
            self.refresh_list()
        self.gal_relabel()

    def toggle_lang(self):
        i18n.set_lang("ru" if i18n.LANG == "en" else "en")
        save_cfg(lang=i18n.LANG)
        self.retranslate()

    def toggle_theme(self):
        self.dark = not self.dark
        apply_theme(QApplication.instance(), self.dark)
        save_cfg(theme="dark" if self.dark else "light")
        self.pl_label.setStyleSheet(f"color:{HINT_COLOR};")
        self.env_note.setStyleSheet(f"color:{HINT_COLOR};")
        self.bar.setStyleSheet(GREEN_BAR if self.bar.styleSheet() else "")
        for w in self.findChildren(QWidget):  # виджеты со своим стилем кэшируют палитру: перечитываем
            st = w.styleSheet()
            if st:
                w.setStyleSheet("")
                w.setStyleSheet(st)
        self.retranslate()

    def run_selftest(self):
        if self.dl is not None or self.st is not None:
            self.set_status("Идёт загрузка или проверка: подождите", HINT_COLOR, hold=True)
            return
        p = self.st = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        env.insert("PYTHONUTF8", "1")
        p.setProcessEnvironment(env)
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.setWorkingDirectory(BASE)
        modifier = getattr(p, "setCreateProcessArgumentsModifier", None)
        if os.name == "nt" and modifier:
            modifier(hide_console)
        p.finished.connect(lambda code, _s, pr=p: self.selftest_done(pr))
        p.errorOccurred.connect(lambda e, pr=p: self.selftest_done(pr) if e == QProcess.FailedToStart else None)
        p.finished.connect(p.deleteLater)
        self.log.clear()
        self.st_btn.setEnabled(False)
        self.set_status("Проверяю сеть: до минуты…")
        p.start(PY, ["-u", CLI, "--selftest"])

    def selftest_done(self, p):
        if p is not self.st:
            return
        self.st = None
        self.st_btn.setEnabled(True)
        out = bytes(p.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        if not out:
            self.set_status("Не удалось выполнить проверку сети", ERR_COLOR, hold=True)
            return
        for line in out.splitlines():
            self.append(line)
        QGuiApplication.clipboard().setText(out)
        self.set_status("Результат скопирован в буфер обмена: вставьте его в issue", OK_COLOR, hold=True)

    def after_info(self):
        if getattr(self, "want_add", False):
            self.want_add = False
            if self.info_done_url == self.url.text().strip():
                self.add_job()

    def check_env(self):
        miss = [n for n in ("ffmpeg.exe", "ffprobe.exe", "ciadpi.exe")
                if not os.path.exists(os.path.join(BASE, "bin", n))]
        notes = []
        if miss:
            notes.append("нет в bin: " + ", ".join(miss))
        if not (shutil.which("deno") or os.path.exists(os.path.join(BASE, "bin", "deno.exe"))):
            notes.append("не найден Deno (нужен для YouTube)")
        if notes:
            self.env_note.setText("Внимание: " + "; ".join(notes))
        self.env_note.setVisible(bool(notes))

    def open_folder(self):
        base = downloads_dir()
        d = os.path.join(base, self.last_sub) if self.last_sub else base
        if not os.path.isdir(d):
            d = base
        os.makedirs(d, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def closeEvent(self, event):
        if self.upd is not None:  # 12: не закрывать окно во время обновления движков
            self.set_status("Дождитесь завершения обновления движков", HINT_COLOR, hold=True)
            event.ignore()
            return
        self.info_timer.stop()
        self.kill_tree(self.info)
        self.kill_tree(self.dl)
        self.kill_tree(self.st)
        self.thumbs.stop()
        event.accept()


def main():
    if os.name == "nt":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RouteDL.App")  # иконка в панели задач
    app = QApplication(sys.argv)
    cfg = load_cfg()
    i18n.set_lang(cfg.get("lang") or ("ru" if QLocale.system().name().startswith("ru") else "en"))
    apply_theme(app, cfg.get("theme") != "light")
    w = Window()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
