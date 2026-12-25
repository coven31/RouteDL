"""Настройки RouteDL: чтение/запись routedl.json и determination папки загрузок.
5: вынесено из routedl_gui.py для уменьшения монолита.
11: данные хранятся в data dir (портативный или %LOCALAPPDATA%)."""
import os

from routedl_storage import load_json, save_json_atomic
from routedl_paths import get_data_dir, ensure_data_dir

BASE = os.path.dirname(os.path.abspath(__file__))
ensure_data_dir()
CFG_PATH = os.path.join(get_data_dir(), "routedl.json")


def load_cfg():
    return load_json(CFG_PATH, {})


def save_cfg(**kv):
    d = load_cfg()
    d.update(kv)
    save_json_atomic(CFG_PATH, d)


def downloads_dir():
    cfg = load_cfg()
    if cfg.get("downloads"):
        return cfg["downloads"]
    env = os.environ.get("ROUTEDL_DOWNLOADS")
    if env:
        return env
    # 11: по умолчанию downloads в data dir (портативный или %LOCALAPPDATA%)
    return os.path.join(get_data_dir(), "downloads")
