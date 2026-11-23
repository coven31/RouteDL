"""Токены оформления RouteDL (ТЗ: тёмная тема основная, светлая вторична) и генератор стилей Qt.
Цвета, радиусы и шрифты задаются здесь один раз; окно берёт их через tokens(), palette(), qss(), progress_qss()."""
from string import Template

from PySide6.QtGui import QColor, QPalette

UI_FONTS = ("Segoe UI Variable", "Segoe UI")
MONO_FONTS = ("Cascadia Code", "Consolas")
UI_PT = 10.5
RADIUS = 8

DARK = {"bg": "#0D1117", "surface": "#161D27", "inset": "#1D2735", "text": "#E6EDF3", "text2": "#8B98A7",
        "text3": "#6B7A8C", "accent": "#3B82F6", "accent_hover": "#2563EB", "ok": "#22C55E", "warn": "#F59E0B",
        "err": "#EF4444", "border": "#2B3646", "bar": "#16A34A"}
LIGHT = {"bg": "#F6F8FA", "surface": "#FFFFFF", "inset": "#EEF1F5", "text": "#1F2328", "text2": "#59636E",
         "text3": "#7A838D", "accent": "#2563EB", "accent_hover": "#1D4ED8", "ok": "#15803D", "warn": "#B45309",
         "err": "#DC2626", "border": "#D0D7DE", "bar": "#15803D"}


def tokens(dark=True):
    return DARK if dark else LIGHT


def palette(t):
    p, c = QPalette(), QColor
    for role, key in ((QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "inset"),
                      (QPalette.AlternateBase, "surface"), (QPalette.Text, "text"), (QPalette.Button, "surface"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
                      (QPalette.PlaceholderText, "text2"), (QPalette.ToolTipBase, "surface"),
                      (QPalette.ToolTipText, "text")):
        p.setColor(role, c(t[key]))
    p.setColor(QPalette.HighlightedText, c("#FFFFFF"))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, c(t["text3"]))
    return p


QSS = Template("""
QMainWindow { background: $bg; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 4px; }
QLabel#h1 { font-size: 18pt; font-weight: 600; }
QPushButton#iconbtn { background: $surface; border: 1px solid $border; border-radius: ${r}px; padding: 0; color: $text; font-weight: 600; }
QPushButton#iconbtn:hover { border-color: $accent; }
QPushButton#iconbtn:pressed { background: $inset; }
QLabel#title { font-size: 11.5pt; font-weight: 600; }
QLabel#secondary { color: $text2; }
QFrame#card { background: $surface; border: 1px solid $border; border-radius: ${r}px; }
QLineEdit { background: $inset; border: 1px solid $border; border-radius: ${r}px; padding: 8px 10px;
            selection-background-color: $accent; }
QLineEdit:focus { border: 1px solid $accent; }
QPushButton { background: $surface; border: 1px solid $border; border-radius: ${r}px; padding: 6px 14px; }
QPushButton:hover { border-color: $accent; }
QPushButton:pressed { background: $inset; }
QPushButton:disabled { color: $text3; background: $bg; border-color: $border; }
QPushButton:checked { background: $accent; border-color: $accent; color: #FFFFFF; font-weight: bold; }
QPushButton#primary { background: $accent; border-color: $accent; color: #FFFFFF; font-weight: 600; padding: 8px 22px; }
QPushButton#primary:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton#primary:disabled { background: $inset; border-color: $border; color: $text3; }
QPushButton#quiet { background: transparent; border: 1px solid transparent; color: $text2; padding: 4px 10px; }
QPushButton#quiet:hover { color: $text; border-color: $border; }
QPushButton#quiet:checked { background: transparent; border-color: transparent; color: $text; font-weight: normal; }
QToolButton { background: $inset; border: 1px solid $border; border-radius: ${r}px; padding: 6px 26px 6px 14px; }
QToolButton:hover { border-color: $accent; }
QToolButton::menu-button { border: none; width: 22px; }
QFrame#card QPushButton { background: $inset; }
QFrame#card QPushButton:checked { background: $accent; border-color: $accent; color: #FFFFFF; font-weight: bold; }
QFrame#card QPushButton:disabled { background: $surface; color: $text3; }
QFrame#card QPushButton#quiet { background: transparent; border-color: transparent; color: $text2; }
QFrame#card QPushButton#quiet:hover { color: $text; border-color: $border; }
QPlainTextEdit, QListWidget { background: $inset; border: 1px solid $border; border-radius: ${r}px; padding: 6px; }
QListWidget::item { padding: 3px 4px; }
QListWidget::item:selected { background: $accent; color: #FFFFFF; border-radius: 4px; }
QMenu { background: $surface; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 4px; }
QMenu::item:selected { background: $accent; color: #FFFFFF; }
QProgressBar { border: 1px solid $border; border-radius: 6px; text-align: center; background: $inset; color: $text; }
QProgressBar::chunk { background: $accent; border-radius: 5px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $border; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: $border; border-radius: 5px; min-width: 24px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
""")


def qss(t):
    return QSS.substitute(t, r=RADIUS)


def progress_qss(t):
    """Зелёная шкала «выполнено / всего» (галерея, плейлист)."""
    return ("QProgressBar {border:1px solid %s; border-radius:6px; text-align:center; background:%s; color:%s;}"
            "QProgressBar::chunk {background:%s; border-radius:5px;}" % (t["border"], t["inset"], t["text"], t["bar"]))
