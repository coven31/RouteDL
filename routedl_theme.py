"""Палитра RouteDL, типографика и стили Qt для обеих тем."""
from string import Template

from PySide6.QtGui import QColor, QPalette

UI_FONTS = ("Segoe UI Variable Text", "Segoe UI", "Noto Sans")
MONO_FONTS = ("Cascadia Code", "Consolas")
UI_PT = 10.5
RADIUS = 9

DARK = {
    "bg": "#0E121B", "surface": "#171D29", "inset": "#101620", "raised": "#222B3C", "soft": "#131925",
    "text": "#F0F4FD", "text2": "#A7B3C8", "text3": "#7F8CA5", "border": "#2B3648", "edge": "#3C4B63",
    "accent": "#3169E4", "accent_hover": "#3B75F0", "accent_text": "#8CB5FF", "accent_soft": "#1C3156",
    "ok": "#58D5A2", "warn": "#FFC166", "err": "#FF8D93", "bar": "#199169", "violet": "#BC9AFE",
}
LIGHT = {
    "bg": "#F2F5FB", "surface": "#FFFFFF", "inset": "#F7F9FD", "raised": "#E9EFF9", "soft": "#FAFBFE",
    "text": "#142038", "text2": "#4D5F79", "text3": "#697A94", "border": "#D8E0EE", "edge": "#ADBFD7",
    "accent": "#235BD7", "accent_hover": "#1A4EC4", "accent_text": "#1F57C5", "accent_soft": "#E5EFFF",
    "ok": "#087851", "warn": "#975209", "err": "#BD293A", "bar": "#107754", "violet": "#704BC4",
}


def tokens(dark=True):
    return DARK if dark else LIGHT


def palette(t):
    p, c = QPalette(), QColor
    for role, key in ((QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "inset"),
                      (QPalette.AlternateBase, "surface"), (QPalette.Text, "text"), (QPalette.Button, "surface"),
                      (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"), (QPalette.Link, "accent_text"),
                      (QPalette.PlaceholderText, "text2"), (QPalette.ToolTipBase, "surface"),
                      (QPalette.ToolTipText, "text")):
        p.setColor(role, c(t[key]))
    p.setColor(QPalette.HighlightedText, c("#FFFFFF"))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, c(t["text3"]))
    return p


