"""Verify hashes, unzip a portable build and run the local media test there.

python tools/verify_release.py [release-directory] [--portable-only] [--inno ISCC.exe] [--nsis makensis.exe]
The optional installers use build/app, with shortcuts and application registration disabled.
"""
import argparse
import base64
import csv
import hashlib
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]
ZIP = "RouteDL-Portable.zip"
SETUP = "RouteDL-Setup.exe"
MARKERS = {"installed.flag", "portable.flag"}


def verify_hashes(folder, portable):
    manifest = folder / (ZIP + ".sha256" if portable else "SHA256SUMS.txt")
    pending = {ZIP} if portable else {ZIP, SETUP}
    for line in manifest.read_text(encoding="ascii").splitlines():
        expected, name = line.split("  ", 1)
        if name not in pending:
            raise ValueError(f"Unexpected artifact: {name}")
        with (folder / name).open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                raise ValueError(f"SHA-256 mismatch: {name}")
        pending.remove(name)
        print(f"OK: SHA-256 {name}", flush=True)
    if pending:
        raise ValueError(f"Incomplete manifest: {pending}")


def unpack(archive, dest):
    seen = set()
    with zipfile.ZipFile(archive) as zip_file:
        for member in zip_file.infolist():
            path = PurePosixPath(member.filename)
            if (not path.parts or path.parts[0] != "RouteDL" or ".." in path.parts
                    or "\\" in member.filename or ":" in member.filename or member.filename.casefold() in seen):
                raise ValueError(f"Invalid path in ZIP: {member.filename}")
            seen.add(member.filename.casefold())
            if len(path.parts) > 1:
                top = path.parts[1]
                if top in {"engines", "cache", "downloads", "tests"} or top.endswith((".json", ".jsonl", ".lock.tmp")):
                    raise ValueError(f"Unexpected data directory or file: {top}")
            if ("__pycache__" in path.parts or path.suffix in (".pyc", ".pyo", ".tmp", ".log")
                    or path.name in {".routedl.lock", "list.txt", "installed.flag"}):
                raise ValueError(f"Unexpected file: {path}")
        zip_file.extractall(dest)  # ZipFile verifies each member's CRC during extraction.
    print(f"OK: portable ZIP, {len(seen)} members", flush=True)
    return dest / "RouteDL"


def verify_package_records(site):
    """Every packaged wheel file must be present in RECORD, with its original size and digest."""
    site = site.resolve()
    pending = {p for p in site.rglob("*") if p.is_file()}
    total = len(pending)
    if not total:
        raise ValueError("Missing Python packages")
    for manifest in site.glob("*.dist-info/RECORD"):
        with manifest.open(encoding="utf-8", newline="") as src:
            for name, digest, size in csv.reader(src):
                path = Path(os.path.abspath(site / name))
                if path not in pending:
                    raise ValueError(f"Missing or duplicate wheel file: {name}")
                pending.remove(path)
                if path == manifest and not digest and not size:
                    continue  # RECORD itself has no digest (PEP 376).
                with path.open("rb") as f:
                    actual = base64.urlsafe_b64encode(hashlib.file_digest(f, "sha256").digest()).decode().rstrip("=")
                if digest != "sha256=" + actual or str(path.stat().st_size) != size:
                    raise ValueError(f"Wheel file mismatch: {name}")
    if pending:
        raise ValueError(f"File missing from RECORD: {min(pending).relative_to(site)}")
    print(f"OK: {total} Python package files match RECORD", flush=True)


def check_app(app, installed, env):
    marker = "installed.flag" if installed else "portable.flag"
    if {m for m in MARKERS if (app / m).is_file()} != {marker}:
        raise ValueError(f"Expected only {marker}")
    for name in ("RouteDL.exe", "routedl.ico", "routedl_gui.py", "routedl_cli.py", "bin/ffmpeg.exe",
                 "runtime/python/python.exe", "runtime/python/python3.dll", "THIRD_PARTY.md", "LICENSE",
                 "requirements-windows.lock"):
        if not (app / name).is_file():
            raise ValueError(f"Missing file: {name}")
    verify_package_records(app / "runtime/python/Lib/site-packages")
    py = app / "runtime/python/python.exe"
    expected = Path(env["LOCALAPPDATA"]) / "RouteDL" if installed else app
    subprocess.run([py, "-B", "-X", "utf8", "-c",
                    "from pathlib import Path; import sys, routedl_paths as p; "
                    "assert Path(p.get_data_dir()).resolve() == Path(sys.argv[1]).resolve(); "
                    "assert all(Path(entry).is_relative_to(p.get_base_dir()) for entry in sys.path)", expected],
                   env=env, cwd=app.parent, check=True, timeout=30)
    subprocess.run([py, "-B", "-X", "utf8", "-m", "pip", "--isolated", "check"], cwd=app.parent,
                   env=env, check=True, timeout=60)
    subprocess.run([py, "-B", "-X", "utf8", ROOT / "tools/smoke_media.py", app],
                   env=env, cwd=app.parent, check=True, timeout=360)
    if any(app.rglob("*.pyc")) or (app / "routedl.json").exists():
        raise ValueError("Application directory was modified by the test")


