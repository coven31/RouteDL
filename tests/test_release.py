"""Проверки состава Windows-сборок на маленьких локальных примерах."""
import base64
import contextlib
import csv
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from tools import pack_runtime, verify_release as release


class Release(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_checksums_require_every_artifact_and_detect_changes(self):
        lines = []
        for name in (release.ZIP, release.SETUP):
            data = name.encode()
            (self.root / name).write_bytes(data)
            lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
        manifest = self.root / "SHA256SUMS.txt"
        manifest.write_text(lines[0], encoding="ascii")
        with self.assertRaisesRegex(ValueError, "Incomplete manifest"):
            release.verify_hashes(self.root, False)
        manifest.write_text("".join(lines), encoding="ascii")
        release.verify_hashes(self.root, False)
        (self.root / release.ZIP).write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            release.verify_hashes(self.root, False)

    def test_portable_only_has_a_separate_manifest(self):
        (self.root / release.ZIP).write_bytes(b"portable")
        (self.root / (release.ZIP + ".sha256")).write_text(
            f"{hashlib.sha256(b'portable').hexdigest()}  {release.ZIP}\n", encoding="ascii"
        )
        release.verify_hashes(self.root, True)

    def test_packed_records_drop_only_intentionally_removed_files(self):
        site = self.root / "Lib/site-packages"
        record = site / "sample.dist-info/RECORD"
        record.parent.mkdir(parents=True)
        module = site / "a,b.py"
        module.write_bytes(b"demo")
        digest = base64.urlsafe_b64encode(hashlib.sha256(b"demo").digest()).decode().rstrip("=")
        with record.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([
                [module.name, "sha256=" + digest, "4"],
                ["../../Scripts/sample.exe", "sha256=removed", "1234"],
                ["sample.dist-info/RECORD", "", ""],
            ])
        with self.assertRaisesRegex(ValueError, "Missing or duplicate"):
            release.verify_package_records(site)
        pack_runtime.trim_records(site, {self.root / "Scripts/sample.exe"})
        release.verify_package_records(site)
        module.write_bytes(b"oops")
        with self.assertRaisesRegex(ValueError, "Wheel file mismatch"):
            release.verify_package_records(site)
        module.unlink()
        pack_runtime.trim_records(site, set())
        with self.assertRaisesRegex(ValueError, "Missing or duplicate"):
            release.verify_package_records(site)

    def test_unlisted_package_file_prevents_release(self):
        site = self.root / "site-packages"
        site.mkdir()
        (site / "extra.py").touch()
        with self.assertRaisesRegex(ValueError, "missing from RECORD"):
            release.verify_package_records(site)

    def test_zip_excludes_local_state_and_installed_marker(self):
        archive = self.root / release.ZIP
        dest = self.root / "extract"
        for entry in ("history.jsonl", "queue.json", "installed.flag", "cache/file.jpg", "downloads/demo.mp4",
                      "engines/yt_dlp/__init__.py", "routedl.json", "__pycache__/module.pyc", ".routedl.lock"):
            with self.subTest(entry=entry), zipfile.ZipFile(archive, "w") as file:
                file.writestr("RouteDL/portable.flag", "")
                file.writestr("RouteDL/" + entry, "data")
            with self.assertRaises(ValueError):
                release.unpack(archive, dest)
            self.assertFalse(dest.exists())

    def test_installers_match_file_sets_and_contents(self):
        portable = self.root / "portable"
        portable.mkdir()
        (portable / "portable.flag").touch()
        (portable / "RouteDL.exe").write_bytes(b"launcher")
        for kind, uninstaller in (("inno", ("unins000.dat", "unins000.exe")), ("nsis", ("Uninstall.exe",))):
            target = self.root / kind
            target.mkdir()
            for name in (*uninstaller, "installed.flag"):
                (target / name).touch()
            launcher = target / "RouteDL.exe"
            with self.assertRaisesRegex(ValueError, "missing"):
                release.compare_payloads(portable, target, kind)
            launcher.write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "Different content"):
                release.compare_payloads(portable, target, kind)
            launcher.write_bytes(b"launcher")
            release.compare_payloads(portable, target, kind)
            (target / "unrelated.txt").touch()
            with self.assertRaisesRegex(ValueError, "extra"):
                release.compare_payloads(portable, target, kind)


