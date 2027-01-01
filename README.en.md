# <img src="routedl.png" width="32" height="32" alt=""> RouteDL

[Русский](README.md) · **English** · [Windows releases](https://github.com/coven31/RouteDL/releases) · [Report an issue](https://github.com/coven31/RouteDL/issues)

Download videos, audio and image galleries from a link. Choose a video resolution or pick individual photos and add them to the queue. RouteDL automatically selects a network route and shows it in the window.

> **The updated interface and taskbar icon** are available on `main`. [Run from source](#build-from-source) · [Windows builds on GitHub Actions](https://github.com/coven31/RouteDL/actions/workflows/windows.yml?query=branch%3Amain). The [v1.0 release](https://github.com/coven31/RouteDL/releases/tag/v1.0) still uses the previous interface.

![RouteDL showing video quality options and the download queue in dark mode](docs/queue-en.png)

## Install

**Windows 10 (1809 or later) or 11, x64.** Both builds include Python, Qt, [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://codeberg.org/mikf/gallery-dl), FFmpeg and the network tools.

Choose one file from [Releases](https://github.com/coven31/RouteDL/releases):

| File | How to run it | Data directory |
|---|---|---|
| [RouteDL-Setup.exe](https://github.com/coven31/RouteDL/releases/latest/download/RouteDL-Setup.exe) | Follow the wizard and open RouteDL from Start. | `%LOCALAPPDATA%\RouteDL\` |
| [RouteDL-Portable.zip](https://github.com/coven31/RouteDL/releases/latest/download/RouteDL-Portable.zip) | Extract the **entire** archive to a writable folder and run `RouteDL.exe`. | Next to `RouteDL.exe` |

The builds are unsigned. Before running the installer, use `Get-FileHash .\RouteDL-Setup.exe -Algorithm SHA256` in PowerShell and compare the result with the SHA-256 digest in the release's **Assets** section. For the ZIP, substitute its filename. If the hashes differ, do not run the file.

**To get the version shown in the screenshots**, sign in to GitHub, open a [successful Windows run for `main`](https://github.com/coven31/RouteDL/actions/workflows/windows.yml?query=branch%3Amain+is%3Asuccess) and download `RouteDL-Windows-x64` under **Artifacts**. It contains `RouteDL-Portable.zip` and its `.sha256` file. If the old Python icon remains on your taskbar, unpin it and pin `RouteDL.exe` from the new folder.

## First download

1. Drop a link into the window or press **Ctrl+V**. RouteDL requests details from the site. If the button says **Check link**, click it and wait for the results.
2. Choose a video resolution, an audio format or the images you want. Downloading an entire playlist requires a separate checkbox.
3. Check the folder below the link and press **Download**. Jobs run one at a time. **Pause** lets the current download finish. **Cancel** stops it and keeps the remaining jobs in the queue.

Closing the window saves unfinished jobs. On the next launch, click **Resume the restored queue**. Right-click a job to reorder it, retry it or copy its link.

![Selecting individual images in the light theme](docs/gallery-en.png)

- **Galleries.** Click or press `Space` to toggle a file, `Ctrl+A` to select all and `Ctrl+I` to invert the selection. RouteDL checks for changes to the list. Galleries with more than 1,000 items or an ambiguous file list can only be downloaded in full.
- **Audio.** Choose **Original format** to keep the available audio stream without re-encoding where possible. MP3 and M4A support embedded cover art when the source provides it. Converting lossy audio to FLAC or WAV cannot recover lost detail.
- **Shortcuts.** `Ctrl+L` selects the link, `Ctrl+H` opens history and `Ctrl+,` opens settings. Use the header to change the language and theme. [Start screen in light mode](docs/light-en.png) · [Dark mode](docs/home-ru.png).

## Network and privacy

In automatic mode RouteDL tries a direct connection first. On network errors it can try [ByeDPI](https://github.com/hufrea/byedpi) on `127.0.0.1`. This local proxy only affects RouteDL and keeps your public IP address. RouteDL remembers a working alternative per site and tries direct access again after three hours. Results vary by site and ISP.

**Backup nodes are off by default.** Enabling them in Diagnostics or with `--nodes` lets RouteDL use third-party public servers via Xray. Operators can see the destination and, for plain HTTP, the content. Use these nodes only for public material. RouteDL does not support account sign-in or importing browser cookies.

- Downloads go to `downloads\` under the data directory, in `video`, `audio` and `gallery` subfolders. Change the folder in the app. Relative paths in `routedl.json` are resolved against the data directory.
- Clipboard monitoring is off by default. Settings lets you insert copied links automatically, with or without contacting the site.
- The queue and history contain **full URLs**. You can disable history in Settings. **History → Clear history** keeps downloaded files and queued jobs. The separate route log `report.jsonl` includes domains and timestamps.
- Thumbnails are optional. They are cached under `cache\thumbs\`. Temporary files and gallery naming plans may remain in `%TEMP%\routedl_*`. Share a clean portable ZIP to keep your data private.

## Command line

Open PowerShell in the folder containing `RouteDL.exe`. Replace the example URLs with your own links.

```powershell
$py = '.\runtime\python\python.exe'
& $py -B -X utf8 routedl_cli.py --help
& $py -B -X utf8 routedl_cli.py --info 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --quality 720 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --audio best 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --audio mp3 --cover 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --route direct 'https://example.org/image.png'
```

The CLI downloads one video by default. If a link points to a playlist without specifying a video, it downloads the first item. Add `--playlist` for the whole list.

For galleries that support file selection, use `--select 1-3,5 --expect-sig SIG` and replace `SIG` with the `sig` value from the **last** `[RouteDL-INFO]` line for the same URL. See [gallery integrity checks (Russian)](https://github.com/coven31/RouteDL/blob/main/design_gallery_integrity.md).

Use `--refresh` to recheck the route and gallery filename plan. In automatic mode `--no-nodes` disables backup nodes even if enabled in the settings. Set `ROUTEDL_DATA_DIR` to use a separate profile or `ROUTEDL_DOWNLOADS` to override the download folder.

## Troubleshooting

Open **Diagnostics**. **Versions** lists the installed engines. **Update engines** downloads recent versions of yt-dlp, gallery-dl and their dependencies from PyPI, checks both commands and activates the update in your data directory. The bundled versions remain available. **Network test** contacts several well-known sites without downloading media.

To [report a problem](https://github.com/coven31/RouteDL/issues/new?template=isp_report.md), press **Report** or run `& $py -B -X utf8 routedl_cli.py --report --redact`. This hides domains and start times. Review the text before posting. Keep your settings, full logs, history and queue private.

## Build from source

[Download the `main` source archive](https://github.com/coven31/RouteDL/archive/refs/heads/main.zip) and extract it. On Windows, run `install.bat` in the project folder, then open `RouteDL.exe`. The script needs internet access to install dependencies locally and creates shortcuts.

To set up without shortcuts, run tests and build a release, open PowerShell in the project folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_env.ps1 -NoShortcuts
$py = '.\runtime\python\python.exe'
& $py -B -X utf8 -m unittest discover -s tests -q
& $py -B -X utf8 tools\smoke_media.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_release.ps1
& $py -B -X utf8 tools\verify_release.py
```

A full build requires an internet connection and [Inno Setup 6](https://jrsoftware.org/isinfo.php). For a standalone ZIP, use `build_portable.bat` and `tools\verify_release.py --portable-only`. Output goes to `release\`. The build verifies SHA-256 hashes for archives and packages in `requirements-windows.lock`, prepares a clean Python 3.14 runtime and tests downloads against a local HTTP server. Existing Python 3.12 development environments are also supported.

To test installation and removal, pass `--inno "path\to\ISCC.exe"` or `--nsis "path\to\makensis.exe"` to `tools\verify_release.py`. It builds a test installer from `build\app` with shortcuts and Windows registration disabled, compares installed files against the ZIP and checks that unrelated files survive removal.

GitHub Actions runs tests on Python 3.12 and 3.14. Successful builds on `main`, tags and manual runs keep the portable ZIP and its checksum as a workflow artifact for seven days.

## Licence

[GPL-3.0](LICENSE) · [Third-party components and licences](THIRD_PARTY.md). Only download material you have the right to save. Follow each site's terms and local laws, including restrictions on network tools.
