"""RouteDL: окно с очередью загрузок поверх консольного ядра routedl_cli.py.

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
import sys
import time
import codecs
from collections import deque

from PySide6.QtCore import QLocale, QSize, Qt, QProcess, QSignalBlocker, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QPalette, QPixmap, QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

from routedl_icon import application_icon, draw_icon
import routedl_theme as th
import routedl_i18n as i18n
from routedl_art import icon
from routedl_config import load_cfg, save_cfg, downloads_dir
from routedl_dialogs import HistoryDialog, SettingsDialog, audio_formats
from routedl_jobs import FINISHED, MEDIA, PENDING, queue_items, restore_job
from routedl_paths import get_data_dir, data_path
from routedl_qprocess import PY_FLAGS, child_process, stop_tree
from routedl_storage import append_record, load_json, save_json
from routedl_stream import NOT_FOUND, RATE_LIMIT, is_error_line, progress_fields
from routedl_widgets import (CheckBox, ChoiceBox, DropArea, FormatSwitch, LinkEdit, PathLabel, media_list,
                             media_row, plain_tip, set_media_item)
import routedl_gsel as gs
import routedl_gname as gn
import routedl_gthumb as gt
import routedl_ggrid as _gg
import routedl_gurl as gurl
import routedl_ghead as gh
import routedl_gact as ga
from routedl_gthumbmgr import ThumbManager
from routedl_gtile import GalList
from routedl_i18n import L, tr, tr_line
from routedl_gurl import valid_url

BASE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(BASE, "routedl_cli.py")
ENGINE = os.path.join(BASE, "routedl_engine.py")


class TLabel(QLabel):
    """QLabel помнит исходный (русский) текст и переводится при смене языка."""
    def __init__(self, text=""):
        super().__init__()
        self.src = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)

    def setText(self, text):
        self.src = text
        self.retr()

    def retr(self):
        super().setText(tr(self.src))


class MediaLabel(TLabel):
    """Длинные названия с сайта не должны сдвигать кнопки за край окна."""
    external = False

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text):
        self.external = False
        super().setText(text)

    def set_media(self, text):
        self.external = True
        self.src = text
        self.retr()

    def retr(self):
        if self.external:
            title = self.fontMetrics().elidedText(self.src, Qt.TextElideMode.ElideRight, max(1, self.width()))
            QLabel.setText(self, title)
            self.setAccessibleName(self.src)
            self.setToolTip(plain_tip(self.src) if title != self.src else "")
        else:
            self.setAccessibleName("")
            self.setToolTip("")
            super().retr()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.external:
            self.retr()


class TButton(QPushButton):
    def __init__(self, text=""):
        super().__init__()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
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


class TCheck(CheckBox):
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


def in_launcher():
    """При запуске через RouteDL.exe интерпретатор работает в процессе приложения."""
    return (os.name == "nt"
            and os.path.normcase(os.path.dirname(sys.executable)) == os.path.normcase(BASE)
            and os.path.normcase(sys.prefix) == os.path.normcase(os.path.join(BASE, "runtime", "python")))


def child_python():
    """Загрузчикам нужен консольный python.exe, даже когда окно открыто через RouteDL.exe."""
    if in_launcher():
        return os.path.join(sys.prefix, "python.exe")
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
ITEM_RE = re.compile(r"^\[download\]\s+Downloading item (\d+) of (\d+)")
FILE_RE = re.compile(r"^[A-Za-z]:\\")
HINT_COLOR = th.DARK["warn"]
OK_COLOR = th.DARK["ok"]
ERR_COLOR = th.DARK["err"]
GREEN_BAR = th.progress_qss(th.DARK)
NODES_WARNING = ("Резервные узлы принадлежат третьим лицам.\n\n"
                 "Оператор узла видит адрес назначения, а при HTTP может видеть и содержимое. "
                 "Используйте только общедоступные ссылки.\n\n"
                 "Повторить загрузку через них один раз?")


EXPLAIN = [
    (r"not a bot|Sign in to confirm you", "Сайт просит подтвердить, что вы не бот. Подождите несколько минут или смените сеть: вход в аккаунт RouteDL не поддерживает."),
    (r"age.restricted|confirm your age", "Ролик с ограничением по возрасту: без входа в аккаунт его не скачать, а RouteDL логины и cookies не использует."),
    (r"Private video", "Приватное видео: доступно только владельцу или по приглашению."),
    (r"members.only|Join this channel", "Видео только для участников канала."),
    (r"Video unavailable|video is unavailable|has been removed|no longer available", "Видео удалено или недоступно."),
    (r"not available in your country|blocked it in your country|geo.restrict", "Видео недоступно в вашем регионе."),
    (NOT_FOUND, "Файл или страница не найдены. Проверьте ссылку."),
    (RATE_LIMIT, "Сайт ограничил частоту запросов (429): подождите и повторите."),
    (r"requested format is not available", "Выбранное качество недоступно: выберите «Авто»."),
    (r"Premieres in|live event will begin|is upcoming", "Трансляция или премьера ещё не началась."),
    (r"ffmpeg.{0,40}not found|ffmpeg is not installed", "Не найден FFmpeg. Переустановите RouteDL или распакуйте архив заново."),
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
    except (TypeError, ValueError, OverflowError):
        return ""
    if sec < 0:
        return ""
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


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


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        cfg = load_cfg()
        self.dark = cfg.get("theme") != "light"
        self.clipboard_mode = cfg.get("clipboard", "off")
        self.history_enabled = cfg.get("history") is not False
        self.use_thumbs = gt.enabled(cfg)
        self.closing = False
        self.pending_info = False
        self.setWindowTitle("RouteDL")
        if self.windowIcon().isNull():
            self.setWindowIcon(application_icon())
        self.resize(*gh.START_SIZE)
        self.setMinimumSize(640, 380)
        self.setAcceptDrops(True)
        self.dl = None            # процесс текущей загрузки
        self.cur = None           # задание, которое сейчас качается
        self.run = {}             # состояние текущей загрузки: gallery, total, done, item
        self.jobs = []            # очередь: {url, args, title, sub, gallery, total, state}
        self.retry_job = None     # задание, которое можно повторить через резервные узлы
        self.info = None          # процесс получения сведений
        self.info_data = None
        self.info_error = None
        self.info_url = ""        # ссылка, для которой запрошены сведения
        self.info_for = ""        # ссылка запущенного запроса
        self.info_done_url = ""   # только для ссылки, по которой есть полные сведения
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
        self.status_color = None
        self.url_err = False      # B2.2: в статусе висит ошибка «ссылка не http(s)»
        self.status_idle = True   # C2: в статусе «Готов к работе»: статус и полоса места не занимают
        self.result_shown = False  # C2: итог последней загрузки на экране, полоса остаётся видимой
        self.bar_in_list = False   # C2: полоса стоит под шапкой галереи (идёт получение списка файлов)
        self.gallery_loading = False  # 3.2: идёт получение полного списка файлов галереи
        self.saved_gallery = None  # выбор на время запроса недостающих миниатюр
        self.compact = False
        self._clipboard_insert = False  # 9.4: программная вставка из буфера (не авто-запрашивать сведения)
        self.queue_paused = False  # 9.1: пауза очереди между заданиями

        root = QWidget()
        root.setObjectName("workspace")
        self.scroll = QScrollArea()
        self.scroll.setObjectName("workspaceScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(root)
        self.setCentralWidget(self.scroll)
        lay = QVBoxLayout(root)
        self.main_lay = lay
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(15)

        # шапка (C1, routedl_ghead): знак и имя, бейдж маршрута с popover, тема и язык
        self.route = gh.RouteInfo()
        self.head = gh.HeaderBar(QPixmap.fromImage(draw_icon(96)))
        self.badge = self.head.badge
        self.theme_btn = self.head.theme_btn
        self.lang_btn = self.head.lang_btn
        self.head.theme_clicked.connect(self.toggle_theme)
        self.head.lang_clicked.connect(self.toggle_lang)
        lay.addWidget(self.head)

        self._build_input(lay, cfg)
        self._build_content(lay, cfg)
        self._build_activity(lay)
        self._build_footer(lay, cfg)
        self._bind_actions()
        self.load_queue()
        self.check_env()
        self.retranslate()
        self.update_activity()
        self.on_clipboard()
        self.url.setFocus()

    def _build_input(self, lay, cfg):
        self.input_card = make_card()
        form = QVBoxLayout(self.input_card)
        form.setContentsMargins(16, 16, 16, 10)
        form.setSpacing(6)
        urow = QHBoxLayout()
        urow.setSpacing(12)
        self.url = LinkEdit()
        self.url.paste_requested.connect(self.paste_link)
        self.url.setObjectName("url")
        self.url.setAcceptDrops(False)  # перетаскивание обрабатывает всё окно
        self.url.setMaxLength(gurl.MAX_URL + 1)
        self.link_action = self.url.addAction(icon("link", th.DARK["text2"]), QLineEdit.ActionPosition.LeadingPosition)
        self.clear_link = self.url.addAction(icon("close", th.DARK["text2"]), QLineEdit.ActionPosition.TrailingPosition)
        self.clear_link.triggered.connect(self.url.clear)
        self.clear_link.setVisible(False)
        self.url.returnPressed.connect(self.add_job)
        self.url.textChanged.connect(self.on_url_changed)
        self.go = TButton("Вставить ссылку")
        self.go.setObjectName("primary")
        self.go.setMinimumSize(178, gh.FIELD_H + 4)
        self.go.setIconSize(QSize(25, 19))
        self.url.setMinimumHeight(gh.FIELD_H + 4)
        self.go.clicked.connect(self.add_job)
        urow.addWidget(self.url, 1)
        urow.addWidget(self.go)
        form.addLayout(urow)
        folder = QHBoxLayout()
        folder.setSpacing(8)
        folder.addSpacing(3)
        self.folder_icon = QLabel()
        folder.addWidget(self.folder_icon)
        self.path_label = PathLabel()
        self.path_label.set_path(downloads_dir(cfg))
        folder.addWidget(self.path_label, 1)
        self.change_folder = TButton("Изменить папку")
        self.change_folder.setObjectName("change")
        self.change_folder.setVisible(not os.environ.get("ROUTEDL_DOWNLOADS"))
        self.change_folder.clicked.connect(self.choose_folder)
        folder.addWidget(self.change_folder)
        form.addLayout(folder)
        self.env_note = TLabel()
        self.env_note.setWordWrap(True)
        self.env_note.hide()
        form.addWidget(self.env_note)
        lay.addWidget(self.input_card)

        self.retry = TButton("Повторить через резервные узлы…")
        self.retry.clicked.connect(self.retry_with_nodes)
        self.retry.setVisible(False)
        lay.addWidget(self.retry)
        self.resume = TButton("Продолжить восстановленную очередь")
        self.resume.clicked.connect(self.resume_queue)
        self.resume.setVisible(False)
        lay.addWidget(self.resume)

    def _build_content(self, lay, cfg):
        """Карточка содержимого: параметры зависят от полученных сведений."""
        self.content_card = make_card()
        cv = QVBoxLayout(self.content_card)
        cv.setContentsMargins(17, 14, 17, 14)
        cv.setSpacing(11)
        self.title_lbl = MediaLabel()
        self.title_lbl.setObjectName("title")
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.meta = MediaLabel()
        self.meta.setObjectName("secondary")
        self.meta.setWordWrap(True)
        self.meta.hide()
        self.gal_head = QHBoxLayout()  # C2: одна строка шапки; сюда же встают счётчик и кнопки выбора галереи
        self.gal_head.setSpacing(8)
        self.gal_head.addWidget(self.title_lbl, 1)
        cv.addLayout(self.gal_head)
        cv.addWidget(self.meta)
        self.list_slot = QVBoxLayout()  # C2: сюда встаёт полоса, пока идёт получение списка файлов
        self.list_slot.setContentsMargins(0, 0, 0, 0)
        cv.addLayout(self.list_slot)

        self.pl_row = QWidget()
        pl = QHBoxLayout(self.pl_row)
        pl.setContentsMargins(0, 0, 0, 0)
        self.pl_label = TLabel("")
        self.pl_label.setWordWrap(True)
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
        self.type = FormatSwitch()
        self.type.currentIndexChanged.connect(self.on_type_changed)
        row.addWidget(self.type)
        self.gal_head.addWidget(self.type_row)

        self.video_panel = QWidget()
        vp = QHBoxLayout(self.video_panel)
        vp.setContentsMargins(0, 0, 0, 0)
        vp.setSpacing(6)
        quality_label = TLabel("Качество:")
        quality_label.setObjectName("secondary")
        vp.addWidget(quality_label)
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
            b.setObjectName("quality")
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
        ap.setSpacing(10)
        audio_info = QHBoxLayout()
        self.audio_src = TLabel("")
        self.audio_src.setObjectName("secondary")
        self.audio_src.setWordWrap(True)
        audio_info.addWidget(self.audio_src, 1)
        self.audio_hint = TLabel("")
        self.audio_hint.setWordWrap(True)
        audio_info.addWidget(self.audio_hint)
        ap.addLayout(audio_info)
        self.audio_fmt = ChoiceBox()
        for val, label in audio_formats():
            self.audio_fmt.addItem(label, val)
        self.audio_fmt.setCurrentIndex(max(0, self.audio_fmt.findData(cfg.get("audio_fmt", "auto"))))
        self.audio_fmt.currentIndexChanged.connect(self.update_audio_hint)
        options = QHBoxLayout()
        options.setSpacing(15)
        options.addWidget(self.audio_fmt, 1)
        self.cover = TCheck("Встроить обложку (MP3, M4A)")
        options.addWidget(self.cover)
        ap.addLayout(options)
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
        self.gal_size = ChoiceBox()
        for k in _gg.TILE_SIZES:
            self.gal_size.addItem("", k)
        self.gal_size.setVisible(False)
        for w_ in (self.gal_count, self.gal_all, self.gal_none):
            w_.setVisible(False)  # видны только при выборе файлов (refresh_gal)
        self.gal_controls = (self.gal_count, self.gal_size, self.gal_all, self.gal_none)
        for control in self.gal_controls:
            self.gal_head.addWidget(control)
        self.gal_second_line = QHBoxLayout()
        self.gal_second_line.setSpacing(6)
        gv.addLayout(self.gal_second_line)
        self.gal_warning = TLabel("")
        self.gal_warning.setWordWrap(True)
        self.gal_warning.hide()
        gv.addWidget(self.gal_warning)
        self.gal_list = GalList()  # плитки рисует TileDelegate, сетка следует за шириной окна (routedl_gtile)
        self.gal_list.setMinimumHeight(140)
        self.gal_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gal_list.itemClicked.connect(self.on_gal_click)
        gv.addWidget(self.gal_list, 1)
        self.gal_size_relabel()
        self.gal_size.setCurrentIndex(max(0, self.gal_size.findData(gt.tile_size(cfg))))
        self.gal_list.set_tile_size(self.gal_size.currentData())
        self.gal_size.currentIndexChanged.connect(self.on_gal_size)
        self.gal_list.thumbs_toggled.connect(self.gal_size.setVisible)
        self.thumbs = ThumbManager(self.gal_list, PY, CLI, get_data_dir(), self.kill_tree)  # 11: кэш в data dir
        self.gal_hint = TLabel("")
        self.gal_hint.setWordWrap(True)
        gv.addWidget(self.gal_hint)
        cv.addWidget(self.gal_card, 1)
        self.gal_card.setVisible(False)

    def _build_activity(self, lay):
        """Очередь и ход загрузки. Кнопка возобновления доступна и между заданиями."""
        self.activity_card = make_card()
        av = QVBoxLayout(self.activity_card)
        av.setContentsMargins(16, 12, 16, 13)
        av.setSpacing(8)
        self.q_box = QWidget()
        qv = QVBoxLayout(self.q_box)
        qv.setContentsMargins(0, 0, 0, 0)
        qv.setSpacing(6)
        qhead = QHBoxLayout()
        qhead.setSpacing(6)
        qtitle = TLabel("Очередь")
        qtitle.setObjectName("title")
        self.job_count = QLabel()
        self.job_count.setObjectName("counter")
        self.pause_btn = TButton("Пауза")
        self.pause_btn.setObjectName("quiet")
        self.pause_btn.setToolTip("Приостановить очередь: текущая загрузка завершится, следующая не запустится")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.pause_btn.hide()
        self.rm_btn = TButton("Убрать выбранное")
        self.rm_btn.setObjectName("quiet")
        self.rm_btn.setToolTip("Ожидающее убирается из очереди, текущая загрузка отменяется")
        self.rm_btn.clicked.connect(self.remove_selected)
        self.clear_btn = TButton("Очистить завершённые")
        self.clear_btn.setObjectName("quiet")
        self.clear_btn.setToolTip("Очистить завершённые")
        self.clear_btn.clicked.connect(self.clear_done)
        qhead.addWidget(qtitle)
        qhead.addWidget(self.job_count, 0, Qt.AlignmentFlag.AlignVCenter)
        qhead.addStretch(1)
        qhead.addWidget(self.pause_btn)
        qhead.addWidget(self.rm_btn)
        qhead.addWidget(self.clear_btn)
        qv.addLayout(qhead)
        self.qlist = media_list()
        self.qlist.currentRowChanged.connect(lambda row: self.rm_btn.setEnabled(row >= 0))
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
        status_row = QHBoxLayout()
        status_row.addWidget(self.status, 1)
        pv.addLayout(status_row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setVisible(False)
        self.cancel = TButton("Отмена")
        self.cancel.setObjectName("danger")
        self.cancel.setToolTip("Отменить текущую загрузку (очередь продолжится)")
        self.cancel.clicked.connect(self.stop)
        self.cancel.setEnabled(False)
        status_row.addWidget(self.cancel)
        self.bar_row = QHBoxLayout()
        self.bar_row.addWidget(self.bar, 1)
        pv.addLayout(self.bar_row)
        av.addWidget(self.prog_card)
        self.prog_card.setVisible(False)
        lay.addWidget(self.activity_card)
        self.activity_card.setVisible(False)

    def _build_footer(self, lay, cfg):
        space = QWidget()
        rest = QVBoxLayout(space)
        rest.setContentsMargins(0, 0, 0, 0)
        self.empty = DropArea()
        rest.addWidget(self.empty)
        lay.addWidget(space, 1)
        self.spacer_idx = lay.indexOf(space)

        self.open_btn = QToolButton()
        self.open_btn.setText("Открыть папку")
        self.open_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.open_btn.clicked.connect(self.open_folder)
        menu = QMenu(self.open_btn)
        self.folder_act = menu.addAction("Изменить папку загрузок…", self.choose_folder)
        self.folder_act.setEnabled(not os.environ.get("ROUTEDL_DOWNLOADS"))
        self.open_btn.setMenu(menu)

        # диагностика: свёрнута по умолчанию, раскрывается сама при сбое
        self.diag_btn = TButton("Диагностика")
        self.diag_btn.setCheckable(True)
        self.diag_btn.toggled.connect(self.toggle_diag)
        drow0 = QHBoxLayout()
        drow0.setSpacing(4)
        drow0.addWidget(self.diag_btn)
        self.settings_btn = TButton("Настройки")
        self.settings_btn.clicked.connect(self.show_settings)
        self.hist_btn = TButton("История")
        self.hist_btn.clicked.connect(self.show_history)
        drow0.addWidget(self.hist_btn)
        drow0.addWidget(self.settings_btn)
        for btn in (self.diag_btn, self.settings_btn, self.hist_btn):
            btn.setObjectName("toolbar")
            btn.setIconSize(QSize(24, 18))
        drow0.addStretch(1)
        drow0.addWidget(self.open_btn)  # C2: «Открыть папку» всегда под рукой, в простое полоса скрыта
        lay.addLayout(drow0)
        self.diag_box = make_card()
        dv = QVBoxLayout(self.diag_box)
        dv.setContentsMargins(14, 12, 14, 14)
        dv.setSpacing(8)
        drow = QHBoxLayout()
        self.rep_btn = TButton("Отчёт")
        self.rep_btn.setToolTip("Скопировать отчёт без названий сайтов и времени запуска")
        self.rep_btn.clicked.connect(self.copy_report)
        self.upd = None
        self.upd_btn = TButton("Обновить движки")
        self.upd_btn.setToolTip("Проверить и установить новые версии yt-dlp и gallery-dl")
        self.upd_btn.clicked.connect(self.update_engines)
        self.st = None
        self.st_btn = TButton("Тест сети")
        self.st_btn.setToolTip("Проверить, какие сайты открываются напрямую и где помогает обход. Результат копируется в буфер")
        self.st_btn.clicked.connect(self.run_selftest)
        self.nodes = TCheck("Резервные узлы")
        self.nodes.setChecked(cfg.get("nodes") is True)
        self.nodes.setToolTip("Публичные серверы видят адрес сайта. Включайте только для общедоступных материалов.")
        drow.addWidget(self.rep_btn)
        drow.addWidget(self.upd_btn)
        drow.addWidget(self.st_btn)
        self.versions_btn = TButton("Версии")  # 10: показать версии движков
        self.versions_btn.clicked.connect(self.show_versions)
        for action in (self.rep_btn, self.upd_btn, self.st_btn, self.versions_btn):
            action.setObjectName("diagnostic")
        drow.addWidget(self.versions_btn)
        drow.addStretch(1)
        drow.addWidget(self.nodes)
        dv.addLayout(drow)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        self.log.setMinimumHeight(92)
        mono = QFont()
        mono.setFamilies(list(th.MONO_FONTS))
        mono.setStyleHint(QFont.Monospace)
        self.log.setFont(mono)
        dv.addWidget(self.log, 1)
        lay.addWidget(self.diag_box)
        self.diag_idx = lay.indexOf(self.diag_box)
        self.toggle_diag(False)

    def _bind_actions(self):
        self.info_timer = QTimer(self)
        self.info_timer.setSingleShot(True)
        self.info_timer.timeout.connect(self.fetch_info)

        self.update_audio_hint()
        self.clip = QGuiApplication.clipboard()
        self.clip.dataChanged.connect(self.on_clipboard)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.focus_link)
        QShortcut(QKeySequence("Ctrl+V"), self, activated=self.paste_link)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self.show_history)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.show_settings)
        QShortcut(QKeySequence("Ctrl+A"), self.gal_list, activated=self.gal_select_all,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self.gal_invert)
        QShortcut(QKeySequence("Delete"), self.qlist, activated=self.remove_selected,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

    # ---------- карточки ----------
    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < 826
        if compact == self.compact:
            return
        self.compact = compact
        margins = (14, 12, 14, 12) if compact else (24, 20, 24, 16)
        self.main_lay.setContentsMargins(*margins)
        self.update_spacing()
        self.rm_btn.setText("Убрать" if compact else "Убрать выбранное")
        self.clear_btn.setText("Очистить" if compact else "Очистить завершённые")
        self.gal_list.setMinimumHeight(122 if compact else 140)
        # На узком экране не сжимаем заголовок галереи до колонки из нескольких слов.
        source, target = self.gal_head, self.gal_second_line
        if not compact:
            source, target = target, source
        for control in self.gal_controls:
            source.removeWidget(control)
            target.addWidget(control, int(compact and control is self.gal_count))
            control.setVisible(self.gallery and self.gsel is not None and self.gsel.selectable
                               and (control is not self.gal_size or self.gal_list.thumbs_on))

    def toggle_diag(self, on):
        self.diag_box.setVisible(on)
        self.update_stretch()
        if on:
            QTimer.singleShot(0, self.scroll_to_diagnostics)

    def scroll_to_diagnostics(self):
        if not self.closing and self.diag_btn.isChecked():
            self.scroll.ensureWidgetVisible(self.diag_box, 0, 12)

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
        self.empty.parentWidget().setVisible(bool(s))
        self.empty.setVisible(bool(s) and not self.jobs and self.content_card.isHidden())
        self.update_spacing()

    def update_spacing(self):
        # При трёх заданиях и выборе аудио оставляем нижние кнопки в пределах 720 px.
        self.main_lay.setSpacing(10 if self.compact else 12 if self.jobs else 15)

    def update_activity(self):
        """C2: область активности занимает место, только если есть задания, загрузка или сообщение статуса."""
        if getattr(self, "prog_card", None) is None:
            return
        st = ga.activity_state(len(self.jobs), self.dl is not None, self.status_idle)
        self.q_box.setVisible(st["queue"])
        self.prog_card.setVisible(st["strip"])
        self.activity_card.setVisible(st["visible"])
        self.cancel.setVisible(self.dl is not None)
        self.bar.setVisible(self.bar_in_list or self.dl is not None or self.result_shown)
        self.update_stretch()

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
    def set_status(self, text, color=None, hold=False, *, progress=False):
        now = time.monotonic()
        if progress and (now < self.hold_until or self.cancelled):
            return
        self.hold_until = now + 4 if hold else 0
        self.url_err = False
        self.status_idle = text == "Готов к работе"
        self.status.setText(text)
        role = {OK_COLOR: "ok", ERR_COLOR: "err", HINT_COLOR: "warn"}.get(color)
        if role != self.status_color:
            self.status_color = role
            self.status.setStyleSheet(f"color:{color};" if color else "")
        if not progress or self.prog_card.isHidden():
            self.update_activity()

    def append(self, line):
        self.log.appendPlainText(gurl.redact_links(tr_line(line)))

    def update_go(self, *_):
        url = self.url.text().strip()
        ready = bool(url) and url == self.info_done_url and valid_url(url)
        checking = self.info is not None and self.info_for == url and not ready
        self.clear_link.setVisible(bool(self.url.text()))
        blocked = ready and not self.pl_row.isHidden() and not self.pl_check.isChecked()
        self.go.setEnabled(not blocked and not checking and not self.gallery_loading)
        symbol = "download"
        if not url:
            self.go.setText("Вставить ссылку")
            symbol = "paste"
        elif self.gallery_loading:
            self.go.setText("Получаю список файлов…")
            symbol = "refresh"
        elif checking:
            self.go.setText("Проверяю…")
            symbol = "refresh"
        elif not ready:
            self.go.setText("Проверить ссылку")
            symbol = "search"
        elif self.gallery and self.gsel is not None:
            self.go.setText(self.gsel.button_text())
            self.go.setEnabled(self.gsel.button_enabled())
        elif self.gallery and self.total:
            self.go.setText(f"Скачать {self.total} файлов")
        else:
            self.go.setText("Скачать")
        self.go.setIcon(icon(symbol, "#FFFFFF"))
        self.go.setToolTip("Скачать. Несколько ссылок встанут в очередь и пойдут по одной"
                           if ready else self.go.src)
        self.content_card.setVisible(ready or checking or self.gallery_loading or self.bar_in_list)
        self.refresh_gal()

    # ---------- полоса прогресса ----------
    def bar_plain(self):
        if self.bar.styleSheet():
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
        if self.bar.styleSheet() != GREEN_BAR:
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
        job = self.jobs[index]
        progress = ""
        if job["state"] == "run":
            if self.run.get("item"):
                progress = L("Трек {} из {}", "Track {} of {}").format(*self.run["item"])
            elif self.run.get("gallery") and self.run.get("total"):
                progress = L("Файлов: {} из {}", "Files: {} of {}").format(self.run["done"], self.run["total"])
            elif self.run.get("pct") is not None:
                progress = f'{self.run["pct"]:.1f}%'
        set_media_item(self.qlist.item(index), media_row(job, progress))

    def refresh_list(self):
        count = len(self.jobs)
        while self.qlist.count() > count:
            self.qlist.takeItem(self.qlist.count() - 1)
        for i in range(count):
            if i == self.qlist.count():
                self.qlist.addItem(QListWidgetItem())
            self.update_job_row(i)
        rh = self.qlist.sizeHintForRow(0) if self.jobs else 0
        self.qlist.setFixedHeight(ga.queue_height(count, rh if rh > 0 else 50, 2 * self.qlist.frameWidth()))
        self.job_count.setText(str(count))
        self.resume.setVisible(any(j["state"] == "restored" for j in self.jobs))
        self.rm_btn.setEnabled(self.qlist.currentRow() >= 0)
        self.clear_btn.setEnabled(any(j["state"] in FINISHED for j in self.jobs))
        if self.retry_job is not None and self.retry_job not in self.jobs:
            self.retry.hide()
            self.retry_job = None
        if not count:
            self.queue_paused = False
            if self.result_shown or self.status.src.startswith("Восстановлена очередь:"):
                self.result_shown = False
                self.set_status("Готов к работе")
            self.retry.hide()
            self.retry_job = None
        self.update_activity()
        self.save_queue()
        self.update_pause_btn()

    def save_queue(self):
        """Ожидающие и идущее задания пишутся в queue.json: после сбоя или закрытия очередь не теряется."""
        items = queue_items(self.jobs)
        if items == self.saved_q:
            return
        if not save_json(QUEUE, items):
            self.append(f"Не удалось сохранить очередь: {QUEUE}")
            self.set_status("Не удалось сохранить очередь на диск", ERR_COLOR, hold=True)
            return
        self.saved_q = items

    def load_queue(self):
        data = load_json(QUEUE, [])
        self.jobs = [job for record in data if (job := restore_job(record, CLI)) is not None]
        self.saved_q = queue_items(self.jobs)
        if len(data) != len(self.jobs):
            self.append("Пропущены некорректные записи очереди")
        if self.jobs:
            self.refresh_list()
            self.set_status(f"Восстановлена очередь: заданий {len(self.jobs)}. Продолжить или убрать лишнее.",
                            HINT_COLOR, hold=True)

    def resume_queue(self, *_):
        self.queue_paused = False
        self.resume.setVisible(False)
        for j in self.jobs:
            if j["state"] == "restored":
                j["state"] = "wait"
        self.refresh_list()
        self.pump()

    def node_args(self):
        # Выбор фиксируется при добавлении, в том числе при последующем восстановлении.
        return ["--nodes" if self.nodes.isChecked() else "--no-nodes"]

    def build_job(self):
        url = self.url.text().strip()
        if not valid_url(url):
            self.set_status("Вставьте ссылку, начинающуюся с http:// или https://", ERR_COLOR)
            self.url_err = True
            return None
        if not os.path.exists(CLI):
            self.set_status(f"Не найден {CLI}", ERR_COLOR)
            return None
        args = ["-u", CLI, url, *self.node_args()]
        if self.info_done_url == url and (self.info_data or {}).get("tool") in ("yt", "gallery"):
            args += ["--tool", self.info_data["tool"]]
        audio = not self.gallery and self.type.currentIndex() == 1
        if audio:
            fmt, _ = self.audio_choice()
            args += ["--audio", fmt]
            if self.cover.isChecked() and fmt in ("mp3", "m4a"):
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
        title = str((self.info_data or {}).get("title") or gurl.display_url(url))
        title = " ".join(gurl.redact_links(title).split())[:300] or gurl.display_url(url)[:300]
        if self.gallery:
            title = "Галерея" + (f" ({gs.files_word(total)})" if total else "") + ": " + gurl.display_url(url)[:80]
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
        if not url:
            self.paste_link()
            return
        if valid_url(url) and url != self.info_done_url:
            # «Проверить ссылку» не должно запускать загрузку до выбора параметров.
            self.info_timer.start(0)
            return
        job = self.build_job()
        if job is None:
            return
        dup = next((k for k, j in enumerate(self.jobs)
                    if j["args"] == job["args"] and j["state"] in PENDING), None)
        if dup is not None:
            self.qlist.setCurrentRow(dup)
            self.set_status("Эта ссылка с такими же настройками уже в очереди (строка выделена)", HINT_COLOR, hold=True)
            return
        self.jobs.append(job)
        self.refresh_list()
        self.qlist.scrollToBottom()
        self.url.selectAll()
        self.pump()

    def pump(self):
        """Запускает следующее ожидающее задание, если ничего не качается."""
        if self.closing or self.dl is not None or self.queue_paused or self.upd is not None or self.st is not None:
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
        has_jobs = any(j["state"] in ("wait", "run") for j in self.jobs)
        if not has_jobs:
            self.queue_paused = False
        self.pause_btn.setVisible(has_jobs)
        self.pause_btn.setText("Продолжить" if self.queue_paused else "Пауза")
        self.pause_btn.setIcon(icon("play" if self.queue_paused else "pause", th.tokens(self.dark)["text2"]))
        self.pause_btn.setToolTip("Продолжить очередь" if self.queue_paused else
                                  "Приостановить очередь: текущая загрузка завершится, следующая не запустится")

    def launch(self, job):
        self.cur = job
        self.thumbs.pause()
        job["state"] = "run"
        self.result_shown = False
        self.place_bar(False)
        self.retry.hide()
        self.retry_job = None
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
        self.scroll.ensureWidgetVisible(self.prog_card, 0, 16)
        self.append("> routedl_cli.py " + " ".join(job["args"][2:]))
        self.dl.start(PY, PY_FLAGS + job["args"])

    def stop(self):
        if self.dl is not None and not self.cancelled:
            self.cancelled = True
            self.cancel.setEnabled(False)
            self.set_status("Отмена…")
            self.kill_tree(self.dl)

    def remove_selected(self, *_):
        self.remove_job_row(self.qlist.currentRow())

    def clear_done(self, *_):
        self.jobs = [j for j in self.jobs if j["state"] in PENDING]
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
        menu.addAction(tr("Открыть папку"), lambda: self.open_folder(sub=j["sub"]))
        menu.addAction(tr("Скопировать ссылку"), lambda: QGuiApplication.clipboard().setText(j["url"]))
        menu.addSeparator()
        if row > 0 and j["state"] != "run" and self.jobs[row - 1]["state"] != "run":
            menu.addAction(tr("Переместить вверх"), lambda: self.move_job(row, -1))
        if row < len(self.jobs) - 1 and j["state"] != "run" and self.jobs[row + 1]["state"] != "run":
            menu.addAction(tr("Переместить вниз"), lambda: self.move_job(row, 1))
        menu.addSeparator()
        menu.addAction(tr("Удалить из очереди"), lambda: self.remove_job_row(row))
        menu.exec(self.qlist.viewport().mapToGlobal(pos))
        menu.deleteLater()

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
            args = [x for x in j["args"] if x not in ("--nodes", "--no-nodes")] + ["--nodes"]
            nj = dict(j, args=args, state="wait", title=j["title"] + " (через узлы)")
            self.retry.setVisible(False)
            self.retry_job = None
            self.jobs.append(nj)
            self.refresh_list()
            self.pump()

    # ---------- буфер обмена и ссылка ----------
    def focus_link(self):
        self.url.setFocus()
        self.url.selectAll()

    def accept_link(self, text):
        url = gurl.normalize_url(text)
        if not valid_url(url):
            return False
        self.url.setText(url)
        self.focus_link()
        if not self.info and self.info_done_url != url:
            self.info_timer.start(0)
        return True

    def paste_link(self):
        if not self.accept_link(self.clip.text()):
            self.set_status("В буфере обмена нет подходящей ссылки", HINT_COLOR, hold=True)
            self.url_err = True
            self.focus_link()

    @staticmethod
    def dropped_link(mime):
        if mime.hasUrls():
            urls = mime.urls()
            if len(urls) != 1 or urls[0].isLocalFile():
                return ""
            return urls[0].toString(QUrl.ComponentFormattingOption.FullyEncoded)
        return gurl.normalize_url(mime.text())

    def dragEnterEvent(self, event):
        if valid_url(self.dropped_link(event.mimeData())):
            self.empty.highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.empty.highlight(False)
        event.accept()

    def dropEvent(self, event):
        self.empty.highlight(False)
        if self.accept_link(self.dropped_link(event.mimeData())):
            event.acceptProposedAction()
        else:
            event.ignore()

    def on_clipboard(self):
        mode = self.clipboard_mode
        if self.closing or mode not in ("insert", "full"):
            return
        text = (self.clip.text() or "").strip()
        if not valid_url(text):
            return
        cur = self.url.text().strip()
        if cur and cur != self.last_clip:
            return
        self._clipboard_insert = mode == "insert"
        try:
            self.url.setText(text)
        finally:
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
        self.info_timer.stop()
        self.pending_info = False
        url = _text.strip()
        if self.saved_gallery and url != self.saved_gallery[0]:
            self.saved_gallery = None
        if url != self.last_clip:
            self.last_clip = ""
        if self.url_err or (self.result_shown and self.dl is None):
            self.set_status("Готов к работе")
        if (self.info_for or self.info_url or self.gallery_loading or self.result_shown) and url != self.info_for:
            self.invalidate_info()
        else:
            self.update_go()
        if not self._clipboard_insert and valid_url(gurl.normalize_url(url)) and url != self.info_url:
            self.info_timer.start(650)

    # ---------- сведения о ссылке ----------
    def invalidate_info(self):
        # Сначала отвязываем процесс: сигналы после kill не должны затронуть новое поле.
        stale, self.info = self.info, None
        self.info_url = self.info_for = self.info_done_url = ""
        self.reset_info()
        self.kill_tree(stale)

    def reset_info(self):
        self.info_data = None
        self.info_error = None
        self.gallery_loading = False
        self.gallery = False
        self.total = 0
        self.gsel = None
        self.thumbs.stop()
        self.gal_list.clear()
        self.title_lbl.setText("")
        self.meta.setText("")
        self.meta.hide()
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
        self.type.group.button(0).setEnabled(video)
        self.type.group.button(1).setEnabled(audio)

    def fetch_info(self):
        if self.closing:
            return
        url = self.fix_url()
        self.info_timer.stop()
        if not valid_url(url):
            self.invalidate_info()
            return
        if url == self.info_url:
            return
        if self.upd is not None:
            self.pending_info = True
            return
        self.invalidate_info()
        self.info_url = self.info_for = url
        self.title_lbl.setText("Получаю информацию о ссылке…")
        self.type_row.hide()
        self.video_panel.hide()
        self.audio_panel.hide()
        args = ["-u", CLI, url, "--info", *self.node_args()]
        if self.use_thumbs:
            args.append("--with-thumbs")
        self.info = self.make_proc(args, info=True)
        self.update_go()
        self.info.start(PY, PY_FLAGS + args)

    def apply_info(self, d):
        if (self.info_for != self.url.text().strip() or not isinstance(d, dict)
                or d.get("tool") not in ("yt", "gallery")):
            return
        if d.get("tool") == "gallery" and d.get("complete") is False:
            # Промежуточное сообщение: галерея ещё считается, ждём полных сведений.
            self.info_data = d
            self.gallery_loading = True
            self.title_lbl.setText("Галерея изображений: считаю файлы…")
            self.update_go()
            return
        if d.get("tool") == "gallery":
            model = gs.GallerySel.from_info(d)
            if self.saved_gallery and self.saved_gallery[0] == self.info_for:
                _, _, previous = self.saved_gallery
                if model.selectable and model.sig == previous.sig and model.total == previous.total:
                    model.clear()
                    for index in previous.selected():
                        model.toggle(index)
                elif model.selectable:
                    model.clear()
                    self.set_status("Галерея изменилась: выберите файлы заново", HINT_COLOR, hold=True)
        else:
            if (not all(isinstance(d.get(key) or {}, dict) for key in ("audio", "playlist"))
                    or not isinstance(d.get("heights") or [], list)
                    or not isinstance((d.get("audio") or {}).get("codec") or "", str)):
                return
        self.saved_gallery = None
        self.gallery_loading = False
        self.info_data = d
        self.info_done_url = self.info_for  # сведения получены: не ждём завершения процесса
        if self.url_err:
            self.set_status("Готов к работе")
        if d.get("tool") != "yt":
            self.gallery = True
            self.gsel = model
            self.total = model.total
            warning = gs.name_warning(d.get("warnings"))
            self.gal_warning.setText(warning)
            self.gal_warning.setVisible(bool(warning))
            self.fill_gal()
            self.start_thumbnails()
            self.title_lbl.setText(ga.gallery_title(self.total) if self.total
                                   else "Галерея изображений (число файлов узнать не удалось)")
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
        title = str(d.get("title") or gurl.display_url(self.info_for))
        self.title_lbl.set_media(" ".join(gurl.redact_links(title).split())[:300])
        uploader = " ".join(gurl.redact_links(str(d.get("uploader") or "")).split())[:160]
        parts = [uploader, fmt_duration(d.get("duration"))]
        self.meta.set_media("  ·  ".join(p for p in parts if p))
        self.meta.setVisible(bool(self.meta.src))

        pl = d.get("playlist")
        if pl:
            self.pl_label.setText(f"Это плейлист: {pl.get('count', '?')} элементов. "
                                  f"Отметьте, если нужно скачать все.")
            self.pl_row.setVisible(True)
            self.update_go()
            return

        heights = [h for h in d.get("heights") or [] if type(h) is int and 0 < h <= 100000]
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
            source = audio.get("codec") or ""
            codec = CODEC_NAMES.get(source, source.upper()) if source else str(audio.get("ext") or "?").upper()
            if source.startswith("pcm"):
                codec = "WAV"
            abr = audio.get("abr")
            kbps = f" {abr} кбит/с" if type(abr) is int and 0 < abr <= 10 ** 6 else ""
            desc = f"Источник: {codec[:20]}{kbps}"
            if source:
                desc += ", без потерь" if codec in ("FLAC", "ALAC", "WAV") else ", сжатый (с потерями)"
            self.audio_src.setText(desc)
        self.audio_src.setVisible(bool(audio))
        if not heights and audio and not d.get("has_video"):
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
        audio = (self.info_data or {}).get("audio") or {}
        codec = audio.get("codec") or ""
        if audio and not codec:
            return "best", "исходный формат"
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
        self.cover.setEnabled(fmt in ("mp3", "m4a"))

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
    def start_thumbnails(self):
        urls = (self.info_data or {}).get("thumbs")
        if (not self.use_thumbs or not self.gsel or not self.gsel.selectable or not isinstance(urls, list)
                or len(urls) != self.gsel.total or not any(urls)
                or not all(url is None or valid_url(url) for url in urls)):
            return False
        self.thumbs.start(self.info_for, urls)
        if self.dl is not None or self.upd is not None:
            self.thumbs.pause()
        return True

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
        """Не показываем в подсказках параметры ссылки."""
        m = self.gsel
        if m is not None and m.selectable:
            names = gn.display_names(m.items, L("Изображение {}", "Image {}"))
            for i in range(min(self.gal_list.count(), len(names))):
                it = self.gal_list.item(i)
                it.setText(names[i])
                it.setToolTip(plain_tip(names[i] + "\n" + gurl.display_url(m.items[i])))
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
        self.gal_warning.setStyleSheet(f"color:{HINT_COLOR};")
        self.gal_hint.setVisible(bool(hint))
        self.update_stretch()

    def gal_changed(self):
        self.gal_style_items()
        self.update_go()

    def on_gal_click(self, item):
        if self.gsel is not None:
            row = self.gal_list.row(item)
            self.gsel.toggle(row)
            self._style_tile(row)  # 4.1: только одна плитка, не вся галерея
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
        p = child_process(self, info_offset=INFO_PORT_OFFSET if info else None)
        self.bufs[p] = []
        self.decoders[p] = codecs.getincrementaldecoder("utf-8")(errors="replace")
        p.readyReadStandardOutput.connect(lambda pr=p: self.on_output(pr))
        p.finished.connect(lambda code, _st, pr=p: self.on_finished(pr, code))
        p.errorOccurred.connect(lambda err, pr=p: self.on_error(pr, err))
        p.finished.connect(p.deleteLater)
        return p

    def kill_tree(self, p):
        stop_tree(p)

    # ---------- вывод ядра ----------
    def on_output(self, p):
        kind = "dl" if p is self.dl else "info" if p is self.info else None
        if kind is None or self.closing:
            p.readAllStandardOutput()
            return
        decoder = self.decoders.get(p)
        raw = bytes(p.readAllStandardOutput())
        data = decoder.decode(raw, final=False) if decoder else raw.decode("utf-8", errors="replace")
        # Большие JSON галерей приходят частями. Склеивать их нужно только один раз.
        parts = data.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        tail = self.bufs[p]
        for line in parts[:-1]:
            if tail:
                tail.append(line)
                line = "".join(tail)
                tail.clear()
            self.handle_line(kind, line)
        if parts[-1]:
            tail.append(parts[-1])

    def handle_line(self, kind, line):
        if not line.strip():
            return
        if line.startswith(INFO_PREFIX):
            if kind == "info":
                try:
                    self.apply_info(json.loads(line[len(INFO_PREFIX):]))
                except (ValueError, RecursionError):
                    pass
            return
        if line.startswith(EVENT_PREFIX):  # 6: структурированные события от CLI
            if kind == "dl":
                try:
                    self.on_dl_event(json.loads(line[len(EVENT_PREFIX):]))
                except (ValueError, RecursionError):
                    pass
            return
        pg = gs.parse_progress(line)
        if pg is not None:  # прогресс получения списка галереи: только в строку сведений, не в лог
            if kind == "info":
                self.on_list_progress(*pg)
            return
        if kind == "info" and is_error_line(line):
            self.info_error = explain(line[:4096]) or self.info_error
        if kind == "dl":
            # Совместимость с CLI без структурированного прогресса.
            fields = progress_fields(line)
            if fields:
                self.on_dl_event({"type": "progress", **fields})
                return
            rs = gs.parse_result(line)
            if rs is not None:
                self.run["result"] = rs  # итог по файлам от ядра
                return
            self.lines.append(line[:4096])
        if kind == "dl" and self.route.feed(line):
            self.head.set_route(self.route)
        r = self.run
        if kind == "dl" and r.get("gallery") and (FILE_RE.match(line) or line.startswith("# ")):
            r["done"] += 1  # скачанный файл или уже существующий («# путь»)
            if r["total"]:
                if r["done"] > self.bar.maximum():
                    self.bar.setMaximum(r["done"])
                self.bar.setValue(r["done"])
            self.set_status(f"Файлов: {r['done']}" + (f" из {r['total']}" if r["total"] else ""), progress=True)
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
                self.set_status(f"Конвертация в {label}: у длинных записей занимает несколько минут…", progress=True)
            elif line.startswith("[Merger]"):
                self.set_status("Склейка видео и звука…", progress=True)
            elif "30-секундный фрагмент" in line:
                self.set_status("Внимание: сайт отдаёт только 30-секундный фрагмент (трек платный или закрытый)",
                                HINT_COLOR, hold=True)
        self.append(line[:4096])

    def on_dl_event(self, ev):
        """Одно обновление полосы для CLI обоих поколений, с общим прогрессом плейлиста."""
        if not isinstance(ev, dict) or ev.get("type") != "progress" or self.cancelled:
            return
        pct = ev.get("percent")
        if type(pct) not in (int, float) or not 0 <= pct <= 100:
            return
        self.run["pct"] = pct
        item = self.run.get("item")
        parts = []
        if item:
            self.bar_overall(*item, pct / 100)
            parts.append(L("Трек {} из {}", "Track {} of {}").format(*item))
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(pct))
        parts.append(f"{pct:.1f}%")
        for key in ("total", "speed"):
            if ev.get(key):
                parts.append(str(ev[key]))
        if ev.get("eta"):
            parts.append(L("осталось {}", "remaining {}").format(ev["eta"]))
        self.set_status("  ·  ".join(parts), progress=True)
        self.update_job_row()

    def on_error(self, p, err):
        if err == QProcess.FailedToStart:
            if p is self.dl or p is self.info:
                self.append(f"Не удалось запустить {PY}: {p.errorString()}")
            self.on_finished(p, 1)  # при FailedToStart сигнал finished не приходит: сбрасываем состояние сами
            p.deleteLater()

    def on_finished(self, p, code):
        kind = "dl" if p is self.dl else "info" if p is self.info else None
        if isinstance(p, QProcess) and p.bytesAvailable():
            self.on_output(p)
        decoder = self.decoders.pop(p, None)
        rest = "".join(self.bufs.pop(p, []))
        if decoder is not None:
            rest += decoder.decode(b"", final=True)
        if kind is None or self.closing:
            return
        if rest.strip():
            self.handle_line(kind, rest)
        if kind == "info":
            self.info = None
            self.gallery_loading = False
            if self.info_for != self.url.text().strip():
                return
            if self.info_done_url != self.info_for or not self.info_data:
                if self.saved_gallery and self.saved_gallery[0] == self.info_for:
                    self.apply_info(self.saved_gallery[1])
                    self.set_status("Не удалось получить миниатюры. Выбор файлов сохранён.", HINT_COLOR, hold=True)
                    return
                reason = self.info_error
                self.invalidate_info()
                message = {2: "Эта ссылка не поддерживается",
                           3: "Нет интернета или не работает сеть: проверьте подключение"}.get(
                               code, reason or "Не удалось получить сведения. Проверьте ссылку и повторите.")
                if self.dl is None:
                    self.set_status(message, ERR_COLOR)
                    self.url_err = True
                else:
                    self.title_lbl.setText(message)
                    self.type_row.hide()
                    self.video_panel.hide()
                    self.audio_panel.hide()
                    self.content_card.show()
                    self.update_stretch()
            else:
                self.update_go()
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
            if job and self.url.text().strip() == job["url"]:
                self.invalidate_info()
                self.info_timer.start(0)
        else:
            state = "fail"
            self.finish_bar(False)
            self.diag_btn.setChecked(True)  # причина видна в логе
            if code == 7 and self.run.get("gallery") and self.run.get("result"):
                self.set_status("Галерея загружена частично. " + gs.result_text(self.run["result"]), HINT_COLOR)
            elif "резервные узлы выключены" in text:
                self.set_status("Сайт отказал по IP или стране. Можно попробовать резервные узлы.", HINT_COLOR)
                self.retry_job = job
                self.retry.setToolTip(plain_tip(gurl.redact_links(job["title"])) if job else "")
                self.retry.setVisible(True)
            elif code == 5:
                self.set_status("Не хватает места на диске: освободите место и повторите", ERR_COLOR)
            elif code == 4 and "папка загрузок недоступна" in text:
                self.set_status("Папка загрузок недоступна. Выберите другую папку.", ERR_COLOR)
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
        if not self.history_enabled:
            return
        path = data_path("history.jsonl")
        rec = {"time": time.strftime("%Y-%m-%d %H:%M"), "url": job.get("url", ""),
               "title": job.get("title", ""), "sub": job.get("sub", "video"), "state": state}
        if not append_record(path, rec):
            self.append("Не удалось записать историю загрузок")

    # ---------- папка, отчёт, окружение ----------
    def choose_folder(self):
        if os.environ.get("ROUTEDL_DOWNLOADS"):
            return
        d = QFileDialog.getExistingDirectory(self, tr("Папка загрузок"), downloads_dir())
        if not d:
            return
        if self.store_settings(downloads=os.path.normpath(d)):
            self.path_label.set_path(downloads_dir())

    def store_settings(self, **values):
        if save_cfg(**values):
            return True
        self.set_status("Не удалось сохранить настройки. Проверьте права на запись.", ERR_COLOR, hold=True)
        return False

    def show_settings(self, *_):
        dlg = SettingsDialog(self)
        try:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            vals = dlg.values()
        finally:
            dlg.deleteLater()
        if not self.store_settings(**vals):
            return
        self.clipboard_mode = vals["clipboard"]
        self.history_enabled = vals["history"]
        self.last_clip = ""
        self.path_label.set_path(downloads_dir())
        self.audio_fmt.setCurrentIndex(max(0, self.audio_fmt.findData(vals["audio_fmt"])))
        self.update_audio_hint()
        old_thumbs, self.use_thumbs = self.use_thumbs, gt.enabled(vals)
        with QSignalBlocker(self.gal_size):
            self.gal_size.setCurrentIndex(max(0, self.gal_size.findData(vals["tile_size"])))
        self.gal_list.set_tile_size(self.gal_size.currentData())
        if not self.use_thumbs:
            self.thumbs.stop()
        elif not old_thumbs and self.gallery and self.gsel and self.gsel.selectable and not self.start_thumbnails():
            self.saved_gallery = (self.info_for, self.info_data, self.gsel)
            self.info_url = ""
            self.fetch_info()
        self.set_status("Настройки сохранены", OK_COLOR, hold=True)

    def show_history(self, *_):
        dlg = HistoryDialog(self)
        dlg.exec()
        dlg.deleteLater()

    def _utility(self, button, args, callback):
        """Для отчёта, версий, обновления и теста сети. Буферы принадлежат конкретному запуску."""
        p = child_process(self, merge=False)
        button.setEnabled(False)

        def finish(code, *_):
            button.setEnabled(True)
            p.deleteLater()
            if self.closing:
                return
            data = bytes(p.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
            if code:
                error = bytes(p.readAllStandardError()).decode("utf-8", errors="replace").strip()
                self.append(error[-4000:] or p.errorString())
            callback(code, data)

        p.finished.connect(finish)
        p.errorOccurred.connect(lambda e: finish(1) if e == QProcess.FailedToStart else None)
        p.setProgram(PY)
        p.setArguments(PY_FLAGS + args)
        return p

    def show_versions(self, *_):
        self._utility(self.versions_btn, [CLI, "--versions"], self._versions_done).start()

    def _versions_done(self, code, data):
        if code or not data:
            self.set_status("Не удалось получить версии движков", ERR_COLOR, hold=True)
            return
        self.append(data)
        self.set_status("Версии движков выведены в диагностику", OK_COLOR, hold=True)

    def copy_report(self):
        self._utility(self.rep_btn, [CLI, "--report", "--redact"], self._report_done).start()

    def _report_done(self, code, data):
        if code or not data:
            self.set_status("Не удалось получить отчёт", ERR_COLOR, hold=True)
            return
        if data.startswith("отчёт пуст"):
            self.set_status("История запусков пока пуста", HINT_COLOR, hold=True)
            return
        self.clip.setText(data)
        self.set_status("Отчёт скопирован в буфер обмена: вставьте его в issue")

    def update_engines(self):
        if any(p is not None for p in (self.dl, self.upd, self.info, self.st)):
            self.set_status("Идёт загрузка, получение сведений или обновление: подождите", HINT_COLOR, hold=True)
            return
        self.thumbs.pause()
        self.upd = self._utility(self.upd_btn, [ENGINE, "--update"], self.engines_done)
        self.set_status("Обновляю yt-dlp и gallery-dl…")
        self.upd.start()

    def engines_done(self, code, data=""):
        self.upd = None
        self.upd_btn.setEnabled(True)
        self.thumbs.resume()
        msg = "Движки обновлены" if code == 0 else "Не удалось обновить движки (сеть или pip)"
        if not code and data:
            self.append("\n".join(data.splitlines()[-2:]))
        self.append(msg)
        self.set_status(msg, OK_COLOR if code == 0 else ERR_COLOR, hold=True)
        if self.pending_info:
            self.pending_info = False
            self.info_timer.start(0)
        self.pump()

    def gal_size_relabel(self):
        names = {"s": L("Мелкие", "Small"), "m": L("Средние", "Medium"), "l": L("Крупные", "Large")}
        self.gal_size.setToolTip(L("Размер плиток", "Tile size"))
        self.gal_size.setAccessibleName(self.gal_size.toolTip())
        for i in range(self.gal_size.count()):
            self.gal_size.setItemText(i, names[self.gal_size.itemData(i)])

    def on_gal_size(self, _i):
        key = self.gal_size.currentData()
        self.gal_list.set_tile_size(key)
        self.store_settings(tile_size=key)

    def retranslate(self):
        for cls in (TLabel, TButton, TCheck):
            for w in self.findChildren(cls):
                w.retr()
        self.url.setPlaceholderText(tr("Вставьте ссылку на видео, аудио или галерею"))
        self.url.setAccessibleName(self.url.placeholderText())
        self.clear_link.setToolTip(L("Очистить поле", "Clear link"))
        self.type.retranslate()
        self.empty.retranslate()
        for i, (_key, label) in enumerate(audio_formats()):
            self.audio_fmt.setItemText(i, label)
        self.audio_fmt.setAccessibleName(tr("Формат аудио"))
        self.open_btn.setText(tr("Открыть папку"))
        self.gal_size_relabel()
        self.folder_act.setText(tr("Изменить папку загрузок…"))
        self.head.set_theme(self.dark)
        self.head.retranslate()
        t = th.tokens(self.dark)
        self.link_action.setIcon(icon("link", t["text2"]))
        self.clear_link.setIcon(icon("close", t["text2"]))
        self.folder_icon.setPixmap(icon("folder", t["text2"]).pixmap(17, 17))
        for btn, name in ((self.open_btn, "open"), (self.change_folder, "pen"), (self.diag_btn, "diagnostics"),
                          (self.hist_btn, "history"), (self.settings_btn, "settings"), (self.rm_btn, "remove"),
                          (self.clear_btn, "check"), (self.resume, "play"), (self.cancel, "clear"),
                          (self.rep_btn, "copy"), (self.upd_btn, "refresh"), (self.versions_btn, "info")):
            role = "accent_text" if btn is self.change_folder else "err" if btn is self.cancel else "text2"
            btn.setIcon(icon(name, t[role]))
            if btn not in (self.diag_btn, self.settings_btn, self.hist_btn):
                btn.setIconSize(QSize(22, 16))
        if self.status_color:
            self.status.setStyleSheet(f"color:{t[self.status_color]};")
        self.env_note.setStyleSheet(f"color:{HINT_COLOR};")
        self.hist_btn.setToolTip(tr("История загрузок") + "  (Ctrl+H)")
        self.settings_btn.setToolTip(tr("Настройки") + "  (Ctrl+,)")
        self.update_go()
        if self.jobs:
            self.refresh_list()
        self.gal_relabel()

    def toggle_lang(self):
        i18n.set_lang("ru" if i18n.LANG == "en" else "en")
        self.store_settings(lang=i18n.LANG)
        self.retranslate()

    def toggle_theme(self):
        self.dark = not self.dark
        apply_theme(QApplication.instance(), self.dark)
        self.store_settings(theme="dark" if self.dark else "light")
        self.pl_label.setStyleSheet(f"color:{HINT_COLOR};")
        self.bar.setStyleSheet(GREEN_BAR if self.bar.styleSheet() else "")
        self.retranslate()

    def run_selftest(self):
        if self.dl is not None or self.st is not None or self.upd is not None:
            self.set_status("Идёт загрузка или проверка: подождите", HINT_COLOR, hold=True)
            return
        self.st = self._utility(self.st_btn, ["-u", CLI, "--selftest"], self.selftest_done)
        self.log.clear()
        self.set_status("Проверяю сеть: до минуты…")
        self.st.start()

    def selftest_done(self, code, out):
        self.st = None
        for line in out.splitlines():
            self.append(line)
        if code or not out:
            self.set_status("Не удалось выполнить проверку сети", ERR_COLOR, hold=True)
        else:
            self.clip.setText(out)
            self.set_status("Результат скопирован в буфер обмена: вставьте его в issue", OK_COLOR, hold=True)
        self.pump()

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

    def open_folder(self, *_, sub=None):
        base = downloads_dir()
        sub = self.last_sub if sub is None else sub
        d = os.path.join(base, sub) if sub in MEDIA else base
        if not os.path.isdir(d):
            d = base
        try:
            os.makedirs(d, exist_ok=True)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(d)):
                return
        except OSError as exc:
            self.append(str(exc))
        self.set_status("Папка загрузок недоступна. Выберите другую папку.", ERR_COLOR, hold=True)

    def closeEvent(self, event):
        if self.upd is not None:  # 12: не закрывать окно во время обновления движков
            self.set_status("Дождитесь завершения обновления движков", HINT_COLOR, hold=True)
            event.ignore()
            return
        self.closing = True
        self.info_timer.stop()
        # Прерванное при выходе задание остаётся в очереди. Сигнал finished
        # больше не запускает очередное задание и не записывает ложный сбой.
        self.save_queue()
        self.thumbs.stop()
        pending = [p for p in self.findChildren(QProcess) if p.state() != QProcess.NotRunning]
        for p in pending:
            self.kill_tree(p)
        for p in pending:
            if p.state() != QProcess.NotRunning and not p.waitForFinished(1500):
                p.kill()
                p.waitForFinished(500)
        event.accept()


def main():
    if os.name == "nt" and not in_launcher():
        # При запуске .py отдельно группируем окна RouteDL, а не все приложения Python.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RouteDL.App")
    app = QApplication(sys.argv)
    app.setApplicationName("RouteDL")
    app.setWindowIcon(application_icon())
    cfg = load_cfg()
    i18n.set_lang(cfg.get("lang") or ("ru" if QLocale.system().name().startswith("ru") else "en"))
    apply_theme(app, cfg.get("theme") != "light")
    w = Window()
    # Оставляем место для системной рамки и заголовка при крупном масштабе Windows.
    area = w.screen().availableGeometry().size() - QSize(24, 56)
    w.resize(w.size().boundedTo(area))
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
