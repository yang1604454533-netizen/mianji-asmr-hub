"""Local HTTP server for the ASMR hub UI and JSON API."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import mimetypes
import os
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import requests

from . import config
from .db import (
    connect,
    count_items,
    get_item,
    get_meta,
    query_items,
    random_item,
    toggle_favorite,
    utc_now,
)

log = logging.getLogger("asmr.server")

MAX_BODY = 64 * 1024
IMAGE_CACHE_LIMIT = 360 * 1024 * 1024
IMAGE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
}


class SyncManager:
    """One background incremental sync at a time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.running = False
        self.started_at: str | None = None
        self.finished_at: str | None = None
        self.error: str | None = None
        self.message = ""

    def start(self) -> bool:
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.error = None
            self.message = "正在检测各站点是否有更新…"
            self.started_at = utc_now()
            self.finished_at = None
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            return True

    def _run(self) -> None:
        from .crawl import crawl_all

        started = time.time()
        try:
            crawl_all(config.db_path(), full=False)
            self.message = "检测完成"
        except Exception as exc:  # noqa: BLE001
            log.exception("incremental sync failed")
            self.error = str(exc)
            self.message = "更新失败，继续使用本地索引"
        finally:
            self.running = False
            self.finished_at = utc_now()
            log.info("sync finished in %.1fs", time.time() - started)

    def state(self) -> dict:
        return {
            "syncing": self.running,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "status_message": self.message,
        }


SYNC = SyncManager()