@unittest.skipUnless(os.name == "nt", "Windows PowerShell and file sharing")
class Publishing(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "Сборка 100% 日本語"
        self.build = self.root / "build"
        self.work = self.build / "release-test"
        self.output = self.root / "release"
        self.app = self.build / "app"
        self.names = (release.ZIP, release.SETUP, "SHA256SUMS.txt")
        for parent, app, output, data in ((self.build, self.app, self.output, b"old"),
                                         (self.work, self.work / "RouteDL", self.work, b"new")):
            app.mkdir(parents=True)
            output.mkdir(exist_ok=True)
            (app / "RouteDL.exe").write_bytes(data)
            (app / "installed.flag").touch()
            (parent / "uninstall-files.nsh").write_bytes(data)
            for name in self.names:
                (output / name).write_bytes(data)

    def publish(self, output=None):
        script = release.ROOT / "tools/publish_release.ps1"
        env = dict(os.environ, SCRIPT=str(script), SOURCE=str(self.work), DEST=str(output or self.output))
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
             "$ErrorActionPreference='Stop'; & $env:SCRIPT -Work $env:SOURCE -OutputDir $env:DEST "
             "-Files RouteDL-Portable.zip,RouteDL-Setup.exe,SHA256SUMS.txt"],
            env=env, cwd=self.root, capture_output=True, timeout=30
        )

    def assert_published(self, data):
        for path in (self.app / "RouteDL.exe", self.build / "uninstall-files.nsh",
                     *(self.output / name for name in self.names)):
            self.assertEqual(path.read_bytes(), data, path)
        self.assertFalse((self.build / ".publish.lock").exists())

    def test_existing_shortcut_switches_from_pythonw_to_the_app(self):
        # И путь к EXE, и путь к ярлыку должны работать вне системной кодировки.
        folder = self.root / "Меню 日本語"
        folder.mkdir()
        (self.app / "pythonw.exe").touch()
        env = dict(os.environ, SCRIPT=str(release.ROOT / "tools/windows.ps1"),
                   FOLDER=str(folder), APP_DIR=str(self.app))
        script = """
            $ErrorActionPreference = 'Stop'
            . $env:SCRIPT
            $shell = New-Object -ComObject Shell.Application
            $menu = $shell.NameSpace([IO.Path]::GetFullPath($env:FOLDER))
            $app = [IO.Path]::GetFullPath($env:APP_DIR)
            $exe = Join-Path $app 'RouteDL.exe'
            Set-RouteShortcut $env:FOLDER $env:APP_DIR
            $old = $menu.ParseName('RouteDL.lnk').GetLink
            if ($old.Path -ne $exe) { throw 'Incorrect new shortcut' }
            $old.Path = Join-Path $app 'pythonw.exe'
            $old.Arguments = 'routedl_gui.py'
            $old.SetIconLocation($old.Path, 0)
            $old.Save()
            Set-RouteShortcut $env:FOLDER $env:APP_DIR
            $link = $menu.ParseName('RouteDL.lnk').GetLink
            $icon = ''
            $index = $link.GetIconLocation([ref]$icon)
            if ($link.Path -ne $exe -or $link.Arguments -or $link.WorkingDirectory -ne $app `
                -or $icon -ne $exe -or $index -ne 0) { throw 'Incorrect upgraded shortcut' }
        """
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            env=env, cwd=self.root, capture_output=True, timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_locked_manifest_rolls_back_every_prior_move_and_allows_retry(self):
        # Windows запрещает переименование открытого файла до закрытия дескриптора.
        with (self.output / "SHA256SUMS.txt").open("rb"):
            self.assertNotEqual(self.publish().returncode, 0)
        self.assert_published(b"old")
        self.assertFalse(list(self.root.rglob("*.previous-*")))
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_published(b"new")
        self.assertFalse(list(self.root.rglob("*.previous-*")))

    def test_unknown_app_directory_does_not_replace_release_files(self):
        (self.app / "RouteDL.exe").unlink()
        keep = self.app / "keep.txt"
        keep.write_bytes(b"personal")
        self.assertNotEqual(self.publish().returncode, 0)
        self.assertEqual(keep.read_bytes(), b"personal")
        for name in self.names:
            self.assertEqual((self.output / name).read_bytes(), b"old")

    def test_old_build_with_extra_files_is_retained_and_not_packaged(self):
        keep = Path("downloads/user.png")
        (self.app / keep).parent.mkdir()
        (self.app / keep).write_bytes(b"personal")
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_published(b"new")
        self.assertFalse((self.app / keep).exists())
        backup, = self.build.glob("app.previous-*")
        self.assertEqual((backup / keep).read_bytes(), b"personal")

    def test_rejects_output_under_directory_being_replaced(self):
        # В CI TEMP может быть задан через короткий псевдоним домашнего каталога.
        for app in {self.app, self.app.resolve()}:
            with self.subTest(app=app):
                self.assertNotEqual(self.publish(app / "release").returncode, 0)
                self.assert_published(b"old")
                self.assertFalse((self.app / "release").exists())


if __name__ == "__main__":
    unittest.main()