def compare_payloads(portable, installed, kind):
    """Compare the complete file sets, then every file including the launcher and native tools."""
    uninstallers = {"inno": {"unins000.exe", "unins000.dat"}, "nsis": {"Uninstall.exe"}}
    expected = {p.relative_to(portable).as_posix() for p in portable.rglob("*") if p.is_file()}
    expected.remove("portable.flag")
    actual = {p.relative_to(installed).as_posix() for p in installed.rglob("*") if p.is_file()}
    required = expected | {"installed.flag"} | uninstallers[kind]
    if actual != required:
        raise ValueError(f"Different file sets: missing {sorted(required - actual)}, extra {sorted(actual - required)}")
    for path in sorted(expected):
        with (portable / path).open("rb") as left, (installed / path).open("rb") as right:
            if hashlib.file_digest(left, "sha256").digest() != hashlib.file_digest(right, "sha256").digest():
                raise ValueError(f"Different content in ZIP and installer: {path}")


def check_installer(kind, compiler, work, env, portable):
    test = work / f"RouteDL-Setup-Test-{kind}.exe"
    target = work / f"Установленная версия {kind}"
    if kind == "inno":
        build = ["/Q", "/DTestInstall", "/F" + test.stem, "/O" + str(work), ROOT / "installer.iss"]
        flags = ["/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"]
        install = [test, *flags, "/NOICONS", "/CURRENTUSER", "/NOCLOSEAPPLICATIONS", "/DIR=" + str(target)]
        uninstall = [target / "unins000.exe", *flags]
    else:
        build = ["/V2", "/DTestInstall", "/DTestOutput=" + str(test), ROOT / "installer.nsi"]
        # NSIS consumes everything after /D= as the path. Do not quote the argument.
        install = f'"{test}" /S /D={target}'
        uninstall = [target / "Uninstall.exe", "/S"]
    subprocess.run([compiler.resolve(), *build], check=True, timeout=600, cwd=ROOT, env=env)
    subprocess.run(install, env=env, cwd=work, check=True, timeout=180)
    keep = target / "bin/user-file.txt"
    try:
        compare_payloads(portable, target, kind)
        keep.write_text("test", encoding="utf-8")
        check_app(target, True, env)
    finally:
        subprocess.run(uninstall, env=env, cwd=work, check=True, timeout=180)
        # Uninstallers can run from a temporary copy after the parent exits.
        until = time.monotonic() + 45
        while uninstall[0].exists() and time.monotonic() < until:
            time.sleep(0.1)
    if [p for p in target.rglob("*") if p.is_file()] != [keep] or keep.read_text(encoding="utf-8") != "test":
        raise RuntimeError("Unexpected files left after uninstall or test file was deleted")
    print(f"OK: {kind}, identical files, isolated install and uninstall, user files kept.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=ROOT / "release")
    parser.add_argument("--portable-only", action="store_true")
    parser.add_argument("--inno", type=Path)
    parser.add_argument("--nsis", type=Path)
    args = parser.parse_args()
    folder = args.directory.resolve()
    verify_hashes(folder, args.portable_only)
    with tempfile.TemporaryDirectory(prefix="routedl-check-") as directory:
        work = Path(directory)
        env = dict(os.environ, LOCALAPPDATA=str(work / "profile"), QT_QPA_PLATFORM="offscreen",
                   TEMP=str(work), TMP=str(work))
        for key in ("ROUTEDL_DATA_DIR", "ROUTEDL_DOWNLOADS", "ROUTEDL_QUEUE", "ROUTEDL_FORCE_OFFLINE"):
            env.pop(key, None)
        portable = unpack(folder / ZIP, work / "Проверка ZIP")
        check_app(portable, False, env)
        for kind, compiler in (("inno", args.inno), ("nsis", args.nsis)):
            if compiler is not None:
                check_installer(kind, compiler, work, env, portable)


if __name__ == "__main__":
    main()
