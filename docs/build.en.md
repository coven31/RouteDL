# Run and build from source

[← Back to RouteDL](../README.en.md) · [Русский](build.md) · [User guide](guide.en.md) · [Command line](cli.en.md)

## Run

[Download the `main` source archive](https://github.com/coven31/RouteDL/archive/refs/heads/main.zip) and extract it. On Windows x64, run `install.bat` in the project folder, then open `RouteDL.exe`. The script needs internet access to install dependencies locally and creates shortcuts.

To set up without shortcuts, open PowerShell in the project folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_env.ps1 -NoShortcuts
```

## Tests

```powershell
$py = '.\runtime\python\python.exe'
& $py -B -X utf8 -m unittest discover -s tests -q
& $py -B -X utf8 tools\smoke_media.py
```

The second command tests downloads through both the GUI and the CLI against a local HTTP server.

## Build for Windows x64

A full build requires an internet connection and [Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_release.ps1
.\runtime\python\python.exe -B -X utf8 tools\verify_release.py
```

For a standalone ZIP, run `build_portable.bat` and add `--portable-only` to the verification command. Output goes to `release\`. The build verifies SHA-256 hashes for archives and packages in [requirements-windows.lock](../requirements-windows.lock), prepares a clean Python 3.14 runtime and tests downloads. Existing Python 3.12 development environments are also supported.

To test installation and removal, pass `--inno "path\to\ISCC.exe"` or `--nsis "path\to\makensis.exe"` to `tools\verify_release.py`. It builds a test installer from `build\app` with shortcuts and Windows registration disabled, compares installed files against the ZIP and checks that unrelated files survive removal.

[GitHub Actions](https://github.com/coven31/RouteDL/actions/workflows/windows.yml?query=branch%3Amain) runs tests on Python 3.12 and 3.14. Successful builds on `main`, tags and manual runs keep the portable ZIP and its checksum as a workflow artifact for seven days.
