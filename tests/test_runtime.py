"""Регрессии на границах GUI, CLI и хранилища. Без внешней сети и данных пользователя."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import routedl_cli as cli
import routedl_config as config
import routedl_engine as engine
import routedl_names as names
from routedl_gurl import normalize_url, valid_url, redact_links
from routedl_jobs import queue_items, restore_job
import routedl_paths as paths
from routedl_report import format_record, valid_record
import routedl_sel as selection
import routedl_storage as storage
from routedl_stream import EventCounter, OutputTail, Watchdog, progress_fields

URL = "https://example.org/set?a=1#title"


class Profile(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.cfg = self.root / "routedl.json"
        self.enterContext(mock.patch.dict(os.environ, ROUTEDL_DATA_DIR=work.name, ROUTEDL_DOWNLOADS=""))
        self.enterContext(mock.patch.object(config, "CFG_PATH", self.cfg))


class Storage(Profile):
    def test_bad_types_do_not_enable_settings(self):
        storage.save_json(self.cfg, {"downloads": [], "nodes": "false", "list_urls": "broken", "lang": 1})
        self.assertEqual(config.load_cfg(), {})
        self.assertEqual(config.downloads_dir(), str(self.root / "downloads"))
        for value in (True, None, "NaN", "inf", "?", -1, 2000, [], {}):
            self.assertEqual(config.number(value, 16, 0, 100), 16)
        self.assertEqual(config.number("0", 2, 0, 100), 0)

    def test_paths_and_preserved_settings(self):
        self.assertTrue(config.save_cfg(lang="ru", downloads="my files", unknown={"x": 1}))
        self.assertTrue(config.save_cfg(theme="light"))
        self.assertEqual(config.load_cfg()["unknown"], {"x": 1})
        self.assertEqual(config.downloads_dir(), str(self.root / "my files"))
        with mock.patch.dict(os.environ, ROUTEDL_DOWNLOADS=str(self.root / "other")):
            self.assertEqual(config.downloads_dir(), str(self.root / "other"))

    def test_installed_and_portable_custom_locations(self):
        data = self.root / "user"
        with mock.patch.dict(os.environ, ROUTEDL_DATA_DIR="", LOCALAPPDATA=str(data)), \
                mock.patch.object(paths, "get_base_dir", return_value=str(self.root)):
            self.assertEqual(paths.get_data_dir(), str(self.root))
            (self.root / "installed.flag").touch()
            self.assertEqual(paths.get_data_dir(), str(data / "RouteDL"))
            (self.root / "portable.flag").touch()
            self.assertEqual(paths.get_data_dir(), str(self.root))

    def test_failed_replace_or_dump_preserves_original(self):
        storage.save_json(self.cfg, {"v": "до"})
        with mock.patch("os.replace", side_effect=PermissionError):
            self.assertFalse(storage.save_json(self.cfg, {"v": "после"}, retries=1))
        self.assertFalse(storage.save_json(self.cfg, {"v": object()}))
        self.assertEqual(storage.load_json(self.cfg, {}), {"v": "до"})
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_update_merges_different_processes(self):
        program = ("import sys; from routedl_storage import update_json; "
                   "assert all(update_json(sys.argv[1], {sys.argv[2]: i}) for i in range(5))")
        with contextlib.ExitStack() as stack:
            procs = [stack.enter_context(subprocess.Popen(
                [sys.executable, "-c", program, str(self.cfg), str(k)], cwd=cli.BASE
            )) for k in range(3)]
            self.assertEqual([p.wait(20) for p in procs], [0, 0, 0])
        self.assertEqual(storage.load_json(self.cfg, {}), {"0": 4, "1": 4, "2": 4})

    def test_jsonl_tail_spans_chunks_and_skips_malformed_records(self):
        path = self.root / "history.jsonl"
        path.write_text('{"n":0}\n[]\n{"n":1}\n', encoding="utf-8")
        self.assertTrue(storage.append_record(path, {"n": 2, "text": "Я" * 80000}))
        with path.open("ab") as f:
            f.write(b'null\n{"n":3}\n{"partial"')
        self.assertEqual([r["n"] for r in storage.read_records(path, 2)], [2, 3])
        self.assertEqual([r["n"] for r in storage.read_records(path, 3, lambda r: r["n"] % 2)], [1, 3])

    def test_report_rotation(self):
        path = self.root / "report.jsonl"
        for n in range(6):
            storage.append_record(path, {"n": n}, keep=3, threshold=10)
        self.assertEqual(storage.read_records(path, 10), [{"n": 3}, {"n": 4}, {"n": 5}])

    def test_partial_tail_and_oversized_records_are_skipped(self):
        path = self.root / "history.jsonl"
        path.write_bytes(b'{"n":1}\n{"too_long":"' + b"x" * (2 ** 21) + b'"}\n{"n":3}\n{"broken":')
        self.assertTrue(storage.append_record(path, {"n": 4}))
        self.assertEqual(storage.read_records(path, 0), [])
        self.assertEqual(storage.read_records(path, 10), [{"n": 1}, {"n": 3}, {"n": 4}])
        self.assertFalse(storage.append_record(path, {"x": "a" * 2 ** 20}))

    def test_jsonl_line_at_block_boundary(self):
        path = self.root / "history.jsonl"
        for size in (65535, 65536, 65537, 131072):
            path.write_bytes(b'{"n":1}\n{"n":2}' + b" " * (size - 7))
            self.assertEqual(storage.read_records(path, 2), [{"n": 1}, {"n": 2}])


class Input(unittest.TestCase):
    def test_one_http_link_without_credentials(self):
        for text in ("https://", "https:///bad", "http://host:99999/", "http://host:abc", "http://[::1",
                     "https://foo bar/", "https://foo/\rbar", "https://a/b\nhttps://c/d", "http://user:pw@a/b",
                     "ftp://foo", "http://a\\b", "file:///test", None, [], "https://a/\x00x", "https://a/\udcff"):
            self.assertFalse(valid_url(text), text)
        for text in ("https://пример.рф/лист", "https://a.org/1?q=a%20b#c", "http://[::1]:8000/", "a.org"):
            self.assertTrue(valid_url(normalize_url(text)), text)
        self.assertEqual(redact_links("check " + URL), "check example.org/set")

    def test_gallery_range_matches_info_limit(self):
        for bad in ("9" * 5000, "0-2", "1-1001", "3,2-1", "1\n", "a", None, True):
            self.assertFalse(selection.valid_select(bad))
            with self.assertRaises(ValueError):
                selection.expand_select(bad)
        self.assertEqual(len(selection.expand_select("1-1000,3-4")), 1000)

    def test_restore_keeps_selection_updates_script_path(self):
        args = ["-u", "old_cli.py", URL, "--tool", "gallery", "--select", "2-4", "--expect-sig", "c:0123456789ab"]
        record = {"args": args, "url": URL, "total": 9, "gallery": True, "sub": "gallery", "title": "test"}
        job = restore_job(record, "new_cli.py")
        self.assertEqual(job["state"], "restored")
        self.assertEqual(job["args"][1], "new_cli.py")
        self.assertEqual(job["total"], 3)
        self.assertEqual(len(queue_items([job, dict(job, state="fail"), dict(job, state="ok")])), 1)
        self.assertEqual(record["args"][1], "old_cli.py")

    def test_restore_accepts_only_download_options(self):
        for args in (["other", "x", URL], ["-u", "x", URL + "2"], ["-u", "x", URL, "--info"],
                     ["-u", "x", URL, "--quality"], ["-u", "x", URL, "--select", "1"],
                     ["-u", "x", URL, "--playlist", "--playlist"], ["-u", "x", URL, "--audio", {}]):
            self.assertIsNone(restore_job({"url": URL, "args": args}, "cli"))
        self.assertEqual(restore_job({"url": URL, "args": ["-u", "x", URL, "--audio", "mp3"]}, "c")["sub"], "audio")

    def test_redacted_report_uses_known_fields_only(self):
        row = dict(time="2026-05-01 12:34", domain="private.example", trace=[
            {"rung": "direct", "status": "ran", "sec": 1.5, "strategy": URL, "cc": URL}, None,
            {"rung": URL, "status": "skip", "sec": 0.1}], ok=True, sec=2, rc=0, start=URL)
        self.assertTrue(valid_record(row))
        self.assertFalse(valid_record({}))
        text = format_record(row, "salt", cli.STRATEGIES)
        self.assertNotIn("example", text)
        self.assertNotIn("12:34", text)
        self.assertIn("direct:ran", text)


class Stream(Profile):
    def test_incremental_event_count(self):
        path = self.root / "events.log"
        reader = EventCounter(path)
        self.assertEqual(reader.read(), 0)
        path.write_bytes(b"P|folder\nA|one\nS|un")
        self.assertEqual(reader.read(), 1)
        self.assertEqual(reader.read(), 1)
        with path.open("ab") as f:
            f.write(b"finished\r\nE|file\n")
        self.assertEqual(reader.read(), 2)
        path.write_bytes(b"P|x\n")
        self.assertEqual(reader.read(), 0)

    def test_log_budget_retains_error_and_last_line(self):
        buf = OutputTail(80)
        buf.append("ERROR:\n")
        buf.append("network timeout\n")
        for i in range(1000):
            buf.append(f"message {i}\n")
        self.assertLessEqual(buf.size, 80)
        self.assertIn("timeout", cli.err_lines(buf.text()))
        self.assertIn("message 999", buf.text())

    def test_progress(self):
        line = "[download]  53.1% of ~ 300.8MiB at  7.2MiB/s ETA 01:10:08"
        self.assertEqual(progress_fields(line), dict(percent=53.1, total="300.8MiB", speed="7.2MiB/s", eta="01:10:08"))
        self.assertEqual(progress_fields("[download] 100% of 1MiB in 2s")["percent"], 100)
        self.assertIsNone(progress_fields("[download] 1000%"))

    def test_process_stops_watchdog_and_avoids_duplicate_percentage_in_gui(self):
        output = io.StringIO()
        cmd = [sys.executable, "-c", "print('[download] 40% of 3MiB at 1MiB/s ETA 00:02')"]
        with mock.patch.dict(os.environ, ROUTEDL_GUI="1"), contextlib.redirect_stdout(output):
            self.assertEqual(cli.run(cmd, "yt")[0], 0)
        self.assertNotIn("[download]", output.getvalue())
        self.assertEqual(output.getvalue().count('"type": "progress"'), 1)
        self.assertFalse(any(t.name == "RouteDL-watchdog" for t in threading.enumerate()))

    def test_timeout_once_and_no_kill_after_exit(self):
        proc = mock.Mock()
        proc.poll.return_value = None
        killed = threading.Event()
        with Watchdog(proc, lambda p: killed.set(), first=0.01, stall=1, post_stall=2, interval=0.005) as watch:
            self.assertTrue(killed.wait(2))
        self.assertEqual(watch.timed_out, 0.01)
        self.assertFalse(watch.thread.is_alive())
        proc.poll.return_value = 0
        killer = mock.Mock()
        with Watchdog(proc, killer, first=0.001, stall=1, post_stall=2, interval=0.001):
            time.sleep(0.01)
        killer.assert_not_called()


class Engine(Profile):
    def test_commands_ignore_other_app_configs(self):
        self.assertIn("--ignore-config", engine.engine_command("yt_dlp"))
        self.assertIn("--config-ignore", engine.engine_command("gallery_dl"))
        self.assertIn("extractor.proxy-env=false", engine.engine_command("gallery_dl"))
        self.assertEqual(cli.pick_tool("https://example.org/FILE.MP4?q=1")[0], "yt")
        self.assertEqual(cli.pick_tool("https://example.org/image.webp")[0], "gallery")

    def test_explicit_route_for_both_engines_and_metadata(self):
        for info in (True, False):
            cmd = cli.build_cmd("yt", URL, None, None, False, "1080", info=info)
            self.assertEqual(cmd[cmd.index("--proxy") + 1], "")
            for name in ("yt", "gallery"):
                proxy = "socks5h://127.0.0.1:8080"
                cmd = cli.build_cmd(name, URL, proxy, None, False, "1080", info=info)
                self.assertEqual(cmd.count("--proxy"), 1)
                self.assertEqual(cmd[cmd.index("--proxy") + 1], proxy)

    def test_only_explicit_playlist_download_can_fetch_multiple_items(self):
        single = cli.build_cmd("yt", URL, None, None, False, "1080")
        self.assertIn("--no-playlist", single)
        self.assertEqual(single[single.index("--playlist-items") + 1], "1")
        playlist = cli.build_cmd("yt", URL, None, None, False, "1080", playlist=True)
        self.assertIn("--yes-playlist", playlist)
        self.assertNotIn("--playlist-items", playlist)
        info = cli.build_cmd("yt", URL, None, None, False, "1080", info=True)
        self.assertNotIn("--playlist-items", info)
        self.assertEqual(cli.summarize_info('{"_type":"multi_video","entries":[{},{}]}')["playlist"]["count"], 2)

    def test_missing_metadata_is_a_failed_check(self):
        ctx = dict(url=URL, tool="yt", quality="1080", info=True)
        with mock.patch.object(cli, "run", return_value=(0, "no metadata", 0)), contextlib.redirect_stdout(io.StringIO()):
            self.assertNotEqual(cli.run_job(ctx, None)[0], 0)

    def test_not_found_and_rate_limit_do_not_change_route(self):
        for error in ("ERROR: Unable to download webpage: HTTP Error 404: Not Found",
                      "ERROR:\nUnable to download video data: HTTP Error 410",
                      "ERROR: Unable to download webpage: HTTP Error 429: Too Many Requests",
                      "[extractor][error] HttpError: 404",
                      "[downloader.http][warning] '404 Not Found' for 'https://example.org/a.png'"):
            ctx = {"trace": [], "chain": False}
            with self.subTest(error=error), contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch.dict(cli.RUNGS, direct=mock.Mock(return_value=("ran", 1, error)),
                                    dpi=mock.Mock(side_effect=AssertionError)):
                self.assertEqual(cli.ladder(["direct", "dpi"], 0, ctx), (1, "direct", False))
                self.assertTrue(ctx["perm"])
                self.assertEqual(ctx["trace"][0]["err"], "http")

    def test_retry_only_on_network_failure_after_final_route(self):
        for error, tries in (("Unable to download webpage: HTTP Error 404", 1),
                             ("Unable to download webpage: HTTP Error 429", 1),
                             ("Unable to download video data: HTTP Error 403", 1),
                             ("Unable to download webpage: Private video", 1),
                             ("Unable to download webpage: connection reset", 2)):
            ctx = dict(url=URL, tool="yt", quality="1080", info=False, audio=None, cover=False, playlist=False, final=True)
            with self.subTest(error=error), mock.patch.object(cli, "run", return_value=(1, "ERROR: " + error, 0)) as run, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.run_job(ctx, None)[0], 1)
                self.assertEqual(run.call_count, tries)

    def test_gallery_does_not_repeat_the_whole_set_for_a_missing_file(self):
        error = "[downloader.http][warning] '404 Not Found' for 'https://example.org/a.png'\n[download][error] Failed to download a.png"
        ctx = dict(url=URL, tool="gallery", quality="1080", info=False, audio=None, cover=False, playlist=False)
        with mock.patch.object(cli, "run", return_value=(4, error, 3)) as run, \
                mock.patch.object(cli, "names_setup", return_value=None), mock.patch.object(cli, "EVENT_DIR", self.root):
            self.assertEqual(cli.run_job(ctx, None)[0], 4)
            run.assert_called_once()

    def test_successful_large_response_skips_error_parsing(self):
        ctx = {"trace": [], "chain": False}
        with mock.patch.dict(cli.RUNGS, direct=lambda ctx: ("ran", 0, "ERROR: title only")), \
                mock.patch.object(cli, "err_lines", side_effect=AssertionError), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.ladder(["direct"], 0, ctx), (0, "direct", False))
        self.assertIsNone(ctx["trace"][0]["err"])

    def test_audio_container_without_codec(self):
        for ext in ("wav", "ogg", "m4a", "aac", "aiff"):
            with self.subTest(ext=ext):
                url = f"https://example.org/file.{ext}?q=1"
                self.assertEqual(cli.pick_tool(url)[0], "yt")
                fmt = dict(vcodec="none", video_ext="none", audio_ext=ext, ext=ext)
                info = cli.summarize_info(json.dumps({"direct": True, "formats": [fmt]}))
                self.assertFalse(info["has_video"])
                self.assertEqual(info["audio"], {"codec": "", "abr": 0, "ext": ext})

    def test_video_without_known_codec_and_best_separate_audio(self):
        formats = [dict(vcodec="none", acodec="none", ext="mhtml", height=45),
                   dict(vcodec="none", acodec="opus", abr=128.3, ext="webm"),
                   dict(video_ext="mp4", ext="mp4", acodec="mp4a.40.2", height=1080)]
        info = cli.summarize_info(json.dumps({"formats": formats}))
        self.assertEqual(info["heights"], [1080])
        self.assertTrue(info["has_video"])
        self.assertEqual(info["audio"], {"codec": "opus", "abr": 128, "ext": "webm"})
        video = cli.summarize_info(json.dumps({"formats": [dict(video_ext="mp4", audio_ext="none")]}))
        self.assertTrue(video["has_video"])
        self.assertNotIn("audio", video)

    def test_original_audio_preserves_metadata_and_percent_in_folder(self):
        with mock.patch.object(cli, "DOWNLOADS", "100% local"):
            cmd = cli.build_cmd("yt", "https://example.org/file.WAV?demo=1", None, "best", False, "1080")
            self.assertNotIn("--embed-metadata", cmd)
            self.assertIn("100%% local", cmd[cmd.index("-o") + 1])
            self.assertIn("%(title)s", cmd[cmd.index("-o") + 1])
        self.assertIn("--embed-metadata", cli.build_cmd("yt", URL, None, "mp3", False, "1080"))

    def test_playlist_count_with_incomplete_metadata(self):
        for data, expected in (({"entries": [{}]}, 1), ({"entries": 3}, 0), ({"playlist_count": 173}, 173)):
            self.assertEqual(cli.summarize_info(json.dumps(dict(data, _type="playlist")))["playlist"]["count"], expected)

    def test_direct_image_uses_extractor_and_avoids_repeated_processes(self):
        url = "https://example.org/photos/north.PNG?size=small"
        self.assertTrue(cli.direct_image(url))
        ctx = {"tool": "gallery", "url": url, "direct_image": True, "info": True}
        with mock.patch.object(cli, "probe_origin", return_value=200) as probe, \
                mock.patch.object(cli, "run", side_effect=AssertionError), \
                mock.patch.object(cli, "gdl_hosts", side_effect=AssertionError), \
                mock.patch.object(cli, "probe_names", side_effect=AssertionError):
            self.assertEqual(cli.rung_direct(ctx), ("ran", 0, ""))
            probe.assert_called_once_with(url, None, 4, follow=True)
            info = ctx["gallery_info"]
            self.assertEqual(info, cli.gallery_info(url, url))
            self.assertFalse(cli.names_plan(ctx, None)["rule"])
            self.assertEqual(cli.list_sig(ctx, None, None)[0], info["sig"])
            cli.thumbs_info(ctx, info, "proxy")
            self.assertNotIn("thumbs", info)
            cli.thumbs_info(ctx, info, "direct")
            self.assertEqual(info["thumbs"], [url])

    def test_direct_image_requires_a_successful_response(self):
        ctx = dict(url="https://example.org/missing.jpg", tool="gallery", info=True, direct_image=True)
        for code in (None, 204, 205, 302, 404, 410, 500):
            with self.subTest(status=code), mock.patch.object(cli, "probe_origin", return_value=code), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.rung_direct(ctx)[:2], ("ran", 1))
                self.assertNotIn("gallery_info", ctx)

    def test_gallery_page_with_image_extension_is_not_a_direct_link(self):
        with mock.patch("gallery_dl.extractor.find", return_value=mock.Mock(category="album")):
            self.assertFalse(cli.direct_image("https://example.org/album/title.jpg"))

    def test_gallery_host_checks_only_new_addresses_on_second_pass(self):
        first = {"cdn.example.org": "https://cdn.example.org/1"}
        second = dict(first, **{"images.example.org": "https://images.example.org/2"})
        with mock.patch.object(cli, "gdl_hosts", side_effect=[first.copy(), second]), \
                mock.patch.object(cli, "probe_origin", return_value=200) as probe:
            self.assertTrue(cli.hosts_ok({"tool": "gallery", "url": URL}, None))
        self.assertCountEqual([c.args[0] for c in probe.call_args_list], list(second.values()))

    def test_incomplete_or_stale_entry_list_is_not_used_for_selection(self):
        urls = "https://example.org/a.jpg\nhttps://example.org/b.jpg\n"
        ctx = dict(url=URL, tool="gallery", info=True, quality="1080", g_proxy="other", g_text=urls)
        with mock.patch.object(cli, "run", side_effect=[(1, urls, 0), (0, urls, 0)]), \
                mock.patch.object(cli, "NAMES_CACHE_DIR", str(self.root / "cache")), \
                mock.patch.object(cli, "probe_names", return_value=None):
            self.assertEqual(cli.run_job(ctx, None)[0], 0)
        self.assertEqual(ctx["gallery_info"]["granularity"], "all")
        self.assertNotIn("sig", ctx["gallery_info"])

    def test_installed_engine_used_without_pythonpath(self):
        site = self.root / "engines" / "gallery_dl"
        site.mkdir(parents=True)
        (site / "__init__.py").write_text("", encoding="utf-8")
        (site / "__main__.py").write_text("print('engine fixture')", encoding="utf-8")
        cmd = engine.engine_command("gallery_dl") + ["--version"]
        env = dict(os.environ, PYTHONPATH="")
        self.assertEqual(subprocess.check_output(cmd, env=env, text=True, timeout=15).strip(), "engine fixture")

    def test_failed_engine_update_preserves_previous(self):
        target = self.root / "engines"
        target.mkdir()
        (target / "working").touch()
        with mock.patch.object(engine.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "pip")):
            with self.assertRaises(subprocess.CalledProcessError):
                engine.install_update()
        self.assertTrue((target / "working").is_file())
        self.assertFalse(list(self.root.glob("engines-*")))

    def simulate_update(self, fail_switch):
        target = self.root / "engines"
        target.mkdir()
        (target / "working").touch()
        replace = os.replace
        checks = []

        def fake_run(args, **kw):
            self.assertTrue(kw["check"])
            if "--target" in args:
                root = Path(args[args.index("--target") + 1])
                for module in ("yt_dlp", "gallery_dl"):
                    (root / module).mkdir(parents=True)
                    (root / module / "__main__.py").touch()
            else:
                self.assertEqual(args[-1], "--version")
                checks.append(args[args.index("--run") + 2])

        def switch(src, dest):
            if fail_switch and Path(src).name == "new":
                raise PermissionError("test: switch failed")
            return replace(src, dest)

        with mock.patch.object(engine.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(engine.os, "replace", side_effect=switch):
            if fail_switch:
                with self.assertRaises(PermissionError):
                    engine.install_update()
            else:
                engine.install_update()
        self.assertCountEqual(checks, ["yt_dlp", "gallery_dl"])
        self.assertFalse(list(self.root.glob("engines-*")))
        self.assertEqual((target / "working").is_file(), fail_switch)
        self.assertEqual((target / "yt_dlp/__main__.py").is_file(), not fail_switch)

    def test_rollback_after_switch_fails(self):
        self.simulate_update(True)

    def test_successful_update_checks_both_engines_and_cleans_up(self):
        self.simulate_update(False)

    def test_plan_refreshed_if_gallery_has_changed(self):
        cache = str(self.root / "cache")
        ctx = {"url": URL, "expect_sig": "r:0123456789ab"}
        with mock.patch.object(cli, "NAMES_CACHE_DIR", cache), \
                mock.patch.object(cli, "probe_names", side_effect=lambda *_: names.make_plan([])) as probe:
            cli.names_plan(dict(ctx), None)
            cli.names_plan(dict(ctx), None)
            self.assertEqual(probe.call_count, 1)
            cli.names_plan(dict(ctx, expect_sig="r:1123456789ab"), None)
            self.assertEqual(probe.call_count, 2)
            cli.names_plan(dict(ctx, refresh=True), None)
            self.assertEqual(probe.call_count, 3)

    def test_plan_cleanup_does_not_read_other_plans_or_touch_unrelated_files(self):
        cache = self.root / "cache"
        plan = names.make_plan([])
        names.cache_put(cache, "one", plan)
        other = cache / "unrelated.json"
        other.write_text("test", encoding="utf-8")
        os.utime(other, (1000, 1000))
        with mock.patch.object(names, "_read", side_effect=AssertionError):
            names.cache_put(cache, "two", plan)
        self.assertEqual(other.read_text(encoding="utf-8"), "test")
        self.assertEqual(names.cache_get(cache, "one"), plan)

    def test_plan_with_unknown_rule_is_rebuilt(self):
        cache = str(self.root / "cache")
        plan = names.make_plan([])
        self.assertTrue(names.valid_plan(plan))
        invalid = dict(plan, rule={"unrecognized": "value"})
        self.assertFalse(names.valid_plan(invalid))
        for bad in (invalid, {}, {"rule": []}):
            names.cache_put(cache, cli.plan_key(URL), bad)
            with mock.patch.object(cli, "NAMES_CACHE_DIR", cache), \
                    mock.patch.object(cli, "probe_names", return_value=plan) as probe:
                self.assertEqual(cli.names_plan({"url": URL}, None), plan)
                probe.assert_called_once()

    def test_info_does_not_create_destination_or_probe_unrelated_hosts(self):
        url = "http://127.0.0.1:8123/test.mp4"
        with mock.patch.object(sys, "argv", ["cli", url, "--info", "--route", "direct"]), \
                mock.patch.object(cli, "DOWNLOADS", str(self.root / "downloads")), \
                mock.patch.object(cli, "CACHE", str(self.root / "routes.json")), \
                mock.patch.object(cli, "probe_origin", return_value=200) as probe, \
                mock.patch.object(cli, "run", return_value=(0, json.dumps({"title": "Test"}), 0)), \
                mock.patch.object(cli, "net_ok", side_effect=AssertionError), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(), 0)
            probe.assert_not_called()
        self.assertFalse((self.root / "downloads").exists())

    def test_only_pages_need_a_separate_check_of_the_site_root(self):
        origin = "http://127.0.0.1:8123/"
        with mock.patch.object(cli, "probe_origin", return_value=200) as probe, \
                mock.patch.object(cli, "run_job", return_value=(0, "")):
            for ext in (".mp4", ".M4A", ".jpg"):
                ctx = dict(origin=origin, url=origin + "test" + ext + "?x=1", info=False,
                           tool="gallery" if ext == ".jpg" else "yt", direct_image=ext == ".jpg")
                self.assertEqual(cli.rung_direct(ctx)[1], 0)
            probe.assert_not_called()
            self.assertEqual(cli.rung_direct(dict(origin=origin, url=origin + "page", info=True, tool="yt"))[1], 0)
            probe.assert_called_once_with(origin, None, 4)


if __name__ == "__main__":
    unittest.main()
