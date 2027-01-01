# RouteDL in PowerShell

[← Back to RouteDL](../README.en.md) · [Русский](cli.md) · [User guide](guide.en.md) · [Build from source](build.en.md)

Open PowerShell in the folder containing `RouteDL.exe`. Both builds include Python. Replace the example URLs with your own links.

```powershell
$py = '.\runtime\python\python.exe'
& $py -B -X utf8 routedl_cli.py --help
& $py -B -X utf8 routedl_cli.py --info 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --quality 720 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --audio best 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --audio mp3 --cover 'https://example.org/video.mp4'
& $py -B -X utf8 routedl_cli.py --route direct 'https://example.org/image.png'
```

The default video preference is 1080p. The CLI downloads one video unless you pass `--playlist`. If a link points to a playlist without specifying a video, it downloads the first item. Add `--playlist` for the whole list.

## Select gallery files

Request the gallery details with `--info` first. If file selection is available, copy the `sig` value from the **last** `[RouteDL-INFO]` line for the same URL. Substitute it for `SIG`:

```powershell
& $py -B -X utf8 routedl_cli.py --info 'https://example.org/gallery'
& $py -B -X utf8 routedl_cli.py --select '1-3,5' --expect-sig 'SIG' 'https://example.org/gallery'
```

File numbers start at one. If the gallery changes, check the list and your selection again. See [gallery integrity checks (Russian)](https://github.com/coven31/RouteDL/blob/main/design_gallery_integrity.md).

## Network and folders

- `--refresh` rechecks the route and gallery filename plan.
- `--no-nodes` disables [backup nodes](guide.en.md#network-and-privacy) in automatic mode, even if they are enabled in Settings.
- `ROUTEDL_DATA_DIR` sets a separate data directory. `ROUTEDL_DOWNLOADS` overrides the download folder.

## Report

```powershell
.\runtime\python\python.exe -B -X utf8 routedl_cli.py --report --redact
```

`--redact` hides domains and start times. Review the text before [submitting a report](https://github.com/coven31/RouteDL/issues/new?template=isp_report.md). Keep `report.jsonl`, settings, history and the queue private.
