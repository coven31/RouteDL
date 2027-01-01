"""Локальная проверка реальных yt-dlp, gallery-dl и ffmpeg без доступа к сайтам.

Запуск: python tools/smoke_media.py [папка приложения, например build/app]
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading


class Fixture(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.server.requests.append(self.path)
        if self.path == "/moved.png":
            self.send_response(302)
            self.send_header("Location", "/missing.png")
            self.end_headers()
            return
        super().do_GET()


def window_smoke(app, port, fixtures):
    """Запускается тем же python.exe, что и собранное приложение."""
    sys.path.insert(0, str(app))
    from PySide6.QtWidgets import QApplication
    import routedl_gui as gui
    import routedl_names as names
    from routedl_engine import engine_command
    from routedl_storage import read_records

    qapp = QApplication([])
    gui.apply_theme(qapp)
    window = gui.Window()
    media = Path(gui.downloads_dir())
    window.show()
    qapp.processEvents()
    sizes = {size.width() for size in window.windowIcon().availableSizes()}
    assert {16, 24, 32, 48, 256} <= sizes, f"Missing RouteDL icon sizes: {sizes}"

    def finish(p):
        if p is not None and not p.waitForFinished(45000):
            raise RuntimeError(f"Child failed to finish: {p.errorString()}")
        qapp.processEvents()

    def check(file):
        url = f"http://127.0.0.1:{port}/{file}"
        old_count = len(window.jobs)
        window.url.setText(url)
        assert window.go.src == "Проверить ссылку"
        window.go.click()
        qapp.processEvents()
        finish(window.info)
        assert window.info_done_url == url, (window.status.text(), window.log.toPlainText())
        assert len(window.jobs) == old_count and window.dl is None

    try:
        check("sample.mp4")
        assert not media.exists()
        window.go.click()
        finish(window.dl)
        assert window.jobs[-1]["state"] == "ok", window.log.toPlainText()
        assert next((media / "video").rglob("*.mp4")).read_bytes() == (fixtures / "sample.mp4").read_bytes()
        window.type.setCurrentIndex(1)
        window.go.click()
        finish(window.dl)
        assert window.jobs[-1]["state"] == "ok", window.log.toPlainText()
        assert next((media / "audio").rglob("*.mp3")).stat().st_size > 0
        window.type.setCurrentIndex(0)
        check("sound.wav")
        assert window.type.currentIndex() == 1 and window.audio_choice()[0] == "best", window.info_data
        window.go.click()
        finish(window.dl)
        assert window.jobs[-1]["state"] == "ok", window.log.toPlainText()
        assert next((media / "audio").rglob("*.wav")).read_bytes() == (fixtures / "sound.wav").read_bytes()
        check("image.png")
        assert window.gsel and window.gsel.n_selected == 1
        window.go.click()
        finish(window.dl)
        assert window.jobs[-1]["state"] == "ok", window.log.toPlainText()
        assert next((media / "gallery").rglob("*.png")).read_bytes() == (fixtures / "image.png").read_bytes()
        # У реального экстрактора id может быть числом, в выводе пробного прохода он строковый.
        plan = names.make_plan(names.parse_probe("A|same.png|None|12|None|None\nA|same.png|None|13|None|None"))
        config = names.write_settings(str(media / "names.json"), plan["rule"])
        renamed = media / "renamed"
        subprocess.run([*engine_command("gallery_dl"), "-c", config, "--option", 'extractor.keywords={"id":12}',
                        "-d", renamed, f"http://127.0.0.1:{port}/image.png"], check=True, timeout=30,
                       stdout=subprocess.DEVNULL)
        assert next(renamed.rglob("image_12.png")).read_bytes() == (fixtures / "image.png").read_bytes()
        kinds = [r["sub"] for r in read_records(gui.data_path("history.jsonl"), 4)]
        assert kinds == ["video", "audio", "audio", "gallery"], kinds
        window.clear_btn.click()
        assert not window.jobs and window.qlist.count() == 0
        assert json.loads(Path(gui.QUEUE).read_text(encoding="utf-8")) == []
    finally:
        window.close()
        qapp.processEvents()
    print("OK: Qt -> CLI -> video, MP3, original WAV, gallery; numeric filenames, history and queue verified.")


def smoke(app, work):
    py = app / "runtime/python/python.exe"
    if not py.exists():
        py = Path(sys.executable)
    cli = app / "routedl_cli.py"
    ffmpeg = app / "bin/ffmpeg.exe"
    ffprobe = app / "bin/ffprobe.exe"
    site = work / "fixtures"
    site.mkdir()
    media = work / "данные" / "100% local"
    env = dict(os.environ, TEMP=str(work), TMP=str(work), ROUTEDL_DATA_DIR=str(media.parent), ROUTEDL_DOWNLOADS=str(media),
               # Движки и проверка ссылки должны использовать явно выбранный маршрут.
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1",
               NO_PROXY="", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    for key in ("ROUTEDL_QUEUE", "ROUTEDL_FORCE_OFFLINE", "ROUTEDL_GUI"):
        env.pop(key, None)
    video = site / "sample.mp4"
    image = site / "image.png"
    subprocess.run([ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x3577EF:s=320x180:r=10",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "1", "-c:v", "libx264",
                    "-c:a", "aac", video], check=True, timeout=30)
    subprocess.run([ffmpeg, "-loglevel", "error", "-i", video, "-frames:v", "1", image], check=True, timeout=30)
    subprocess.run([ffmpeg, "-loglevel", "error", "-i", video, "-frames:v", "1", site / "cover.jpg"],
                   check=True, timeout=30)
    subprocess.run([ffmpeg, "-loglevel", "error", "-i", video, "-vn", "-metadata", "title=Original WAV",
                    site / "sound.wav"], check=True, timeout=30)
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Fixture, directory=str(site))) as srv:
        srv.requests = []
        base = f"http://127.0.0.1:{srv.server_port}"
        page = site / "page.html"
        page.write_text(
            '<html><head><title>RouteDL fixture</title>'
            f'<meta property="og:image" content="{base}/cover.jpg"></head>'
            f'<body><video controls poster="{base}/cover.jpg" src="{base}/sample.mp4"></video></body></html>',
            encoding="utf-8",
        )
        playlist = site / "playlist.html"
        (site / "second.mp4").write_bytes(video.read_bytes())
        playlist.write_text(
            '<html><head><title>Two clips</title></head><body>'
            f'<video controls src="{base}/sample.mp4"></video>'
            f'<video controls src="{base}/second.mp4"></video></body></html>', encoding="utf-8"
        )
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()

        def run(path, *args, expected=0):
            url = f"{base}/{path.name}"
            p = subprocess.run([py, "-B", "-X", "utf8", "-s", cli, "--route", "direct", url, *args], env=env, cwd=app,
                               encoding="utf-8", errors="replace", capture_output=True, timeout=60)
            if p.returncode != expected:
                raise RuntimeError(f"CLI rc={p.returncode}\n{p.stdout}\n{p.stderr}")
            print(f"OK: {path.name} {' '.join(args)} (rc={expected})", flush=True)
            return p.stdout

        def info(path, *args):
            output = run(path, "--info", *args)
            prefix = "[RouteDL-INFO] "
            data = [json.loads(s[len(prefix):]) for s in output.splitlines() if s.startswith(prefix)][-1]
            assert data["complete"] is True, output
            return data

        try:
            metadata = info(video)
            assert metadata["tool"] == "yt" and metadata["has_video"], metadata
            assert "/" not in srv.requests, srv.requests
            assert info(playlist, "--tool", "yt")["playlist"]["count"] == 2
            error = run(site / "moved.png", "--info", expected=1)
            assert "HTTP Error 404" in error and '"complete": true' not in error, error
            assert not media.exists()
            error = run(site / "missing.mp4", expected=1)
            assert "HTTP Error 404" in error and srv.requests.count("/missing.mp4") == 1, (error, srv.requests)
            run(video)
            downloaded = next((media / "video").rglob("*.mp4"))
            assert downloaded.read_bytes() == video.read_bytes()
            run(playlist, "--tool", "yt")
            assert len(list((media / "video").glob("*[[]playlist-1].mp4"))) == 1
            assert len(list((media / "video").rglob("*.mp4"))) == 2
            run(playlist, "--tool", "yt", "--playlist")
            assert len(list((media / "video" / "Two clips").glob("*.mp4"))) == 2
            for fmt, codec in (("mp3", "mp3"), ("m4a", "aac")):
                run(page, "--tool", "yt", "--audio", fmt, "--cover")
                audio = next((media / "audio").rglob("*." + fmt))
                result = subprocess.check_output(
                    [ffprobe, "-v", "error", "-show_entries", "stream=codec_name:stream_disposition=attached_pic",
                     "-of", "json", audio], timeout=20
                )
                streams = json.loads(result)["streams"]
                assert any(s["codec_name"] == codec for s in streams), streams
                assert any(s["disposition"]["attached_pic"] == 1 for s in streams), streams
            gallery = info(image, "--with-thumbs")
            assert gallery.get("count") == 1, gallery
            assert gallery["thumbs"] == gallery["items"] == [f"{base}/image.png"]
            args = ["--select", "1", "--expect-sig", gallery["sig"]]
            result = run(image, *args)
            assert '"saved": 1' in result, result
            assert next((media / "gallery").rglob("*.png")).read_bytes() == image.read_bytes()
            repeat = run(image, *args)
            assert '"skipped_existing": 1' in repeat, repeat
            gui_env = dict(env, ROUTEDL_DATA_DIR=str(work / "профиль Qt"),
                           ROUTEDL_DOWNLOADS=str(work / "профиль Qt" / "downloads"), QT_QPA_PLATFORM="offscreen")
            subprocess.run([py, "-B", "-X", "utf8", Path(__file__).resolve(), app,
                            "--window", str(srv.server_port), str(site)], env=gui_env, cwd=app,
                           check=True, timeout=160)
        finally:
            srv.shutdown()
            thread.join()
    print("OK: video and image match; ffprobe confirmed MP3 and M4A with cover art; existing file preserved.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    parser.add_argument("--window", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.window:
        window_smoke(args.app.resolve(), int(args.window[0]), Path(args.window[1]))
    else:
        with tempfile.TemporaryDirectory(prefix="routedl-smoke-") as directory:
            smoke(args.app.resolve(), Path(directory))
