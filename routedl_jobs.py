"""Контракт очереди RouteDL. Данные на диске не определяют запуск интерпретатора."""
from routedl_gurl import display_url, valid_url
from routedl_sel import expand_select, valid_select
from routedl_sig import valid_sig

AUDIO_FORMATS = ("best", "mp3", "flac", "wav", "m4a", "opus", "vorbis", "aac")
QUALITIES = ("best", "2160", "1440", "1080", "720", "480", "360", "240")
PENDING = ("wait", "run", "restored")
FINISHED = ("ok", "fail", "cancel")
MEDIA = ("video", "audio", "gallery")
_FIELDS = ("url", "args", "title", "sub", "gallery", "total")
_FLAGS = ("--cover", "--playlist", "--nodes", "--no-nodes")
_OPTIONS = {"--quality": QUALITIES.__contains__, "--audio": AUDIO_FORMATS.__contains__,
            "--tool": ("yt", "gallery").__contains__,
            "--select": valid_select, "--expect-sig": valid_sig}


def queue_items(jobs):
    """Сохраняем совместимость с очередями 1.0, исключаем состояние текущего процесса."""
    return [{key: job[key] for key in _FIELDS} for job in jobs if job["state"] in PENDING]


def _options(args):
    it = iter(args)
    options = {}
    for key in it:
        if key in options:
            return None
        if key in _FLAGS:
            options[key] = True
        elif key in _OPTIONS:
            value = next(it, None)
            if not value or not _OPTIONS[key](value):
                return None
            options[key] = value
        else:
            return None
    if ("--nodes" in options and "--no-nodes" in options
            or "--audio" in options and "--quality" in options
            or "--cover" in options and options.get("--audio") not in ("mp3", "m4a")
            or ("--select" in options) != ("--expect-sig" in options)):
        return None
    return options


def restore_job(record, cli):
    """Разрешаем только известные параметры загрузки, путь к CLI всегда берём из приложения."""
    if not isinstance(record, dict):
        return None
    url, args = record.get("url"), record.get("args")
    if (not valid_url(url) or not isinstance(args, list) or not 3 <= len(args) <= 16
            or not all(isinstance(s, str) for s in args) or args[0] != "-u" or args[2] != url):
        return None
    opts = _options(args[3:])
    if opts is None:
        return None
    gallery = record.get("gallery") is True or "--select" in opts
    if "--tool" in opts and (opts["--tool"] == "gallery") != gallery:
        return None
    if gallery and any(k in opts for k in ("--audio", "--quality", "--playlist")):
        return None
    sub = "gallery" if gallery else "audio" if "--audio" in opts else "video"
    total = record.get("total", 0)
    if type(total) is not int or not 0 <= total < 2 ** 31:
        return None
    if "--select" in opts:
        total = len(expand_select(opts["--select"]))
    title = record.get("title")
    if not isinstance(title, str) or not title or title == url:
        title = display_url(url)
    return {"url": url, "args": ["-u", cli, url, *args[3:]], "title": title, "sub": sub,
            "gallery": gallery, "total": total if gallery else 0, "state": "restored"}


def valid_history(record):
    return (valid_url(record.get("url")) and record.get("sub", "video") in MEDIA
            and record.get("state") in FINISHED
            and all(isinstance(record.get(k, ""), str) for k in ("time", "title")))
