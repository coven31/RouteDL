"""B2: Qt-часть миниатюр галереи. ThumbManager ведёт процесс ядра `--thumbs`, исполняет план контроллера (routedl_gthumb.Controller):
берёт плитки из дискового кэша, запрашивает недостающие, снимает ушедшие из вида, декодирует ответы через QImageReader
(уменьшение до 320 px, лимит 40 Мпикс), кладёт JPEG в кэш и отдаёт QPixmap делегату плиток (роль THUMB_ROLE)."""
import os
import time

from PySide6.QtCore import QObject, QProcess, QSize, QTimer
from PySide6.QtGui import QImage, QImageReader, QPixmap

import routedl_gthumb as gt
from routedl_gtile import THUMB_ROLE
from routedl_qprocess import PY_FLAGS, child_process

DEBOUNCE_MS = 80  # прокрутка и ресайз: запросы уходят, когда вид успокоился
MAX_RESPAWN = 3   # неожиданных остановок процесса подряд, после чего до паузы, ответа или новой галереи не перезапускаем


class ThumbManager(QObject):
    def __init__(self, view, py, cli, base, kill, parent=None):
        super().__init__(parent or view)
        self.view, self.py, self.cli, self.kill = view, py, cli, kill
        self.dir = os.path.join(base, "cache", "thumbs")
        self.ctl = None
        self.proc = None
        self.buf = b""
        self.url = ""
        self.crashes = 0
        self.swept = False
        self.mem = gt.LruCache()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(DEBOUNCE_MS)
        self.timer.timeout.connect(self.refresh)
        self.retry_timer = QTimer(self)
        self.retry_timer.setSingleShot(True)
        self.retry_timer.timeout.connect(self.refresh)
        self.sweep_timer = QTimer(self)  # 12: периодическая очистка дискового кэша
        self.sweep_timer.setInterval(5 * 60 * 1000)  # 5 минут
        self.sweep_timer.timeout.connect(self.sweep)
        self.sweep_timer.start()
        view.view_changed.connect(self.schedule)

    # ---------- жизненный цикл ----------
    def start(self, url, thumbs):
        """Новая галерея: urls миниатюр из --info (None: нет), url галереи идёт в Referer ядра."""
        self.reset()
        self.url, self.crashes = url, 0
        self.ctl = gt.Controller(thumbs, url, self.dir)
        try:
            os.makedirs(self.dir, exist_ok=True)
        except OSError:
            pass
        if not self.swept:
            self.swept = True
            self.sweep()
        self.view.set_thumbs(True)
        self.schedule()

    def stop(self):
        self.reset()
        self.view.set_thumbs(False)

    def reset(self):
        self.timer.stop()
        self.retry_timer.stop()
        self.kill_proc()
        for index in self.mem.d:
            item = self.view.item(index)
            if item is not None:
                item.setData(THUMB_ROLE, None)
        self.ctl = None
        self.buf = b""
        self.mem = gt.LruCache()

    def pause(self):
        """Идёт загрузка: она важнее превью и не делит с ними маршрут."""
        if self.ctl is not None:
            self.ctl.pause()
            self.retry_timer.stop()
            self.kill_proc()

    def resume(self):
        if self.ctl is not None:
            self.ctl.resume()
            self.crashes = 0
            self.schedule()

    def sweep(self):
        for path in gt.purge_plan(gt.scan_cache(self.dir), time.time()):
            try:
                os.remove(path)
            except OSError:
                pass

    # ---------- план по видимой области ----------
    def schedule(self, *_):
        if self.ctl is not None and not self.retry_timer.isActive():
            self.timer.start()

    def refresh(self):
        ctl = self.ctl
        if ctl is None:
            return
        lo, hi = gt.visible_range(*self.view.visible_info(), len(ctl.urls))
        plan = ctl.set_range(lo, hi)
        bad = False
        for i, path in plan.load:
            ok = self.load_cache(i, path)
            ctl.loaded(i, ok)
            bad = bad or not ok
        if plan.get or plan.drop:
            self.send(gt.request_lines(plan), bool(plan.get))
        if bad:
            self.schedule()  # битый файл кэша: плитка уйдёт на сетевой запрос

    def send(self, lines, need):
        if self.proc is None:
            if not need or self.crashes >= MAX_RESPAWN:
                return
            self.spawn()
        if self.proc is not None:
            self.proc.write(("\n".join(lines) + "\n").encode("utf-8"))

    # ---------- процесс ядра ----------
    def spawn(self):
        p = child_process(self, merge=False)
        p.setStandardErrorFile(QProcess.nullDevice())
        p.readyReadStandardOutput.connect(lambda pr=p: self.on_output(pr))
        p.finished.connect(lambda _code, _st, pr=p: self.on_finished(pr))
        p.errorOccurred.connect(lambda err, pr=p: self.on_error(pr, err))
        p.finished.connect(p.deleteLater)
        self.proc, self.buf = p, b""
        p.start(self.py, [*PY_FLAGS, "-u", self.cli, "--thumbs", self.url])

    def kill_proc(self):
        p, self.proc = self.proc, None  # снятый процесс больше не считается текущим: его сигналы игнорируются
        if p is not None:
            self.kill(p)

    def on_output(self, p):
        data = bytes(p.readAllStandardOutput())
        if p is not self.proc:
            return
        # QProcess может разделить многобайтный символ в пути между двумя сигналами.
        *lines, self.buf = (self.buf + data).split(b"\n")
        for line in lines:
            ev = gt.parse_line(line.decode("utf-8", errors="replace").strip())
            if ev is not None:
                self.handle(ev)

    def handle(self, ev):
        ctl = self.ctl
        if ctl is None:
            return
        if ev["kind"] in ("result", "fail"):
            self.crashes = 0
        for act in ctl.on_event(ev):
            if act[0] == "decode":
                self.decode(act[1], act[2])
            elif act[0] == "discard":
                self.remove(act[1])
            elif act[0] == "compact":
                self.view.set_thumbs(False)  # маршрут «узлы» или нет стратегии: компактные полосы B1

    def on_finished(self, p):
        if p is not self.proc:
            return
        self.proc = None
        self.crashes += 1
        if self.ctl is not None:
            self.ctl.process_died()
            if self.crashes < MAX_RESPAWN and not self.ctl.off and not self.ctl.paused:
                # Пересчитать видимый диапазон: новому процессу нужны и сами запросы.
                self.timer.stop()
                self.retry_timer.start(1000)
            elif self.crashes >= MAX_RESPAWN:
                self.ctl.off = True
                self.view.set_thumbs(False)

    def on_error(self, p, err):
        if err == QProcess.ProcessError.FailedToStart:
            self.on_finished(p)
            p.deleteLater()

    # ---------- картинки ----------
    def decode(self, i, path):
        """Ответ ядра: сырой файл -> уменьшенное изображение -> JPEG в кэш -> плитка. Сырой файл удаляется всегда."""
        img, rd = None, None
        try:
            rd = QImageReader(path)
            rd.setAutoTransform(True)  # фото с телефона могут хранить поворот только в EXIF
            sz = rd.size()
            ds = gt.decode_size(sz.width(), sz.height()) if sz.isValid() else None
            if ds is not None:
                if ds != (sz.width(), sz.height()):
                    rd.setScaledSize(QSize(*ds))
                got = rd.read()
                if not got.isNull():
                    img = got.convertToFormat(QImage.Format.Format_RGB32)
        except Exception:
            img = None
        rd = None  # закрыть файл до удаления (Windows)
        self.remove(path)
        ok = img is not None
        if ok:
            self.store(i, img)
            self.show(i, QPixmap.fromImage(img))
        if self.ctl is not None:
            self.ctl.decoded(i, ok)

    def store(self, i, img):
        cp = self.ctl.cache_path(i) if self.ctl is not None else None
        if not cp:
            return
        tmp = f"{cp}.{os.getpid()}.tmp"
        try:
            if img.save(tmp, "JPG", gt.JPEG_Q):
                os.replace(tmp, cp)
        except OSError:
            pass
        try:
            os.remove(tmp)
        except OSError:
            pass

    def load_cache(self, i, path):
        reader = QImageReader(path)
        size = reader.size()
        target = gt.decode_size(size.width(), size.height())
        if target:
            reader.setScaledSize(QSize(*target))
        img = reader.read() if target else QImage()
        del reader
        if img.isNull():
            self.remove(path)  # битый файл кэша
            return False
        try:
            os.utime(path, None)  # попадание в кэш: самые давно не использованные уйдут первыми
        except OSError:
            pass
        self.show(i, QPixmap.fromImage(img))
        return True

    def show(self, i, pm):
        it = self.view.item(i)
        if it is None:
            return
        it.setData(THUMB_ROLE, pm)
        for k in self.mem.put(i, pm):  # вытесненные из памяти вернутся из дискового кэша
            old = self.view.item(k)
            if old is not None:
                old.setData(THUMB_ROLE, None)
            if self.ctl is not None:
                self.ctl.ready.discard(k)
        self.view.viewport().update()

    @staticmethod
    def remove(path):
        try:
            os.remove(path)
        except OSError:
            pass
