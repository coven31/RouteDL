"""Настройки RouteDL: чтение/запись routedl.json и determination папки загрузок.
5: вынесено из routedl_gui.py для уменьшения монолита."""
import os

from routedl_storage import load_json, save_json_atomic

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, "routedl.json")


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
    return os.path.join(BASE, "downloads")