def _json_bytes(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _split(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _needs_sync() -> bool:
    conn = connect()
    try:
        last = get_meta(conn, "last_sync")
    finally:
        conn.close()
    if not last:
        return True
    try:
        stamp = datetime.strptime(last, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return True
    return (datetime.now() - stamp).total_seconds() > 24 * 3600


def _meta_payload() -> dict:
    conn = connect()
    try:
        sites = []
        rows = {
            row["site"]: int(row["n"])
            for row in conn.execute(
                "SELECT site, COUNT(*) AS n FROM items GROUP BY site"
            )
        }
        for key, site in config.SITES.items():
            sites.append({
                "key": key,
                "name": site["name"],
                "short": site["short"],
                "color": site["color"],
                "home": site["home"],
                "count": rows.get(key, 0),
            })
        total = count_items(conn)
        last_sync = get_meta(conn, "last_sync")
        last_check = get_meta(conn, "last_check")
        authors = int(conn.execute(
            "SELECT COUNT(*) FROM items WHERE kind='author'"
        ).fetchone()[0])
    finally:
        conn.close()
    state = SYNC.state()
    return {
        "version": config.VERSION,
        "sites": sites,
        "total": total,
        "authors": authors,
        "last_sync": last_sync,
        "last_check": last_check,
        "needs_sync": _needs_sync(),
        **state,
    }


def _status_payload() -> dict:
    conn = connect()
    try:
        total = count_items(conn)
        last_sync = get_meta(conn, "last_sync")
        last_check = get_meta(conn, "last_check")
    finally:
        conn.close()
    return {
        "total": total,
        "last_sync": last_sync,
        "last_check": last_check,
        "needs_sync": _needs_sync(),
        **SYNC.state(),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = f"AsmrHub/{config.VERSION}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        log.debug("%s - %s", self.address_string(), fmt % args)

    # ---------------------------------------------------------------- responses
    def _send(self, status: int, body: bytes, content_type: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, payload, status: int = 200) -> None:
        self._send(status, _json_bytes(payload), "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"ok": False, "error": message}, status)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            return {}
        if length <= 0 or length > MAX_BODY:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    # --------------------------------------------------------------------- GET
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path in ("/", "/index.html"):
                return self._serve_file(config.web_dir() / "index.html")
            if path.startswith("/static/"):
                relative = path[len("/static/"):]
                target = (config.web_dir() / "static" / relative).resolve()
                static_root = (config.web_dir() / "static").resolve()
                if static_root not in target.parents and target != static_root:
                    return self._error(403, "forbidden")
                return self._serve_file(target)
            if path == "/api/meta":
                return self._json(_meta_payload())
            if path == "/api/status":
                return self._json(_status_payload())
            if path == "/api/items":
                return self._items(parsed)
            if path == "/api/random":
                return self._random(parsed)
            if path == "/api/img":
                return self._image(parsed)
            if path == "/api/health":
                return self._json({"ok": True})
            return self._error(404, "not found")
        except Exception:
            log.exception("GET %s failed", self.path)
            return self._error(500, "internal error")

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        origin = (self.headers.get("Origin") or "").rstrip("/")
        if origin:
            host = self.headers.get("Host") or ""
            allowed_origins = {
                f"http://{host}",
                f"http://localhost:{self.server.server_address[1]}",
                f"http://127.0.0.1:{self.server.server_address[1]}",
            }
            if origin not in allowed_origins:
                return self._error(403, "origin not allowed")
        try:
            if path == "/api/fav":
                return self._favorite()
            if path == "/api/open":
                return self._open()
            if path == "/api/refresh":
                started = SYNC.start()
                return self._json({"ok": True, "started": started}, 202 if started else 409)
            if path == "/api/open-search":
                return self._open_search()
            return self._error(404, "not found")
        except Exception:
            log.exception("POST %s failed", self.path)
            return self._error(500, "internal error")

    # ----------------------------------------------------------------- handlers
    def _serve_file(self, path: Path) -> None:
        if not path.is_file():
            return self._error(404, "not found")
        content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif path.suffix == ".js":
            content_type = "application/javascript; charset=utf-8"
        elif path.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        body = path.read_bytes()
        self._send(200, body, content_type, cache="no-cache")

    def _image(self, parsed) -> None:
        query = parse_qs(parsed.query)
        url = (query.get("u", [""])[0] or "").strip()
        try:
            width = int(query.get("w", ["520"])[0])
        except ValueError:
            width = 520
        width = max(120, min(900, width))
        host = (urlparse(url).hostname or "").lower()
        allowed = any(
            host == domain or host.endswith("." + domain)
            for site in config.SITES.values()
            for domain in site["domains"]
        )
        if not url.lower().startswith(("http://", "https://")) or not allowed:
            return self._error(400, "image url not allowed")

        cache_dir = config.data_dir() / "cache" / "images"
        cache_dir.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(f"{url}|{width}".encode("utf-8")).hexdigest()
        cache_file = cache_dir / f"{key}.jpg"
        if cache_file.is_file():
            return self._send(
                200, cache_file.read_bytes(), "image/jpeg",
                cache="public, max-age=604800",
            )

        try:
            response = requests.get(
                url, headers=IMAGE_HEADERS, timeout=25, stream=True
            )
            try:
                response.raise_for_status()
                final_host = (urlparse(response.url).hostname or "").lower()
                final_allowed = any(
                    final_host == domain or final_host.endswith("." + domain)
                    for site in config.SITES.values()
                    for domain in site["domains"]
                )
                if not final_allowed:
                    raise ValueError("image redirect not allowed")
                content_type = response.headers.get("Content-Type", "")
                data = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    data.extend(chunk)
                    if len(data) > 12 * 1024 * 1024:
                        raise ValueError("image too large")
                data = bytes(data)
            finally:
                response.close()
            if "image" not in content_type and not data[:4].startswith((b"\xff\xd8\xff", b"\x89PNG")):
                raise ValueError("not an image")
            try:
                from PIL import Image, ImageOps

                image = Image.open(io.BytesIO(data))
                image = ImageOps.exif_transpose(image)
                if image.mode not in ("RGB", "L"):
                    background = Image.new("RGB", image.size, (18, 16, 28))
                    if image.mode in ("RGBA", "LA"):
                        background.paste(image, mask=image.split()[-1])
                    image = background
                else:
                    image = image.convert("RGB")
                if image.width > width:
                    ratio = width / float(image.width)
                    image = image.resize(
                        (width, max(1, int(image.height * ratio))),
                        Image.Resampling.LANCZOS,
                    )
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=82, optimize=True, progressive=True)
                data = buffer.getvalue()
            except Exception:
                log.debug("image resized without Pillow: %s", url)

            cache_file.write_bytes(data)
            if cache_file.stat().st_size and sum(
                f.stat().st_size for f in cache_dir.glob("*.jpg")
            ) > IMAGE_CACHE_LIMIT:
                for old in sorted(cache_dir.glob("*.jpg"), key=lambda f: f.stat().st_mtime)[:40]:
                    try:
                        old.unlink()
                    except OSError:
                        pass
            return self._send(200, data, "image/jpeg", cache="public, max-age=604800")
        except Exception:
            log.debug("image proxy failed: %s", url)
            return self._error(404, "image unavailable")

    def _items(self, parsed) -> None:
        query = parse_qs(parsed.query)
        filters = {
            "site": _split(query.get("site", [""])[0]),
            "kind": _split(query.get("kind", [""])[0]),
            "media": _split(query.get("media", [""])[0]),
            "category": _split(query.get("category", [""])[0]),
            "language": _split(query.get("language", [""])[0]),
            "region": _split(query.get("region", [""])[0]),
            "platform": _split(query.get("platform", [""])[0]),
            "access": _split(query.get("access", [""])[0]),
            "duration": _split(query.get("duration", [""])[0]),
            "role": _split(query.get("role", [""])[0]),
            "scene": _split(query.get("scene", [""])[0]),
            "prop": _split(query.get("prop", [""])[0]),
        }
        fav = query.get("fav", ["0"])[0] in ("1", "true", "yes")
        if fav:
            filters["fav"] = ["1"]
        try:
            page = int(query.get("page", ["1"])[0])
            per_page = int(query.get("per_page", ["48"])[0])
        except ValueError:
            page, per_page = 1, 48
        conn = connect()
        try:
            result = query_items(
                conn,
                filters=filters,
                q=query.get("q", [""])[0][:120],
                sort=query.get("sort", ["smart"])[0],
                page=page,
                per_page=per_page,
            )
        finally:
            conn.close()
        return self._json(result)

    def _random(self, parsed) -> None:
        query = parse_qs(parsed.query)
        filters = {
            "site": _split(query.get("site", [""])[0]),
            "kind": _split(query.get("kind", [""])[0]),
            "media": _split(query.get("media", [""])[0]),
            "category": _split(query.get("category", [""])[0]),
            "language": _split(query.get("language", [""])[0]),
            "region": _split(query.get("region", [""])[0]),
            "platform": _split(query.get("platform", [""])[0]),
            "access": _split(query.get("access", [""])[0]),
            "duration": _split(query.get("duration", [""])[0]),
            "role": _split(query.get("role", [""])[0]),
            "scene": _split(query.get("scene", [""])[0]),
            "prop": _split(query.get("prop", [""])[0]),
        }
        if query.get("fav", ["0"])[0] in ("1", "true"):
            filters["fav"] = ["1"]
        conn = connect()
        try:
            item = random_item(
                conn, filters=filters, q=query.get("q", [""])[0][:120]
            )
        finally:
            conn.close()
        return self._json({"item": item})

    def _favorite(self) -> None:
        payload = self._read_json()
        item_id = str(payload.get("id") or "")
        if not item_id:
            return self._error(400, "missing id")
        value = payload.get("value")
        if value is not None:
            value = bool(value)
        conn = connect()
        try:
            if not get_item(conn, item_id):
                return self._error(404, "item not found")
            favorite = toggle_favorite(conn, item_id, value)
            count = int(conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0])
        finally:
            conn.close()
        return self._json({"ok": True, "favorite": favorite, "count": count})

    def _open_search(self) -> None:
        payload = self._read_json()
        platform = str(payload.get("platform") or "").lower()
        keyword = str(payload.get("q") or "ASMR").strip()[:80]
        urls = {
            "bilibili": "https://search.bilibili.com/all?keyword=" + quote(keyword, safe=""),
            "douyin": "https://www.douyin.com/search/" + quote(keyword, safe=""),
            "google": "https://www.google.com/search?q=" + quote(f"{keyword} ASMR", safe=""),
            "tieba": "https://tieba.baidu.com/f/search/res?ie=utf-8&qw=" + quote(keyword, safe=""),
            "zhihu": "https://www.zhihu.com/search?type=content&q=" + quote(keyword, safe=""),
            "xiaohongshu": "https://www.xiaohongshu.com/search_result?keyword=" + quote(keyword, safe=""),
        }
        url = urls.get(platform)
        if not url:
            return self._error(400, "unknown platform")
        try:
            webbrowser.open(url, new=2, autoraise=True)
        except Exception:
            log.exception("cannot open search")
            return self._error(500, "cannot open browser")
        return self._json({"ok": True, "url": url})

    def _open(self) -> None:
        payload = self._read_json()
        item_id = str(payload.get("id") or "")
        conn = connect()
        try:
            item = get_item(conn, item_id)
        finally:
            conn.close()
        if not item:
            return self._error(404, "item not found")
        url = item.get("url") or ""
        host = (urlparse(url).hostname or "").lower()
        allowed = any(
            host == domain or host.endswith("." + domain)
            for site in config.SITES.values()
            for domain in site["domains"]
        )
        if not allowed:
            return self._error(400, "url not allowed")
        try:
            webbrowser.open(url, new=2, autoraise=True)
        except Exception:
            log.exception("cannot open browser")
            return self._error(500, "cannot open browser")
        return self._json({"ok": True, "url": url})


def create_server(port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server, server.server_address[1]
