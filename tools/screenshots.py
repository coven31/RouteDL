"""Снимки реального окна с демонстрационными данными, без сети и чтения профиля.

python tools/screenshots.py docs
python tools/screenshots.py artifacts/screens --all
"""
import argparse
import os
from pathlib import Path
import random
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QLinearGradient, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication


def landscape(index):
    """Синтетические миниатюры, нарисованные в памяти."""
    rng = random.Random(104 + index)
    colors = [
        ("5c67ce", "ffaf95", "fff0cf", "ba688c", "634482", "2c3265"),
        ("259bae", "b3f3cb", "ffedbf", "4db6b4", "267080", "144465"),
        ("5842b5", "f099d1", "fff7d4", "bd69ae", "623b91", "272153"),
        ("f67962", "ffe5af", "fff8ea", "e98759", "ad5851", "653e57"),
        ("326fc8", "a6dcff", "edffff", "428bc1", "2c619b", "153762"),
        ("303875", "7c6de2", "d5eaff", "5457aa", "343771", "182647"),
    ]
    sky, horizon, sun, *mountains = (QColor("#" + col) for col in colors[index % len(colors)])
    pm = QPixmap(320, 240)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    grad = QLinearGradient(0, 0, 0, 186)
    grad.setColorAt(0, sky)
    grad.setColorAt(1, horizon)
    p.fillRect(pm.rect(), grad)
    p.setBrush(sun)
    x, y = rng.randrange(96, 266), rng.randrange(54, 114)
    radius = rng.randrange(18, 38)
    p.drawEllipse(QPointF(x, y), radius, radius)
    if index % 6 in (2, 5):
        for _ in range(45):
            p.drawEllipse(QPointF(rng.randrange(320), rng.randrange(120)), 1.1, 1.1)
    for level, ink in enumerate(mountains):
        p.setBrush(ink)
        line = [QPointF(-5, 245)]
        for i in range(-1, 8):
            line.append(QPointF(i * 52 + rng.randrange(-18, 18), rng.randrange(70, 154) + level * 37))
        p.drawPolygon(QPolygonF([*line, QPointF(340, 245)]))
    p.end()
    return pm


def capture(app, dest, extra):
    import routedl_gui as gui
    import routedl_i18n as i18n
    from routedl_i18n import L
    from routedl_storage import save_json

    def shot(win, name):
        win.show()
        for _ in range(3):
            app.processEvents()
        image = win.grab()
        if not image.save(str(dest / f"{name}.png")):
            raise OSError(name)
        print(f"{name}: {win.width()} x {win.height()}")

    def window(lang, dark):
        save_json(gui.data_path("routedl.json"), {"downloads": r"D:\Downloads\RouteDL", "lang": lang,
                                                  "theme": "dark" if dark else "light", "tile_size": "m"})
        i18n.set_lang(lang)
        gui.apply_theme(app, dark)
        w = gui.Window()
        w.show()
        w.url.clearFocus()
        return w

    def load(w, url, data):
        w.url.setText(url)
        w.info_timer.stop()
        w.info_url = w.info_for = url
        w.apply_info(data)

    dest.mkdir(exist_ok=True, parents=True)
    for lang in ("ru", "en"):
        w = window(lang, True)
        if extra or lang == "ru":
            shot(w, "home-" + lang)
        if extra:
            w.resize(640, 420)
            shot(w, "small-" + lang)
            w.resize(1000, 720)
            settings = gui.SettingsDialog(w)
            shot(settings, "settings-" + lang)
            settings.close()
        load(w, "https://example.org/films/northern-lights", {
            "tool": "yt", "title": L("Северное сияние над Исландией", "Northern lights over Iceland"),
            "uploader": "Northern Trails", "duration": 744, "heights": [2160, 1440, 1080, 720, 480, 360],
            "audio": {"codec": "opus", "abr": 160},
        })
        job = w.build_job()
        w.cur = dict(job, state="run")
        previous = dict(job, state="ok", sub="gallery", gallery=True, url="https://photos.example.org/fjord",
                        title=L("Фьорды Норвегии", "Norwegian fjords"), args=["-u", gui.CLI, "https://photos.example.org/fjord"])
        following = dict(job, sub="audio", url="https://example.org/wind",
                         title=L("Звуки побережья", "Sounds of the coast"),
                         args=["-u", gui.CLI, "https://example.org/wind", "--audio", "mp3"])
        w.jobs = [previous, w.cur, following]
        w.run = {"pct": 68.5}
        w.dl = object()
        w.cancel.setEnabled(True)
        w.refresh_list()
        w.handle_line("dl", "[RouteDL +1с] маршрут: напрямую")
        w.on_dl_event({"type": "progress", "percent": 68.5, "speed": "5.8 MiB/s", "total": "864 MiB", "eta": "00:47"})
        shot(w, "queue-" + lang)
        if extra:
            w.type.setCurrentIndex(1)
            shot(w, "audio-" + lang)
            w.resize(720, 560)
            shot(w, "audio-small-" + lang)
            w.resize(1000, 720)
            w.diag_btn.setChecked(True)
            shot(w, "diagnostics-" + lang)
            for record in w.jobs:
                w.save_history(record, "ok")
            history = gui.HistoryDialog(w)
            shot(history, "history-" + lang)
            history.close()
        w.jobs = []
        w.cur = w.dl = None
        w.close()
        w.deleteLater()
        Path(gui.data_path("history.jsonl")).unlink(missing_ok=True)

        w = window(lang, False)
        if extra or lang == "en":
            shot(w, "light-" + lang)
        names = ["solstice", "fjord", "sunset", "dunes", "glacier", "midnight", "summit", "lagoon",
                 "haze", "sunrise", "alpine", "milky-way"]
        load(w, "https://photos.example.org/north", {
            "tool": "gallery", "count": len(names), "granularity": "file", "sig": "c:0123456789ab",
            "items": [f"https://photos.example.org/set/{name}.jpg" for name in names],
        })
        w.gal_list.set_thumbs(True)
        for n in range(len(names)):
            w.thumbs.show(n, landscape(n))
        for n in (2, 6, 9):
            w.on_gal_click(w.gal_list.item(n))
        shot(w, "gallery-" + lang)
        if extra:
            w.resize(680, 500)
            shot(w, "gallery-small-" + lang)
        w.close()
        w.deleteLater()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--all", action="store_true", help="включить вспомогательные состояния")
    args = parser.parse_args()
    app = QApplication([])
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("segoeui", "seguisb", "segoeuib", "consola", "seguisym"):
        QFontDatabase.addApplicationFont(str(fonts / (name + ".ttf")))
    with tempfile.TemporaryDirectory(prefix="routedl-demo-") as work:
        os.environ["ROUTEDL_DATA_DIR"] = work
        os.environ.pop("ROUTEDL_QUEUE", None)
        os.environ.pop("ROUTEDL_DOWNLOADS", None)
        capture(app, args.dest, args.all)


if __name__ == "__main__":
    main()
