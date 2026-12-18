"""Runtime paths and site definitions for the ASMR hub app."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "AsmrHub"
APP_TITLE = "眠集 · ASMR 聚合浏览器"
VERSION = "1.4.0"
DATASET_VERSION = "2026-12-18-61539"

SITES = {
    "asmrdq": {
        "name": "ASMR大全",
        "short": "大全",
        "home": "https://asmrdq.com/",
        "color": "#ff9ecb",
        "domains": ("asmrdq.com",),
    },
    "asmr1": {
        "name": "ASMR第一站",
        "short": "第一站",
        "home": "https://asmr1.com/",
        "color": "#8fd6ff",
        "domains": ("asmr1.com",),
    },
    "asmrla": {
        "name": "助眠啦",
        "short": "助眠啦",
        "home": "https://asmrla.com/",
        "color": "#ffd28a",
        "domains": ("asmrla.com",),
    },
    "miasmr": {
        "name": "番茄助眠",
        "short": "番茄",
        "home": "https://miasmr.com/zh",
        "color": "#ff9a76",
        "domains": ("miasmr.com", "qqasmr.com"),
    },
    "asmrzm2": {
        "name": "中文ASMR",
        "short": "中文ASMR",
        "home": "https://www.asmrzm2.com/yzrl/zwasmr/",
        "color": "#9ef0c0",
        "domains": ("asmrzm2.com",),
    },
    "bilibili": {
        "name": "哔哩哔哩",
        "short": "B站",
        "home": "https://search.bilibili.com/all?keyword=ASMR",
        "color": "#00a1d6",
        "domains": ("bilibili.com", "b23.tv", "hdslb.com", "biliimg.com"),
    },
    "youtube": {
        "name": "YouTube",
        "short": "YouTube",
        "home": "https://www.youtube.com/results?search_query=ASMR",
        "color": "#ff4d4f",
        "domains": ("youtube.com", "youtu.be", "ytimg.com", "ggpht.com", "googleusercontent.com"),
    },
    "sleepisland": {
        "name": "Sleep Island",
        "short": "Sleep Island",
        "home": "https://www.sleepisland.org/en/podcasts/show-8882a38b0328",
        "color": "#7c5cff",
        "domains": ("sleepisland.org", "megaphone.fm", "mzstatic.com"),
    },
    "asmronline": {
        "name": "ASMR Online",
        "short": "ASMR Online",
        "home": "https://asmronline.net/",
        "color": "#f6a623",
        "domains": ("asmronline.net", "youtube.com", "youtu.be", "ytimg.com"),
    },
    "asmr521": {
        "name": "音声圈",
        "short": "音声圈",
        "home": "https://www.asmr521.com/",
        "color": "#ff7f9e",
        "domains": ("asmr521.com",),
    },
    "ufov8": {
        "name": "ASMR吧",
        "short": "ASMR吧",
        "home": "https://www.ufov8.com/",
        "color": "#64d2a4",
        "domains": ("ufov8.com",),
    },
    "asmrsp": {
        "name": "ASMR第一",
        "short": "ASMR第一",
        "home": "https://www.asmrsp.com/",
        "color": "#ffb454",
        "domains": ("asmrdy.com", "asmrsp.com", "zklhy.com"),
    },
    "asmrone": {
        "name": "ASMR.one",
        "short": "ASMR.one",
        "home": "https://asmr.one/",
        "color": "#7b6cff",
        "domains": ("asmr.one",),
    },
    "niconico": {
        "name": "Niconico",
        "short": "Nico",
        "home": "https://www.nicovideo.jp/search/ASMR",
        "color": "#f08a5d",
        "domains": ("nicovideo.jp", "nimg.jp"),
    },
    "applepodcast": {
        "name": "Apple 播客",
        "short": "播客",
        "home": "https://podcasts.apple.com/",
        "color": "#b36bff",
        "domains": ("apple.com", "mzstatic.com"),
    },
}


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    if is_frozen():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / APP_NAME
    else:
        path = Path(__file__).resolve().parent.parent / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    if not is_frozen():
        local = data_dir() / "asmr.db"
        seed = seed_path()
        if not local.exists() and seed.exists():
            return seed
    return data_dir() / "asmr.db"


def seed_path() -> Path:
    bundled = resource_dir() / "seed.db"
    if bundled.exists():
        return bundled
    return data_dir() / "seed.db"


def web_dir() -> Path:
    return resource_dir() / "web"


def log_path() -> Path:
    return data_dir() / "asmr.log"