QSS = Template("""
QMainWindow, QDialog, QWidget#workspace { background: $bg; color: $text; }
QScrollArea#workspaceScroll { border: none; background: $bg; }
QToolTip { background: $surface; color: $text; border: 1px solid $edge; padding: 6px; }
QLabel, QCheckBox { color: $text; }
QLabel#h1 { font-size: 18pt; font-weight: 700; }
QLabel#heading { font-size: 15pt; font-weight: 600; }
QLabel#title { font-size: 12pt; font-weight: 600; }
QLabel#secondary, QLabel#sub { color: $text2; }
QLabel#sub { font-size: 9.5pt; }
QLabel#key { color: $text2; background: $raised; border: 1px solid $edge; border-radius: 5px;
             font-size: 9pt; font-weight: 600; padding: 2px 6px; }
QLabel#counter { color: $accent_text; background: $accent_soft; border-radius: 9px;
                 font-size: 9.5pt; font-weight: 600; padding: 1px 8px; }
QFrame#card { background: $surface; border: 1px solid $border; border-radius: 15px; }
QFrame#divider { background: $border; border: none; }
QLineEdit, QComboBox { background: $inset; color: $text; border: 1px solid $border; border-radius: ${r}px;
                      padding: 7px 10px; selection-background-color: $accent; selection-color: white; }
QLineEdit#url { font-size: 11pt; padding: 9px 11px; border-radius: 10px; }
QLineEdit:hover, QComboBox:hover { border-color: $edge; }
QLineEdit:focus, QComboBox:focus { border-color: $accent; }
QLineEdit:disabled, QComboBox:disabled, QCheckBox:disabled { color: $text3; }
QComboBox { padding-right: 22px; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { width: 0px; height: 0px; }
QComboBox QAbstractItemView { background: $surface; color: $text; border: 1px solid $edge;
                              padding: 4px; selection-background-color: $accent; selection-color: white; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid $text3; background: $inset; border-radius: 4px; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }
QCheckBox::indicator:disabled { background: $raised; border-color: $edge; }
QCheckBox::indicator:focus, QCheckBox::indicator:hover { border-color: $accent_text; }
QPushButton, QToolButton { background: $raised; color: $text; border: 1px solid $border;
                           border-radius: ${r}px; padding: 7px 13px; }
QPushButton:hover, QToolButton:hover { border-color: $edge; background: $inset; }
QPushButton:pressed, QToolButton:pressed { background: $accent_soft; }
QPushButton:disabled, QToolButton:disabled { color: $text3; background: $inset; border-color: $border; }
QPushButton:checked { background: $accent_soft; border-color: $accent; color: $accent_text; font-weight: 600; }
QPushButton#primary { background: $accent; border-color: $accent; color: white; font-weight: 600; padding: 8px 18px; }
QPushButton#primary:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton#primary:pressed { background: #204EB7; }
QPushButton#primary:disabled { background: $raised; border-color: $border; color: $text2; }
QPushButton#iconbtn { background: $surface; padding: 0; font-weight: 600; }
QPushButton#iconbtn:hover { background: $raised; border-color: $edge; }
QPushButton#quiet, QPushButton#toolbar, QPushButton#change, QPushButton#danger {
    background: transparent; color: $text2; padding: 5px 8px; border: 1px solid transparent; }
QPushButton#quiet, QPushButton#change { font-size: 9.75pt; }
QPushButton#change { color: $accent_text; }
QPushButton#danger { color: $err; }
QPushButton#toolbar { padding: 8px 11px; }
QPushButton#diagnostic { padding: 7px 7px; }
QPushButton#toolbar:checked { color: $accent_text; background: $accent_soft; font-weight: normal; }
QPushButton#quiet:hover, QPushButton#toolbar:hover, QPushButton#change:hover, QPushButton#danger:hover {
    background: $raised; color: $text; }
QPushButton#quiet:disabled, QPushButton#danger:disabled { color: $text3; }
QPushButton#quality { padding: 6px 10px; font-size: 10pt; min-width: 32px; border-radius: 7px; }
QPushButton#format { padding: 6px 16px; border-radius: 7px; min-width: 70px; }
QPushButton#quality:checked, QPushButton#format:checked { background: $accent; color: white; }
QPushButton#quality:disabled { background: $surface; }
QPushButton#format:disabled { color: $text3; background: $inset; }
QToolButton { background: $surface; padding: 8px 28px 8px 14px; }
QToolButton::menu-button { border: none; width: 25px; }
QPushButton:focus, QPushButton#quiet:focus, QPushButton#toolbar:focus, QPushButton#change:focus,
QPushButton#iconbtn:focus, QToolButton:focus, QPlainTextEdit:focus, QListWidget:focus { border-color: $accent_text; }
QPushButton#primary:focus { border-color: $accent_text; }
QPlainTextEdit, QListWidget { color: $text; background: $inset; border: 1px solid $border;
                              border-radius: ${r}px; padding: 5px; }
QPlainTextEdit { padding: 10px; }
QListWidget#jobs { padding: 0; background: transparent; border: 1px solid transparent; outline: 0; }
QListWidget#jobs:focus { border-color: $edge; }
QMenu { background: $surface; color: $text; border: 1px solid $edge; padding: 5px; }
QMenu::item { padding: 8px 18px; border-radius: 5px; }
QMenu::item:selected { background: $accent; color: #FFFFFF; }
QMenu::separator { height: 1px; background: $border; margin: 4px; }
QProgressBar { border: none; border-radius: 4px; text-align: center; background: $raised; color: $text; }
QProgressBar::chunk { background: $accent; border-radius: 4px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $edge; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: $edge; border-radius: 5px; min-width: 24px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
""")


def qss(t):
    return QSS.substitute(t, r=RADIUS)


def progress_qss(t):
    """Зелёная шкала «выполнено / всего» (галерея, плейлист)."""
    return "QProgressBar::chunk {background:%s; border-radius:4px;}" % t["bar"]
