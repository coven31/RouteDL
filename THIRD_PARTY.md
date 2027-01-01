# Third-party components

RouteDL is distributed under [GPL-3.0](LICENSE). The following projects retain
their own copyrights and licences. The Windows builds include unmodified
executables from the linked releases, the Python runtime and selected Qt
libraries. `tools/windows.ps1`, `setup_env.ps1` and `requirements-windows.lock`
in the [source tree](https://github.com/coven31/RouteDL) identify the exact
archives and hashes. The optional engine updater can install newer versions.

| Component | Source and licence |
|---|---|
| CPython 3.14.11 | [Python Software Foundation](https://www.python.org/downloads/release/python-31411/), see `runtime/python/LICENSE.txt` |
| Qt, PySide6 Essentials and shiboken6 6.12.0 | [Qt sources](https://download.qt.io/official_releases/qt/6.12/6.12.0/), [Qt for Python](https://download.qt.io/official_releases/QtForPython/pyside6/). Separate, dynamically loaded libraries, used under GPL-3.0. |
| yt-dlp | [Source](https://github.com/yt-dlp/yt-dlp), Unlicense; [yt-dlp-ejs](https://github.com/yt-dlp/ejs), Unlicense, MIT and ISC |
| gallery-dl | [Source](https://codeberg.org/mikf/gallery-dl), GPL-2.0-only. RouteDL uses URL matching from the Python package and runs downloads in a separate process. |
| FFmpeg and ffprobe 9.0.2 | [Gyan Essentials build](https://www.gyan.dev/ffmpeg/builds/), [FFmpeg source](https://ffmpeg.org/releases/), GPL-3.0 build. Run `bin\ffmpeg.exe -buildconf` for its configuration. |
| Xray-core 26.10.21 and Wintun | [Xray-core](https://github.com/XTLS/Xray-core/tree/v26.10.21), MPL-2.0; see `bin/LICENSE` and `bin/LICENSE-Wintun`. |
| ByeDPI 0.17.3 | [Source](https://github.com/hufrea/byedpi/tree/v0.17.3), MIT, notice below |
| Deno 2.9.8 | [Source](https://github.com/denoland/deno/tree/v2.9.8), MIT, notice below |

Python package metadata and accompanying licence files (including pip and its
vendored dependencies) are in `runtime/python/Lib/site-packages/*.dist-info/`.
The [Windows lock file](requirements-windows.lock) lists their versions.
If you distribute binary builds, provide the corresponding sources and build
instructions for the exact versions you distribute as required by their licences.

## ByeDPI and Deno — MIT License

ByeDPI: Copyright (c) 2024 hufrea

Deno: Copyright 2018-2026 the Deno authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
