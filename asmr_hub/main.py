"""Desktop entry point: local server + native WebView2 window."""
from __future__ import annotations

import ctypes
import logging
import os
import shutil
import sqlite3
import sys
import threading
import time
import webbrowser

from . import config
from .db import (
    connect,
    get_meta,
    init_db,
    rebuild_fts,
    remove_asmronline_duplicates,
)
from .server import SYNC, create_server

_MUTEX = None


def setup_logging() -> None:
    handlers: list[logging.Handler] = [
        logging.FileHandler(config.log_path(), encoding="utf-8")
    ]
    if not config.is_frozen():
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def _read_meta(path, key: str) -> str | None:
    try:
        conn = sqlite3.connect(str(path), timeout=10)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return row[0] if row else None
        finally:
            conn.close()
    except Exception:
        return None


def merge_seed(conn, seed) -> None:
    """Bring an older local database up to the bundled dataset in place."""
    conn.execute("ATTACH DATABASE ? AS seeddb", (str(seed),))
    try:
        for table in ("items", "item_categories", "item_platforms", "item_traits"):
            conn.execute(
                f"INSERT OR REPLACE INTO main.{table} SELECT * FROM seeddb.{table}"
            )
        conn.execute("INSERT OR REPLACE INTO meta SELECT * FROM seeddb.meta")
        conn.commit()
    finally:
        conn.execute("DETACH DATABASE seeddb")
    rebuild_fts(conn)


def ensure_database() -> None:
    target = config.db_path()
    seed = config.seed_path()
    if not target.exists() and seed.exists():
        logging.info("copying seed database %s -> %s", seed, target)
        shutil.copy2(seed, target)

    conn = connect(target)
    try:
        init_db(conn)
        if seed.exists() and seed.resolve() != target.resolve():
            seed_version = _read_meta(seed, "dataset_version") or config.DATASET_VERSION
            local_version = get_meta(conn, "dataset_version")
            if seed_version != local_version:
                logging.info(
                    "upgrading local dataset %s -> %s", local_version, seed_version
                )
                for attempt in range(3):
                    try:
                        merge_seed(conn, seed)
                        break
                    except Exception:
                        logging.exception(
                            "dataset upgrade attempt %d failed", attempt + 1
                        )
                        time.sleep(1.0)
        remove_asmronline_duplicates(conn)
        # Keep search correct even if items were imported outside the crawler.
        rebuild_fts(conn)
    finally:
        conn.close()


def icon_path():
    path = config.resource_dir() / "assets" / "icon.ico"
    return path if path.exists() else None


def open_in_browser(url: str, server) -> None:
    webbrowser.open(url, new=2, autoraise=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()


def find_app_window():
    """Find the real top-level app window (FindWindow can return a helper)."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []
    own_pid = os.getpid()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        if process_id.value != own_pid:
            return True
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, title, 256)
        if title.value != config.APP_TITLE:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if rect.right - rect.left >= 400 and rect.bottom - rect.top >= 300:
            found.append(hwnd)
        return True

    user32.EnumWindows(callback_type(callback), 0)
    if not found:
        return None

    def area(hwnd):
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return (rect.right - rect.left) * (rect.bottom - rect.top)

    return max(found, key=area)


def find_window_by_title():
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, title, 256)
        if title.value != config.APP_TITLE:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if rect.right - rect.left >= 400 and rect.bottom - rect.top >= 300:
            found.append(hwnd)
        return True

    user32.EnumWindows(callback_type(callback), 0)
    if not found:
        return None

    def area(hwnd):
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return (rect.right - rect.left) * (rect.bottom - rect.top)

    return max(found, key=area)


def acquire_single_instance() -> bool:
    """Return False when another instance already owns the app window."""
    global _MUTEX
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    _MUTEX = kernel32.CreateMutexW(
        None, False, f"Local\\AsmrHub-{config.VERSION}-7d3f1a2c"
    )
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        user32 = ctypes.windll.user32
        hwnd = find_window_by_title()
        if hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
        return False
    return True


def watch_window_state(window, url: str) -> None:
    """Reload WebView2 after a minimize/restore cycle.

    WebView2 can leave a black surface when its host window is restored from
    the minimized state.  A cheap reload gives it a fresh compositor surface.
    """
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    was_minimized = False
    while True:
        time.sleep(1.0)
        hwnd = find_app_window()
        if not hwnd:
            return
        minimized = bool(user32.IsIconic(hwnd))
        if was_minimized and not minimized:
            try:
                window.load_url(url)
            except Exception:
                logging.debug("reload after restore failed", exc_info=True)
        was_minimized = minimized


def main() -> int:
    setup_logging()
    if not acquire_single_instance():
        return 0
    ensure_database()

    server, port = create_server()
    url = f"http://127.0.0.1:{port}/"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logging.info("serving on %s", url)

    # Every launch: quietly check all sites once.  crawl_all(full=False)
    # first does a cheap "anything new?" probe per site and only crawls
    # the sites that actually have new items.
    try:
        if SYNC.start():
            logging.info("startup site check started")
    except Exception:
        logging.exception("startup site check could not start")

    try:
        import webview

        window = webview.create_window(
            config.APP_TITLE,
            url=url,
            width=1460,
            height=940,
            min_size=(1000, 660),
            background_color="#09080f",
            text_select=True,
            focus=True,
            hidden=False,
        )

        def _show_window() -> None:
            # PyInstaller's windowed launcher can start the native window
            # minimized; bring it back explicitly so WebView2 paints.
            try:
                time.sleep(0.8)
                window.show()
                window.restore()
                if sys.platform == "win32":
                    user32 = ctypes.windll.user32
                    hwnd = None
                    for _ in range(15):
                        hwnd = find_app_window()
                        if hwnd:
                            break
                        time.sleep(0.2)
                    if hwnd:
                        was_iconic = bool(user32.IsIconic(hwnd))
                        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                        user32.SetForegroundWindow(hwnd)
                        if was_iconic:
                            window.load_url(url)
                window.on_top = True
                window.on_top = False
            except Exception:
                logging.exception("could not show window")

        threading.Thread(
            target=watch_window_state, args=(window, url), daemon=True
        ).start()
        webview.start(
            _show_window,
            icon=str(icon_path()) if icon_path() else None,
            private_mode=False,
            storage_path=str(config.data_dir() / f"webview-{config.VERSION}"),
        )
    except Exception:
        logging.exception("WebView failed; falling back to the default browser")
        open_in_browser(url, server)
    finally:
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
