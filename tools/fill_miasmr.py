"""Polite fill of the miasmr catalog pages that were rate-limited."""
from __future__ import annotations

import logging
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests

from asmr_hub.crawl import MIASMR_CATEGORIES, _miasmr_item
from asmr_hub.db import (
    connect, count_items, init_db, rebuild_fts, set_meta, upsert_items,
)
from asmr_hub.taxonomy import clean_text, parse_date

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("mi.fill")

H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36"}


def get_feed(category: int, page: int):
    url = (
        "https://miasmr.com/api/catalog/home-feed"
        f"?locale=zh&category={category}&page={page}"
    )
    for attempt in range(6):
        try:
            r = requests.get(url, headers=H, timeout=35)
            if r.status_code == 429:
                log.info("429 %s page %s, cooling down", category, page)
                time.sleep(30 + attempt * 10)
                continue
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            log.warning("feed error %s page %s: %s", category, page, exc)
            time.sleep(8 + attempt * 4)
    return None


def main() -> None:
    conn = connect(Path(__file__).resolve().parent.parent / "data" / "seed.db")
    init_db(conn)
    total_new = 0
    for category in sorted(MIASMR_CATEGORIES):
        name = MIASMR_CATEGORIES[category][0]
        first = get_feed(category, 2)
        if not first:
            log.warning("skip category %s (%s)", category, name)
            continue
        total = int(first.get("total") or 0)
        pages = max(2, (total + 11) // 12 + 1)
        log.info("category %s (%s): %d items, pages 2..%d", category, name, total, pages)
        batch = []
        for page in range(2, pages + 1):
            data = first if page == 2 else get_feed(category, page)
            if not data:
                log.warning("missing category %s page %s", category, page)
                continue
            entries = data.get("items") or []
            if not entries:
                break
            for entry in entries:
                artist = entry.get("artist") or {}
                cat = entry.get("category") or {}
                item = _miasmr_item(
                    video_id=int(entry["id"]),
                    title=clean_text(entry.get("title") or ""),
                    image=entry.get("cover_url") or "",
                    category_name=clean_text(cat.get("name") or name),
                    duration=int(entry.get("duration") or 0) or None,
                    published=parse_date(entry.get("created_at")) or "",
                    artist_name=clean_text(artist.get("nickname") or ""),
                    artist_username=clean_text(artist.get("username") or ""),
                )
                batch.append(item)
            if len(batch) >= 60:
                total_new += len(batch)
                upsert_items(conn, batch)
                batch.clear()
                log.info("saved %d", total_new)
            time.sleep(1.25)
        if batch:
            upsert_items(conn, batch)
            total_new += len(batch)
            batch.clear()
        log.info("category %s done, total saved %d", category, total_new)

    rebuild_fts(conn)
    set_meta(conn, "last_sync", datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    set_meta(conn, "total_items", str(count_items(conn)))
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("VACUUM")
    conn.close()
    log.info("done: %d upserts", total_new)


if __name__ == "__main__":
    main()
