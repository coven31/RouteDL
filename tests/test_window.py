"""Окно: команды пользователя, переходы между состояниями, дочерние процессы."""
import json
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QMimeData, QProcess, QRect, QSize, Qt, QUrl
from PySide6.QtGui import QFontDatabase, QIcon, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QScrollArea

from gui_profile import isolate
import routedl_config
import routedl_gui as gui
import routedl_icon
from routedl_i18n import set_lang
from routedl_jobs import queue_items
from routedl_qprocess import child_process, stop_tree
from routedl_storage import load_json, read_records, save_json


APP = QApplication.instance() or QApplication([])
URL = "https://example.org/a?q=hidden"
NEXT = "https://example.org/b"
VIDEO = {"tool": "yt", "title": "North", "heights": [1080, 720], "audio": {"codec": "opus"}}
GALLERY = {"tool": "gallery", "count": 2, "granularity": "file",
           "items": ["https://example.org/a.jpg", "https://example.org/b.jpg"], "sig": "r:0123456789ab"}


def job(state="wait", url=URL):
    return {"args": ["-u", gui.CLI, url], "url": url, "sub": "video", "gallery": False,
            "title": "Example", "state": state, "total": 0}


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # На Windows у платформы offscreen нет системных шрифтов. Геометрию
        # проверяем с тем же шрифтом и стилем, с которыми работает приложение.
        if os.name == "nt" and APP.platformName() == "offscreen":
            fonts = Path(os.environ["WINDIR"]) / "Fonts"
            for name in ("segoeui", "seguisb", "segoeuib", "consola", "seguisym"):
                QFontDatabase.addApplicationFont(str(fonts / (name + ".ttf")))
        gui.apply_theme(APP)

    def setUp(self):
        self.root = isolate(self)
        set_lang("ru")
        self.w = gui.Window()
        self.addCleanup(self.cleanup_window)

    def cleanup_window(self):
        self.w.info_timer.stop()
        self.w.upd = None
        self.w.close()
        self.w.deleteLater()
        set_lang("ru")

    def load(self, data=None, url=URL):
        self.w.url.setText(url)
        self.w.info_timer.stop()
        self.w.info_for = self.w.info_url = url
        self.w.apply_info(VIDEO if data is None else data)

    def test_window_icon_has_native_windows_sizes(self):
        sizes = set(routedl_icon.ICON_SIZES)
        self.assertTrue({16, 20, 24, 28, 32, 40, 48, 64, 256} <= sizes)
        resource = QIcon(str(Path(gui.BASE) / "routedl.ico"))
        self.assertEqual({s.width() for s in resource.availableSizes()}, sizes)
        icon = self.w.windowIcon()
        self.assertEqual({s.width() for s in icon.availableSizes()}, sizes)
        for size in sizes:
            with self.subTest(size=size):
                image = icon.pixmap(QSize(size, size), 1.0).toImage()
                self.assertEqual((image.width(), image.height()), (size, size))
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
                self.assertGreater(image.pixelColor(size // 4, size // 2).blue(), 200)

    def test_missing_ico_falls_back_to_the_route_logo(self):
        with mock.patch.object(routedl_icon, "__file__", str(self.root / "routedl_icon.py")):
            icon = routedl_icon.application_icon()
        self.assertEqual({s.width() for s in icon.availableSizes()}, set(routedl_icon.ICON_SIZES))
        self.assertFalse(icon.pixmap(32, 32).isNull())

    @unittest.skipUnless(os.name == "nt", "Windows launcher")
    def test_launcher_runs_workers_with_bundled_python(self):
        runtime = self.root / "runtime" / "python"
        with (mock.patch.object(gui, "BASE", str(self.root)), mock.patch.object(sys, "prefix", str(runtime)),
              mock.patch.object(sys, "executable", str(self.root / "RouteDL.exe"))):
            self.assertTrue(gui.in_launcher())
            self.assertEqual(gui.child_python(), str(runtime / "python.exe"))

    @unittest.skipUnless(os.name == "nt", "Windows interpreter")
    def test_script_keeps_the_current_python_environment(self):
        (self.root / "python.exe").touch()
        with (mock.patch.object(gui, "BASE", str(self.root)), mock.patch.object(sys, "prefix", str(self.root)),
              mock.patch.object(sys, "executable", str(self.root / "pythonw.exe"))):
            self.assertFalse(gui.in_launcher())
            self.assertEqual(gui.child_python(), str(self.root / "python.exe"))

    def test_idle_without_binaries(self):
        w = self.w
        with mock.patch.object(gui, "BASE", str(self.root)):
            w.check_env()
        self.assertIn("ffmpeg.exe", w.env_note.text())
        self.assertFalse(w.env_note.isHidden())
        self.assertTrue(w.activity_card.isHidden())
        self.assertFalse(w.empty.isHidden())
        self.assertEqual(w.go.text(), "Вставить ссылку")

    def test_clipboard_disabled_by_default(self):
        w = self.w
        w.clip = mock.Mock()
        w.on_clipboard()
        w.clip.text.assert_not_called()
        self.assertEqual(w.url.text(), "")
        w.clip.text.return_value = "example.org/news"
        w.go.click()
        self.assertEqual(w.url.text(), "https://example.org/news")
        self.assertTrue(w.info_timer.isActive())
        self.assertEqual(w.jobs, [])

    def test_paste_shortcut_replaces_the_whole_address(self):
        w = self.w
        w.clip = mock.Mock()
        w.clip.text.return_value = NEXT
        w.url.setText(URL)
        w.url.setCursorPosition(8)
        QTest.keyClick(w.url, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(w.url.text(), NEXT)
        self.assertTrue(w.info_timer.isActive())

    def test_insert_mode_cancels_timer_and_stale_gallery(self):
        w = self.w
        w.clip = mock.Mock()
        w.clipboard_mode = "insert"
        w.clip.text.return_value = URL
        w.on_clipboard()
        self.assertFalse(w.info_timer.isActive())
        w.info_url = w.info_for = URL
        w.info = QProcess(w)
        w.apply_info({"tool": "gallery", "complete": False})
        self.assertFalse(w.go.isEnabled())
        stale = w.info
        w.info_timer.start(3000)
        w.clip.text.return_value = NEXT
        w.on_clipboard()
        self.assertFalse(w.info_timer.isActive())
        self.assertFalse(w.gallery_loading)
        self.assertIsNone(w.info)
        self.assertEqual(w.go.text(), "Проверить ссылку")
        w.on_finished(stale, 0)
        self.assertIsNone(w.info_data)
        self.assertEqual(w.info_done_url, "")
        self.assertTrue(w.go.isEnabled())

    def test_clipboard_never_replaces_manually_edited_link(self):
        w = self.w
        w.clip = mock.Mock()
        w.clipboard_mode = "full"
        w.url.setText(URL)
        w.clip.text.return_value = URL
        w.on_clipboard()
        w.clip.text.return_value = NEXT
        w.on_clipboard()
        self.assertEqual(w.url.text(), URL)

    def test_drop_accepts_one_link_and_preserves_escaped_spaces(self):
        mime = QMimeData()
        mime.setUrls([QUrl("https://example.org/a b")])
        self.assertEqual(self.w.dropped_link(mime), "https://example.org/a%20b")
        mime.setUrls([QUrl(URL), QUrl(NEXT)])
        self.assertFalse(self.w.dropped_link(mime))
        mime.setUrls([QUrl.fromLocalFile(str(self.root))])
        self.assertFalse(self.w.dropped_link(mime))
        self.assertFalse(self.w.accept_link("file:///data"))

    def test_check_link_is_not_download_consent(self):
        w = self.w
        w.url.setText(URL)
        w.go.click()
        self.assertTrue(w.info_timer.isActive())
        self.load()
        w.info = object()
        with mock.patch.object(w, "launch") as launch:
            w.on_finished(w.info, 0)
            APP.processEvents()
            self.assertEqual(w.jobs, [])
            launch.assert_not_called()
            w.go.click()
            launch.assert_called_once()
            w.go.click()
            self.assertEqual(len(w.jobs), 1)
            self.assertIn("--no-nodes", w.jobs[0]["args"])
            self.assertIn("--tool", w.jobs[0]["args"])

    def test_failed_info_never_enables_unconfirmed_gallery(self):
        w = self.w
        self.load({"tool": "gallery", "complete": False})
        w.info = object()
        w.on_finished(w.info, 1)
        self.assertEqual(w.info_done_url, "")
        self.assertIsNone(w.info_data)
        self.assertFalse(w.gallery_loading)
        self.assertEqual(w.go.text(), "Проверить ссылку")
        self.assertTrue(w.go.isEnabled())
        self.assertTrue(w.url_err)

    def test_change_during_lookup_ignores_old_info(self):
        w = self.w
        w.url.setText(URL)
        w.info_for = w.info_url = URL
        w.info = QProcess(w)
        old = w.info
        w.url.setText(NEXT)
        w.apply_info(VIDEO)
        w.on_finished(old, 0)
        self.assertIsNone(w.info_data)
        self.assertTrue(w.content_card.isHidden())
        self.assertEqual(w.go.text(), "Проверить ссылку")

    def test_link_error_is_explained_and_cleared_on_next_lookup(self):
        w = self.w
        for url, error, expected in ((URL, "ERROR: HTTP Error 404", "Файл или страница не найдены"),
                                     (NEXT, "[downloader.http][warning] '410 Gone' for 'https://example.org/a.jpg'",
                                      "Файл или страница не найдены"),
                                     (URL, "[extractor][error] HttpError: 429", "Сайт ограничил частоту запросов"),
                                     (NEXT, "ERROR: unexpected end", "Не удалось получить сведения")):
            w.url.setText(url)
            w.info_timer.stop()
            w.info_for = w.info_url = url
            w.info = object()
            w.handle_line("info", error)
            w.on_finished(w.info, 1)
            self.assertIn(expected, w.status.text())
            self.assertTrue(w.go.isEnabled())
            self.assertEqual(w.info_done_url, "")

    def test_queue_title_is_one_line_and_hides_link_parameters(self):
        self.load(dict(VIDEO, title="Video\n" + URL + " " + "X" * 1000))
        j = self.w.build_job()
        self.assertNotIn("hidden", j["title"])
        self.assertNotIn("\n", j["title"])
        self.assertLessEqual(len(j["title"]), 300)
        self.assertEqual(j["url"], URL)

    def test_cancelled_and_successful_jobs_do_not_hold_next_progress(self):
        w = self.w
        for color in (gui.ERR_COLOR, gui.OK_COLOR):
            w.set_status("previous", color)
            w.set_status("Загрузка…")
            w.on_dl_event({"type": "progress", "percent": 33.25, "speed": "4MiB/s", "eta": "00:17"})
            self.assertIn("4MiB/s", w.status.text())
            self.assertEqual(w.bar.value(), 33)
        w.set_status("important", gui.HINT_COLOR, hold=True)
        w.on_dl_event({"type": "progress", "percent": 57.3})
        self.assertEqual(w.status.text(), "important")
        self.assertEqual(w.bar.value(), 57)
        w.set_status("Готов к работе")
        self.assertTrue(w.activity_card.isHidden())

    def test_playlist_overall_progress_and_bad_events(self):
        w = self.w
        w.handle_line("dl", "[download] Downloading item 2 of 4")
        w.handle_line("dl", gui.EVENT_PREFIX + '{"type":"progress","percent":50}')
        self.assertEqual((w.bar.value(), w.bar.maximum()), (375, 1000))
        w.handle_line("dl", "[download] 60% of 10MiB at 2MiB/s ETA 00:02")
        self.assertEqual(w.bar.value(), 400)
        for bad in (None, {}, [1], {"type": "progress", "percent": True},
                    {"type": "progress", "percent": 101}, {"type": "progress", "percent": []}):
            w.handle_line("dl", gui.EVENT_PREFIX + json.dumps(bad))
        self.assertEqual(w.bar.value(), 400)
        self.assertNotIn("2MiB/s", w.log.toPlainText())

    def test_audio_only_resets_for_video(self):
        w = self.w
        self.load({"tool": "yt", "audio": {"codec": "flac"}})
        self.assertEqual(w.type.currentIndex(), 1)
        self.assertFalse(w.type.group.button(0).isEnabled())
        self.assertEqual(w.audio_choice()[0], "best")
        self.load({"tool": "yt", "has_video": True, "audio": {"codec": "aac"}}, NEXT)
        self.assertTrue(w.type.group.button(0).isEnabled())
        self.assertEqual(w.type.currentIndex(), 0)
        self.assertEqual(w.build_job()["sub"], "video")

    def test_cover_is_available_only_for_supported_audio_formats(self):
        w = self.w
        self.load()
        w.type.setCurrentIndex(1)
        w.cover.setChecked(True)
        for fmt in ("mp3", "flac", "m4a", "best", "opus"):
            w.audio_fmt.setCurrentIndex(w.audio_fmt.findData(fmt))
            self.assertEqual(w.cover.isEnabled(), fmt in ("mp3", "m4a"))
            self.assertEqual("--cover" in w.build_job()["args"], w.cover.isEnabled())
        w.type.setCurrentIndex(0)
        self.assertNotIn("--cover", w.build_job()["args"])

    def test_audio_without_codec_keeps_original_by_default(self):
        w = self.w
        self.load({"tool": "yt", "has_video": False, "audio": {"codec": "", "ext": "m4a"}})
        self.assertEqual(w.type.currentIndex(), 1)
        self.assertFalse(w.type.group.button(0).isEnabled())
        self.assertEqual(w.audio_src.text(), "Источник: M4A")
        self.assertEqual(w.build_job()["args"][-2:], ["--audio", "best"])
        w.toggle_lang()
        self.assertEqual(w.audio_src.text(), "Source: M4A")
        self.assertIn("original format", w.audio_hint.text())
        w.audio_fmt.setCurrentIndex(w.audio_fmt.findData("mp3"))
        self.assertEqual(w.build_job()["args"][-2:], ["--audio", "mp3"])

    def test_long_media_names_and_diagnostics_fit_narrow_window(self):
        w = self.w
        w.resize(640, 420)
        w.show()
        title = "<b>" + "М" * 250
        self.load(dict(VIDEO, title=title, uploader="Ш" * 150))
        for language in ("ru", "en"):
            set_lang(language)
            w.retranslate()
            for audio in (False, True):
                w.type.setCurrentIndex(int(audio))
                for diag in (False, True):
                    with self.subTest(lang=language, audio=audio, diagnostics=diag):
                        w.diag_btn.setChecked(diag)
                        for _ in range(3):
                            APP.processEvents()
                        self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)
                        self.assertEqual(w.title_lbl.accessibleName(), title)
                        self.assertNotIn("<b>", w.title_lbl.toolTip())
                        self.assertLess(len(w.title_lbl.text()), len(title))

    def test_media_title_is_preserved_when_it_matches_a_ui_label(self):
        self.load(dict(VIDEO, title="Скачать"))
        set_lang("en")
        self.w.retranslate()
        self.assertEqual(self.w.title_lbl.text(), "Скачать")

    def test_playlist_needs_opt_in_and_switch_clears_it(self):
        w = self.w
        self.load({"tool": "yt", "playlist": {"count": 20}})
        self.assertFalse(w.go.isEnabled())
        w.pl_check.click()
        self.assertIn("--playlist", w.build_job()["args"])
        self.load(url=NEXT)
        self.assertNotIn("--playlist", w.build_job()["args"])

    def test_clear_done_keeps_restored_and_resume(self):
        w = self.w
        w.jobs = [job("restored"), job("ok"), job("cancel"), job("fail")]
        w.refresh_list()
        w.clear_done()
        self.assertEqual([j["state"] for j in w.jobs], ["restored"])
        self.assertFalse(w.resume.isHidden())
        self.assertEqual(len(load_json(gui.QUEUE, [])), 1)
        w.remove_job_row(0)
        self.assertTrue(w.resume.isHidden())
        self.assertEqual(load_json(gui.QUEUE, []), [])

    def test_pause_between_jobs_and_resume(self):
        w = self.w
        w.dl, w.cur = object(), job("run")
        w.jobs = [w.cur, job(url=NEXT)]
        w.refresh_list()
        w.pause_btn.click()
        with mock.patch.object(w, "launch") as launch:
            w.on_finished(w.dl, 0)
            launch.assert_not_called()
            self.assertFalse(w.pause_btn.isHidden())
            self.assertEqual(w.pause_btn.text(), "Продолжить")
            w.pause_btn.click()
            launch.assert_called_once_with(w.jobs[1])

    def test_jobs_added_during_update_are_pumped_on_completion(self):
        w = self.w
        w.upd = object()
        w.jobs = [job()]
        with mock.patch.object(w, "launch") as launch:
            w.pump()
            launch.assert_not_called()
            w.url.setText(URL)
            w.fetch_info()
            self.assertTrue(w.pending_info)
            self.assertIsNone(w.info)
            w.engines_done(1)
            launch.assert_called_once()
            self.assertTrue(w.info_timer.isActive())

    def test_close_leaves_running_jobs_and_skips_history(self):
        w = self.w
        w.dl, w.cur = object(), job("run")
        w.jobs = [w.cur, job("wait", NEXT)]
        w.refresh_list()
        w.close()
        with mock.patch.object(w, "launch") as launch:
            w.on_finished(w.dl, 1)
            w.pump()
            launch.assert_not_called()
        self.assertEqual(load_json(gui.QUEUE, []), queue_items(w.jobs))
        self.assertFalse((self.root / "history.jsonl").exists())
        fresh = gui.Window()
        try:
            self.assertEqual([j["state"] for j in fresh.jobs], ["restored", "restored"])
            self.assertIsNone(fresh.dl)
        finally:
            fresh.close()
            fresh.deleteLater()

    def test_history_toggle_search_and_clear(self):
        w = self.w
        path = self.root / "history.jsonl"
        w.history_enabled = False
        w.save_history(job(), "ok")
        self.assertFalse(path.exists())
        w.history_enabled = True
        w.save_history(job(), "ok")
        w.save_history(dict(job(url=NEXT), title="Альбом"), "fail")
        self.assertEqual(len(read_records(path, 10)), 2)
        dlg = gui.HistoryDialog(w)
        self.addCleanup(dlg.close)
        self.assertEqual(dlg.list.count(), 2)
        dlg.search.setText("альбОМ")
        self.assertEqual(dlg._current()["url"], NEXT)
        dlg.search.setText("hidden")
        self.assertFalse(dlg.copy.isEnabled())
        self.assertIsNone(dlg._current())
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            dlg._clear()
        self.assertTrue(path.exists())
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dlg._clear()
        self.assertFalse(path.exists())
        self.assertEqual(dlg.list.count(), 0)

    def test_theme_language_and_settings_are_live(self):
        w = self.w
        self.load()
        w.set_status("Ошибка", gui.ERR_COLOR)
        w.toggle_theme()
        self.assertIn(gui.th.LIGHT["err"], w.status.styleSheet())
        w.toggle_lang()
        self.assertEqual(w.go.text(), "Download")
        self.assertEqual(w.hist_btn.text(), "History")
        self.assertEqual(w.audio_fmt.itemText(0), "Automatically")
        self.assertIn("Drop", w.empty.title.text())
        self.assertEqual(routedl_config.load_cfg()["lang"], "en")
        dlg = gui.SettingsDialog(w)
        self.addCleanup(dlg.close)
        self.assertEqual(dlg.values()["clipboard"], "off")
        self.assertTrue(dlg.values()["history"])
        dlg.gallery_mode.setCurrentIndex(0)
        self.assertFalse(dlg.values()["thumbs"])
        w.toggle_theme()

    def test_history_and_diagnostics_never_display_query_parameters(self):
        w = self.w
        w.jobs = [dict(job(), title=URL)]
        w.refresh_list()
        w.append("link " + URL)
        self.assertNotIn("hidden", w.log.toPlainText())
        self.assertNotIn("hidden", w.qlist.item(0).toolTip())

    def test_unrelated_settings_keep_default_download_folder_relative(self):
        dlg = gui.SettingsDialog(self.w)
        self.addCleanup(dlg.close)
        self.assertNotIn("downloads", dlg.values())
        dlg.folder.setText("my downloads")
        self.assertEqual(dlg.values()["downloads"], "my downloads")

    def test_small_screen_keeps_settings_actions_visible(self):
        with mock.patch.object(gui.SettingsDialog, "screen") as screen:
            screen.return_value.availableGeometry.return_value = QRect(0, 0, 760, 440)
            dlg = gui.SettingsDialog(self.w)
        self.addCleanup(dlg.close)
        dlg.show()
        APP.processEvents()
        scroll = dlg.findChild(QScrollArea)
        self.assertGreater(scroll.verticalScrollBar().maximum(), 0)
        self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
        self.assertLessEqual(dlg.height(), 440 - 56)
        save = next(btn for btn in dlg.findChildren(QPushButton) if btn.isDefault())
        self.assertTrue(dlg.rect().contains(save.geometry()))

    def test_thumbnail_honors_phone_rotation_and_caches_rotated_copy(self):
        self.load(GALLERY)
        manager = self.w.thumbs
        manager.start(URL, GALLERY["items"])
        manager.timer.stop()
        photo = self.root / "portrait.jpg"
        image = QImage(480, 240, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.blue)
        self.assertTrue(image.save(str(photo)))
        # EXIF: один тег Orientation = 6, поворот на 90 градусов.
        exif = b"Exif\0\0II*\0\x08\0\0\0" + struct.pack("<HHHIH2xI", 1, 0x112, 3, 1, 6, 0)
        jpeg = photo.read_bytes()
        photo.write_bytes(jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + jpeg[2:])
        manager.decode(0, str(photo))
        cached = QImage(manager.ctl.cache_path(0))
        self.assertFalse(photo.exists())
        self.assertEqual((cached.width(), cached.height()), (160, 320))
        self.assertIn(0, manager.ctl.ready)

    def test_gallery_keyboard_choice_is_applied_to_the_command(self):
        w = self.w
        self.load(GALLERY)
        w.gal_list.setCurrentRow(1)
        QTest.keyClick(w.gal_list, Qt.Key.Key_Space)
        self.assertEqual(w.gsel.selected(), [0])
        self.assertEqual(w.build_job()["args"][-4:], ["--select", "1", "--expect-sig", GALLERY["sig"]])
        QTest.keyClick(w.gal_list, Qt.Key.Key_Return)
        self.assertEqual(w.gsel.selected(), [0, 1])

    def test_resize_moves_gallery_controls_without_changing_selection(self):
        w = self.w
        self.load(GALLERY)
        w.gal_list.set_thumbs(True)
        w.on_gal_click(w.gal_list.item(0))
        w.show()
        for width, compact in ((680, True), (1000, False)):
            w.resize(width, 500)
            APP.processEvents()
            self.assertEqual(w.compact, compact)
            self.assertTrue(w.gal_size.isVisible())
            self.assertTrue(w.gal_count.isVisible())
            self.assertEqual(w.gsel.selected(), [1])
            self.assertEqual(w.gal_second_line.indexOf(w.gal_all) >= 0, compact)

    def enable_previews(self):
        w = self.w
        w.use_thumbs = False
        self.load(GALLERY)
        w.on_gal_click(w.gal_list.item(0))
        with mock.patch.object(gui, "SettingsDialog") as dialog, mock.patch.object(w, "make_proc") as create:
            dialog.return_value.exec.return_value = gui.QDialog.DialogCode.Accepted
            dialog.return_value.values.return_value = dict(clipboard="off", history=True, audio_fmt="auto",
                                                          thumbs=True, tile_size="m")
            w.show_settings()
            self.assertIn("--with-thumbs", create.return_value.start.call_args.args[1])
            self.assertFalse(w.go.isEnabled())

    def test_refresh_thumbnails_preserves_selection(self):
        w = self.w
        self.enable_previews()
        w.apply_info(dict(GALLERY, complete=False))
        with mock.patch.object(w.thumbs, "start") as start:
            w.apply_info(dict(GALLERY, thumbs=GALLERY["items"]))
            start.assert_called_once()
            w.on_finished(w.info, 0)
        self.assertEqual(w.gsel.selected(), [1])
        self.assertIsNone(w.saved_gallery)

    def test_refresh_thumbnails_failure_preserves_selection(self):
        self.enable_previews()
        w = self.w
        w.on_finished(w.info, 1)
        self.assertEqual(w.gsel.selected(), [1])
        self.assertTrue(w.go.isEnabled())
        self.assertEqual(w.info_done_url, URL)

    def test_refresh_after_gallery_changed_requires_new_selection(self):
        self.enable_previews()
        self.w.apply_info(dict(GALLERY, sig="r:123456789012"))
        self.w.on_finished(self.w.info, 0)
        self.assertFalse(self.w.go.isEnabled())
        self.assertEqual(self.w.gsel.selected(), [])

    def test_bad_metadata_keeps_check_retryable(self):
        w = self.w
        for fields in ({"heights": 42}, {"audio": "broken"}, {"audio": {"codec": [123]}}, {"playlist": 2}):
            self.load(dict(VIDEO, **fields))
            self.assertEqual(w.info_done_url, "")
            self.assertFalse(w.jobs)

    def test_load_queue_skips_invalid_records(self):
        save_json(gui.QUEUE, [None, dict(job(), args=["-u", "x", URL, "--report"]), job()])
        self.w.load_queue()
        self.assertEqual(len(self.w.jobs), 1)
        self.assertEqual(self.w.jobs[0]["state"], "restored")

    def test_process_never_starts_is_retryable(self):
        w = self.w
        w.url.setText(URL)
        with mock.patch.object(gui, "PY", str(self.root / "absent.exe")):
            w.fetch_info()
            if w.info is not None:
                w.info.waitForStarted(2000)
            APP.processEvents()
        self.assertIsNone(w.info)
        self.assertFalse(w.bufs)
        self.assertFalse(w.decoders)
        self.assertTrue(w.go.isEnabled())
        self.assertEqual(w.info_done_url, "")

    def test_unicode_split_and_missing_final_newline(self):
        w = self.w
        w.url.setText(URL)
        w.info_timer.stop()
        w.info_for = w.info_url = URL
        p = w.info = w.make_proc([], info=True)
        self.assertEqual(p.processEnvironment().value("ROUTEDL_GUI"), "1")
        raw = (gui.INFO_PREFIX + '{"tool":"yt","title":"Снег"}').encode()
        split = raw.index("С".encode()) + 1
        with mock.patch.object(p, "readAllStandardOutput", side_effect=[raw[:split], raw[split:]]):
            w.on_output(p)
            w.on_output(p)
        w.on_finished(p, 0)
        self.assertEqual(w.title_lbl.text(), "Снег")

    @unittest.skipUnless(os.name == "nt", "Windows Job Objects")
    def test_process_cancel_leaves_no_child(self):
        p = child_process(self.w)
        script = ("import subprocess,sys,time; "
                  "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)']); "
                  "print(child.pid,flush=True);time.sleep(10)")
        p.start(sys.executable, ["-c", script])
        self.assertTrue(p.waitForReadyRead(5000), p.errorString())
        pid = int(bytes(p.readLine()).strip())
        if os.name == "nt":
            import ctypes as ct
            from ctypes import wintypes as wt
            kernel = ct.WinDLL("kernel32")
            kernel.OpenProcess.argtypes = wt.DWORD, wt.BOOL, wt.DWORD
            kernel.OpenProcess.restype = wt.HANDLE
            handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            self.assertTrue(handle)
            self.addCleanup(kernel.CloseHandle, wt.HANDLE(handle))
        stop_tree(p)
        self.assertTrue(p.waitForFinished(4000))
        if os.name == "nt":
            self.assertEqual(kernel.WaitForSingleObject(wt.HANDLE(handle), 2000), 0)


if __name__ == "__main__":
    unittest.main()
