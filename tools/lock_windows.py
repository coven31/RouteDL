"""Refresh the Windows lock from the wheels selected by pip for supported Python versions.

Run on Windows x64. No wheel code is executed; versions and digests come from pip's JSON report.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
VERSIONS = ("3.12", "3.14")
HEADER = """# Windows x64, CPython 3.12 and 3.14, wheels only. Includes transitive dependencies.
# Refresh with tools/lock_windows.py and review the diff before changing the release.
"""


def main():
    if sys.platform != "win32":
        raise SystemExit("Run this script on Windows x64.")
    pins = {}
    with tempfile.TemporaryDirectory() as work:
        report = Path(work) / "report.json"
        for version in VERSIONS:
            subprocess.run([sys.executable, "-m", "pip", "--isolated", "install", "--dry-run", "--ignore-installed",
                            "--only-binary=:all:", "--implementation", "cp", "--python-version", version,
                            "--platform", "win_amd64", "--report", report, "-r", ROOT / "requirements.txt"],
                           check=True)
            for entry in json.loads(report.read_text(encoding="utf-8"))["install"]:
                metadata = entry["metadata"]
                name = re.sub("[-_.]+", "-", metadata["name"]).lower()
                extras = sorted(entry.get("requested_extras", []))
                key = name + (f"[{','.join(extras)}]" if extras else "") + "==" + metadata["version"]
                if key not in pins:
                    pins[key] = set()
                pins[key].add(entry["download_info"]["archive_info"]["hashes"]["sha256"])
    lines = []
    for package, hashes in sorted(pins.items()):
        lines.append(" \\\n    ".join([package, *("--hash=sha256:" + h for h in sorted(hashes))]))
    (ROOT / "requirements-windows.lock").write_text(HEADER + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
