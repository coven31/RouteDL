# RouteDL for Windows

[← Back to RouteDL](../README.en.md) · [Русский](guide.md) · [Command line](cli.en.md) · [Build from source](build.en.md)

## Install and update

Use **Windows 10 version 1809 or later, or Windows 11, x64**. Both builds include Python, Qt, [yt-dlp](https://github.com/yt-dlp/yt-dlp), [gallery-dl](https://codeberg.org/mikf/gallery-dl), FFmpeg and the network tools.

| File from the [latest release](https://github.com/coven31/RouteDL/releases/latest) | How to run it | Data directory |
|---|---|---|
| [RouteDL-Setup.exe](https://github.com/coven31/RouteDL/releases/latest/download/RouteDL-Setup.exe) | Follow the wizard and open RouteDL from Start. | `%LOCALAPPDATA%\RouteDL\` |
| [RouteDL-Portable.zip](https://github.com/coven31/RouteDL/releases/latest/download/RouteDL-Portable.zip) | Extract the **entire** archive to a writable folder and run `RouteDL.exe`. | Next to `RouteDL.exe` |

To update, close RouteDL and run the new installer over your previous installation. For portable builds, back up your data directory first and extract the archive to a separate folder. If the Python icon remains on your taskbar, unpin the old shortcut and pin the new `RouteDL.exe`.

## SmartScreen

The builds are unsigned. On first launch, Microsoft Defender SmartScreen may display “Windows protected your PC”.

1. Make sure the file came from [coven31/RouteDL releases](https://github.com/coven31/RouteDL/releases). Open PowerShell in the folder containing the download. For the portable build, substitute `RouteDL-Portable.zip` and check the archive before extracting it.

   ```powershell
   Get-FileHash .\RouteDL-Setup.exe -Algorithm SHA256
   ```

2. Compare the result with the SHA-256 digest for that file in **Assets** or `SHA256SUMS.txt` in the same release. If the hashes differ or your antivirus detects a threat, **do not run the file**.
3. If you trust the source and the warning is only about an unrecognised app, select **More info**, check the filename and choose **Run anyway**. Leave Windows protection enabled.

![The two SmartScreen steps: More info and Run anyway](smartscreen-en.png)

*Example dialog: [Christoph Reiter, MSYS2](https://github.com/msys2/msys2.github.io/blob/89f071fac6ec5318b77c844b8733e21a40eb0c0f/web/docs/installer_smartscreen.png). The screenshot with updated step markers is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).*

## First download

1. Drop a link into the window or press `Ctrl+V`. RouteDL requests details from the site. If you see **Check link**, click it.
2. Choose a video resolution, an audio format or the images you want. To download an entire playlist, tick the separate checkbox.
3. Check the folder below the link and press **Download**. When the status changes to **Done**, click **Open folder**.

Jobs run one at a time. **Pause** lets the current download finish. **Cancel** stops it and keeps the remaining jobs in the queue. Right-click a job to reorder it, retry it or copy its link.

Closing the window saves unfinished jobs. On the next launch, click **Resume the restored queue**.

## Galleries and audio

- **Galleries.** Click or press `Space` to toggle a file, `Ctrl+A` to select all and `Ctrl+I` to invert the selection. If the list changes, select your files again. Galleries with more than 1,000 items or an ambiguous file list can only be downloaded in full.
- **Audio.** Choose **Original format** to keep the available audio stream without re-encoding where possible. MP3 and M4A support embedded cover art when the source provides it. Converting lossy audio to FLAC or WAV cannot recover lost detail.
- **Controls.** `Ctrl+L` selects the link, `Ctrl+H` opens history and `Ctrl+,` opens settings. Use the buttons at the top right to change the language and theme.

## Network and privacy

In automatic mode RouteDL tries a direct connection first. On network errors it can try [ByeDPI](https://github.com/hufrea/byedpi) on `127.0.0.1`. This local proxy only affects RouteDL and keeps your public IP address. RouteDL remembers a working route per site and tries direct access again after three hours. Click the indicator at the top of the window to see how RouteDL connected.

Results vary by site and ISP. Local routing cannot lift country or IP restrictions. RouteDL does not support account sign-in or importing browser cookies.

**Backup nodes are off by default.** Enabling them in Diagnostics or with `--nodes` lets RouteDL use third-party public servers via Xray. Operators can see the destination and, for plain HTTP, the content. Use these nodes only for public material.

- Downloads go to `downloads\` under the data directory, in `video`, `audio` and `gallery` subfolders. Change the folder in the app. Relative paths in `routedl.json` are resolved against the data directory.
- Clipboard monitoring is off by default. Settings lets you insert copied links automatically, with or without contacting the site.
- The queue and history contain **full URLs**. You can disable history in Settings. **History → Clear history** keeps downloaded files and queued jobs. The separate route log `report.jsonl` includes domains and timestamps.
- Thumbnails are optional. They are cached under `cache\thumbs\`. Temporary files and gallery naming plans may remain in `%TEMP%\routedl_*`. Share a clean portable ZIP to keep your data private.

## Troubleshooting

Open **Diagnostics**. **Versions** lists the installed engines. **Network test** contacts several well-known sites without downloading media. If a site has changed, try **Update engines**. RouteDL downloads recent versions of yt-dlp, gallery-dl and their dependencies from PyPI, checks both commands and activates the update in your data directory. The bundled versions remain available.

To [report a problem](https://github.com/coven31/RouteDL/issues/new?template=isp_report.md), click **Report** or [generate a report on the command line](cli.en.md#report). This hides domains and start times. Review the text before posting. Keep your settings, full logs, history and queue private.
