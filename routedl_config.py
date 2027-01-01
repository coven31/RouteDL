"""Одни правила чтения настроек и выбора каталога для GUI и CLI."""
import math
import os

from routedl_storage import load_json, update_json
from routedl_paths import data_path

CFG_PATH = data_path("routedl.json")


def number(value, default, low, high):
    if isinstance(value, bool):
        return default
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return n if math.isfinite(n) and low <= n <= high else default


def load_cfg():
    cfg = load_json(CFG_PATH, {})
    for key in ("downloads", "audio_fmt", "clipboard", "theme", "lang", "tile_size", "salt"):
        value = cfg.get(key)
        if not isinstance(value, str) or "\0" in value or not value.strip():
            cfg.pop(key, None)
    if cfg.get("nodes") is not True:
        cfg.pop("nodes", None)
    if cfg.get("clipboard") not in ("off", "full", "insert"):
        cfg.pop("clipboard", None)
    if cfg.get("lang") not in ("ru", "en"):
        cfg.pop("lang", None)
    for key in ("history", "thumbs"):
        if type(cfg.get(key)) is not bool:
            cfg.pop(key, None)
    urls = cfg.get("list_urls")
    if not isinstance(urls, list) or not all(isinstance(url, str) for url in urls):
        cfg.pop("list_urls", None)
    return cfg


def save_cfg(**kv):
    return update_json(CFG_PATH, kv)


def downloads_dir(cfg=None):
    if cfg is None:
        cfg = load_cfg()
    folder = os.environ.get("ROUTEDL_DOWNLOADS") or cfg.get("downloads") or "downloads"
    return os.path.normpath(data_path(os.path.expanduser(folder)))
