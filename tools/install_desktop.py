"""Copy the built exe to the user's Desktop with proper Unicode names."""
from __future__ import annotations

import ctypes
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from asmr_hub.config import VERSION  # noqa: E402

SRC = ROOT / "dist" / "MianJi-ASMR.exe"
NAMES = ["眠集ASMR浏览器.exe", f"眠集ASMR浏览器-v{VERSION}.exe"]

buffer = ctypes.create_unicode_buffer(260)
# CSIDL_DESKTOPDIRECTORY = 0x0010
if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buffer) == 0:
    desktop = Path(buffer.value)
else:
    desktop = Path.home() / "Desktop"

for name in NAMES:
    target = desktop / name
    try:
        shutil.copy2(SRC, target)
        print(f"copied -> {target}")
    except PermissionError:
        print(f"locked, skipped -> {target}")
