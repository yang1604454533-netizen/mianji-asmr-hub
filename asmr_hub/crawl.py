"""Crawlers for the five ASMR sites.

The crawlers are intentionally polite and resumable: every item is written to
SQLite as soon as it is parsed, and sources are independent of each other.
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import re
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from . import config
from .db import (
    connect,
    count_items,
    existing_ids,
    init_db,
    max_published,
    rebuild_fts,
    remove_asmronline_duplicates,
    set_meta,
    upsert_items,
)
from .taxonomy import (
    as_item,
    clean_text,
    detect_language,
    parse_date,
    parse_duration,
    pick_author,
)

log = logging.getLogger("asmr.crawl")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
}
TIMEOUT = 40
WORKERS = 6

_local = threading.local()


def _session() -> requests.Session:
    session = getattr(_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update(HEADERS)
        _local.session = session
    return session


def http_get(
    url: str,
    *,
    timeout: int = TIMEOUT,
    retries: int = 3,
    allow_404: bool = True,
) -> requests.Response | None:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            time.sleep(random.uniform(0.03, 0.12))
            response = _session().get(url, timeout=timeout)
            if response.status_code == 404 and allow_404:
                return None
            response.raise_for_status()
            return response
        except Exception as exc:  # noqa: BLE001 - crawler must survive single pages
            last_error = exc
            if attempt + 1 < retries:
                time.sleep(0.8 * (attempt + 1) + random.random())
    log.warning("GET failed %s: %s", url, last_error)
    return None


def get_html(url: str, **kwargs: Any) -> str | None:
    response = http_get(url, **kwargs)
    if response is None:
        return None
    return response.content.decode("utf-8", errors="ignore")


def get_json(url: str, **kwargs: Any) -> Any | None:
    response = http_get(url, **kwargs)
    if response is None:
        return None
    try:
        return response.json()
    except Exception:
        log.warning("bad JSON: %s", url)
        return None


def absolute(base: str, href: str | None) -> str:
    if not href:
        return ""
    return urljoin(base, href)


def image_from_style(style: str | None) -> str:
    if not style:
        return ""
    match = re.search(r"url\(['\"]?(.*?)['\"]?\)", style)
    return match.group(1) if match else ""


def image_from_tag(tag) -> str:
    if tag is None:
        return ""
    for attr in (
        "data-wpfc-original-src", "data-src", "data-original", "data-lazy-src",
        "src",
    ):
        value = tag.get(attr)
        if value and not value.startswith("data:"):
            return value
    return image_from_style(tag.get("style"))


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def _max_page(soup: BeautifulSoup) -> int:
    pages = []
    for anchor in soup.find_all("a", href=True):
        match = re.search(r"/page/(\d+)", anchor["href"])
        if match:
            pages.append(int(match.group(1)))
    return max(pages) if pages else 1


def pmap(
    func: Callable[[Any], Any],
    values: Sequence[Any],
    *,
    workers: int = WORKERS,
    label: str = "",
) -> Iterable[tuple[Any, Any]]:
    if not values:
        return
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(func, value): value for value in values}
        done = 0
        for future in as_completed(futures):
            value = futures[future]
            done += 1
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001
                log.warning("%s item failed: %r (%s)", label, value, exc)
                result = None
            if label and (done % 50 == 0 or done == len(values)):
                log.info("%s %d/%d", label, done, len(values))
            yield value, result


# ---------------------------------------------------------------------------
# WordPress helpers
# ---------------------------------------------------------------------------


def wp_total_pages(response: requests.Response | None) -> int:
    if response is None:
        return 1
    try:
        return max(1, int(response.headers.get("X-WP-TotalPages", "1")))
    except ValueError:
        return 1


def load_wp_terms(base: str, taxonomy: str) -> dict[int, str]:
    url = f"{base}/wp-json/wp/v2/{taxonomy}?per_page=100&page=1&_fields=id,name"
    response = http_get(url)
    total_pages = wp_total_pages(response)
    mapping: dict[int, str] = {}
    if response is not None:
        try:
            for term in response.json():
                mapping[int(term["id"])] = clean_text(term.get("name"))
        except Exception:
            pass
    if total_pages > 1:
        urls = [
            f"{base}/wp-json/wp/v2/{taxonomy}?per_page=100&page={page}&_fields=id,name"
            for page in range(2, total_pages + 1)
        ]
        for _, data in pmap(get_json, urls, label=f"{taxonomy} terms"):
            for term in data or []:
                try:
                    mapping[int(term["id"])] = clean_text(term.get("name"))
                except Exception:
                    continue
    return mapping


def wp_post_url(base: str, post_id: int) -> str:
    return (
        f"{base}/wp-json/wp/v2/posts/{post_id}"
        "?_embed=wp:featuredmedia"
        "&_fields=id,date,link,title,categories,tags,excerpt,content,"
        "featured_media,_links,_embedded"
    )


def wp_post_to_item(
    post: dict,
    *,
    site: str,
    kind: str,
    region: str | None,
    cat_map: dict[int, str],
    tag_map: dict[int, str],
    fallback_title: str = "",
    fallback_image: str = "",
    fallback_description: str = "",
    media: str = "video",
    access: str | None = None,
) -> dict:
    title = clean_text(post.get("title", {}).get("rendered") or fallback_title)
    content = clean_text(post.get("content", {}).get("rendered") or "")
    excerpt = clean_text(post.get("excerpt", {}).get("rendered") or "")
    description = content or fallback_description
    if len(description) > 700:
        description = description[:699].rstrip() + "…"
    if not description:
        description = excerpt
    cats = [cat_map.get(int(c), "").strip() for c in post.get("categories") or []]
    cats = [c for c in cats if c]
    tags = [tag_map.get(int(t), "").strip() for t in post.get("tags") or []]
    tags = [t for t in tags if t]
    image = fallback_image
    embedded = post.get("_embedded", {}).get("wp:featuredmedia") or []
    if embedded and isinstance(embedded, list):
        image = embedded[0].get("source_url") or image
    published = parse_date(post.get("date"))
    link = post.get("link") or ""
    language = detect_language(title, description, region)
    author = ""
    if kind == "author":
        author = ""
    else:
        author = pick_author(title, tags)
        if not author:
            bracket = re.match(
                r"^\s*(?:NICO限定|Nico限定|Fanclub|Fantia|YouTube|B站|"
                r"中文asmr|免费分享)?\s*[\[【]([^\]】]{2,40})[\]】]",
                title,
                re.IGNORECASE,
            )
            if bracket:
                author = clean_text(bracket.group(1))
        if not author:
            # 助眠啦 / 中文ASMR often tag the uploader without repeating the
            # exact name in the title (e.g. tag "aki秋水" vs title "秋水…").
            from .taxonomy import GENERIC_TAG_WORDS
            for tag in tags:
                plain = tag.lstrip("#").strip()
                if len(plain) < 2 or len(plain) > 32:
                    continue
                if plain.lower() in GENERIC_TAG_WORDS:
                    continue
                if any(word in plain for word in ("在线", "视频", "音频", "限定", "分享", "会员")):
                    continue
                author = plain
                break
    return as_item(
        item_id=f"{site}:{'a' if kind == 'author' else 'w'}:{post.get('id')}",
        site=site,
        kind=kind,
        media=media,
        title=title,
        url=link,
        image=image,
        author=author,
        description=description,
        source_categories=cats,
        tags=tags,
        language=language,
        region=region,
        access=access,
        duration=parse_duration(title),
        published=published,
        native_order=int(post.get("id") or 0),
    )


# ---------------------------------------------------------------------------
# asmrdq / asmr1 author directories
# ---------------------------------------------------------------------------


def parse_author_card(card, site: str, region: str, base: str) -> dict | None:
    anchor = card.select_one("a.list-goto")
    if anchor is None:
        anchor = card.find("a", href=True)
    if anchor is None:
        return None
    href = absolute(base, anchor.get("href"))
    match = re.search(r"/(\d+)\.html", href)
    if not match:
        return None
    title_tag = card.select_one(".list-title")
    title = clean_text(title_tag.get_text(" ", strip=True) if title_tag else anchor.get("title"))
    if not title:
        return None
    image_tag = card.select_one(".media-content")
    image = image_from_tag(image_tag)
    subtitle_tag = card.select_one(".list-subtitle")
    subtitle = clean_text(subtitle_tag.get_text(" ", strip=True) if subtitle_tag else "")
    return {
        "id": int(match.group(1)),
        "url": href,
        "title": title,
        "image": image,
        "description": subtitle,
        "region": region,
        "site": site,
    }


def crawl_author_directory(
    conn: sqlite3.Connection,
    site: str,
    base: str,
    paths: dict[str, str],
    cat_map: dict[int, str],
    tag_map: dict[int, str],
    *,
    full: bool,
    page_limit: int | None = None,
) -> list[dict]:
    cards: list[dict] = []
    for region, path in paths.items():
        first_url = absolute(base, path)
        first_html = get_html(first_url)
        if not first_html:
            log.warning("%s: cannot load %s", site, first_url)
            continue
        first_soup = soup_of(first_html)
        max_page = _max_page(first_soup)
        if page_limit:
            max_page = min(max_page, page_limit)
        log.info("%s %s: %d list pages", site, region, max_page)

        def parse_page(page: int, path: str = path, region: str = region):
            url = absolute(base, path) if page == 1 else absolute(base, f"{path}/page/{page}")
            html = get_html(url)
            if not html:
                return []
            soup = soup_of(html)
            out = []
            for card in soup.select(".list-item"):
                parsed = parse_author_card(card, site, region, base)
                if parsed:
                    out.append(parsed)
            return out

        page_cards: list[dict] = []
        for _, result in pmap(
            parse_page,
            list(range(1, max_page + 1)),
            label=f"{site} {region} list",
        ):
            page_cards.extend(result or [])
        seen = set()
        for card in page_cards:
            if card["id"] in seen:
                continue
            seen.add(card["id"])
            cards.append(card)

    if not cards:
        return []

    if not full:
        existing_ids_set = existing_ids(conn, site)
        cards = [
            card for card in cards
            if f"{site}:a:{card['id']}" not in existing_ids_set
        ]
        if not cards:
            return []

    def detail(card: dict) -> dict | None:
        post = get_json(wp_post_url(base, card["id"]))
        if not post:
            return as_item(
                item_id=f"{site}:a:{card['id']}",
                site=site,
                kind="author",
                media="author",
                title=card["title"],
                url=card["url"],
                image=card["image"],
                description=card["description"],
                region=card["region"],
                language=detect_language(card["title"], card["description"], card["region"]),
                published="",
                native_order=card["id"],
            )
        item = wp_post_to_item(
            post,
            site=site,
            kind="author",
            region=card["region"],
            cat_map=cat_map,
            tag_map=tag_map,
            fallback_title=card["title"],
            fallback_image=card["image"],
            fallback_description=card["description"],
            media="author",
        )
        item["author"] = ""
        item["author_url"] = ""
        return item

    results: list[dict] = []
    for _, item in pmap(detail, cards, label=f"{site} authors"):
        if item:
            results.append(item)
    return results


# ---------------------------------------------------------------------------
# asmrdq / asmr1
# ---------------------------------------------------------------------------


def crawl_asmrdq(conn: sqlite3.Connection, *, full: bool, page_limit: int | None = None):
    site = "asmrdq"
    base = "https://asmrdq.com"
    cat_map = load_wp_terms(base, "categories")
    tag_map = load_wp_terms(base, "tags")
    paths = {"cn": "/quanbuzuozhe/guoneizuozhe", "overseas": "/quanbuzuozhe/guowaizuozhe"}
    if not full and page_limit is None:
        page_limit = 2
    items = crawl_author_directory(
        conn, site, base, paths, cat_map, tag_map, full=full, page_limit=page_limit
    )
    if not full:
        existing = existing_ids(conn, site)
        items = [item for item in items if item["id"] not in existing]
    upsert_items(conn, items)
    log.info("%s: %d items", site, len(items))


def crawl_asmr1(conn: sqlite3.Connection, *, full: bool, page_limit: int | None = None):
    site = "asmr1"
    base = "https://asmr1.com"
    cat_map = load_wp_terms(base, "categories")
    tag_map = load_wp_terms(base, "tags")
    paths = {"cn": "/all/cn", "overseas": "/all/gw"}
    if not full and page_limit is None:
        page_limit = 2
    items = crawl_author_directory(
        conn, site, base, paths, cat_map, tag_map, full=full, page_limit=page_limit
    )
    if not full:
        existing = existing_ids(conn, site)
        items = [item for item in items if item["id"] not in existing]
    upsert_items(conn, items)
    log.info("%s: %d items", site, len(items))


# ---------------------------------------------------------------------------
# WordPress content sites
# ---------------------------------------------------------------------------


def wp_posts_page_url(base: str, page: int, after: str | None = None) -> str:
    query = (
        f"per_page=100&page={page}&orderby=date&order=desc"
        "&_embed=wp:featuredmedia"
        "&_fields=id,date,link,title,categories,tags,excerpt,content,"
        "featured_media,_links,_embedded"
    )
    if after:
        # WP's `after` wants a full ISO timestamp; our stored value is a date.
        stamp = after if "T" in after else f"{after}T00:00:00"
        query += f"&after={stamp}"
    return f"{base}/wp-json/wp/v2/posts?{query}"


def fetch_wp_posts(base: str, after: str | None = None) -> list[dict]:
    first_url = wp_posts_page_url(base, 1, after)
    response = http_get(first_url)
    if response is None:
        return []
    pages = wp_total_pages(response)
    posts: list[dict] = []
    try:
        posts.extend(response.json())
    except Exception:
        return []
    if pages > 1:
        urls = [wp_posts_page_url(base, page, after) for page in range(2, pages + 1)]
        for _, data in pmap(get_json, urls, label=f"{base} posts"):
            posts.extend(data or [])
    # Incremental requests with `after` usually have exactly one page; guard
    # against duplicated posts from overlapping pages.
    unique: dict[int, dict] = {}
    for post in posts:
        try:
            unique[int(post["id"])] = post
        except Exception:
            continue
    return list(unique.values())


def crawl_wp_content(
    conn: sqlite3.Connection,
    *,
    site: str,
    base: str,
    kind: str = "work",
    media_default: str = "video",
    full: bool,
    page_limit: int | None = None,
    exclude_only: set[str] | None = None,
) -> None:
    cat_map = load_wp_terms(base, "categories")
    tag_map = load_wp_terms(base, "tags")
    after = None if full else max_published(conn, site)
    posts = fetch_wp_posts(base, after=after)
    if page_limit:
        posts = posts[: page_limit]
    if not posts:
        log.info("%s: no new posts", site)
        return

    items = []
    for post in posts:
        cats = [cat_map.get(int(c), "") for c in post.get("categories") or []]
        cats = {c for c in cats if c}
        if exclude_only and cats and cats.issubset(exclude_only):
            continue
        region = None
        if "国内助眠" in cats:
            region = "cn"
        elif "国外助眠" in cats:
            region = "overseas"
        media = media_default
        if any("音频" in c for c in cats):
            media = "audio"
        if any("视频" in c for c in cats):
            media = "video"
        access = None
        joined = " ".join(cats)
        if any(word in joined for word in ("VIP", "会员", "专属")):
            access = "member"
        elif site in ("asmrla",):
            access = "free"
        item = wp_post_to_item(
            post,
            site=site,
            kind=kind,
            region=region,
            cat_map=cat_map,
            tag_map=tag_map,
            media=media,
            access=access,
        )
        items.append(item)

    if not full:
        existing = existing_ids(conn, site)
        items = [item for item in items if item["id"] not in existing]
    upsert_items(conn, items)
    log.info("%s: %d items (after=%s)", site, len(items), after)


def crawl_asmrla(conn: sqlite3.Connection, *, full: bool, page_limit: int | None = None):
    crawl_wp_content(
        conn,
        site="asmrla",
        base="https://asmrla.com",
        full=full,
        page_limit=page_limit,
    )


def crawl_asmrzm2(conn: sqlite3.Connection, *, full: bool, page_limit: int | None = None):
    crawl_wp_content(
        conn,
        site="asmrzm2",
        base="https://www.asmrzm2.com",
        full=full,
        page_limit=page_limit,
        exclude_only={"卡密教程", "活动福利", "站内"},
    )


# ---------------------------------------------------------------------------
# 番茄助眠 (miasmr / qqasmr)
# ---------------------------------------------------------------------------

MIASMR_CATEGORIES = {
    1: ("混合ASMR", "mix-asmr"),
    2: ("角色扮演", "role-play"),
    3: ("口腔音", "mouth-sounds"),
    4: ("耳朵清洁", "ear-cleaning"),
    5: ("视觉ASMR", "visual-asmr"),
    6: ("物体刮擦", "scratching"),
    7: ("咀嚼音", "eating-sounds"),
    8: ("按摩推拿", "massage"),
    9: ("水的声音", "liquid-sounds"),
    10: ("心跳音", "heartbeat"),
    11: ("耳边轻语", "whispering"),
    12: ("物体敲击", "tapping"),
    13: ("史莱姆", "slime"),
    14: ("触发词", "trigger-words"),
    15: ("白噪音", "white-noise"),
}


def _miasmr_relative_date(text: str) -> str:
    now = datetime.now()
    if "刚刚" in text:
        return now.strftime("%Y-%m-%d")
    match = re.search(r"(\d+)\s*(分钟|小时|天|周|个月)前", text)
    if not match:
        return ""
    amount = int(match.group(1))
    unit = match.group(2)
    days = {"分钟": 0, "小时": 0, "天": amount, "周": amount * 7, "个月": amount * 30}[unit]
    return (now - timedelta(days=days)).strftime("%Y-%m-%d")


def _miasmr_author(title: str, artist_name: str = "") -> tuple[str, str]:
    match = re.match(r"^\s*\[([^\]]+)\]", title)
    if match:
        return clean_text(match.group(1)), ""
    return clean_text(artist_name), ""


def _miasmr_item(
    *,
    video_id: int,
    title: str,
    image: str,
    category_name: str,
    duration: int | None,
    published: str,
    artist_name: str,
    artist_username: str,
) -> dict:
    author, _ = _miasmr_author(title, artist_name)
    author_url = (
        f"https://miasmr.com/zh/artist/{artist_username}"
        if artist_username and not re.match(r"^\s*\[", title)
        else ""
    )
    return as_item(
        item_id=f"miasmr:w:{video_id}",
        site="miasmr",
        kind="work",
        media="video",
        title=title,
        url=f"https://miasmr.com/zh/video/{video_id}",
        image=image,
        author=author,
        author_url=author_url,
        source_categories=[category_name],
        tags=[category_name],
        access="free",
        duration=duration,
        published=published,
        native_order=video_id,
    )


def parse_miasmr_cards(html: str, category_name: str) -> list[dict]:
    soup = soup_of(html)
    items: list[dict] = []
    for article in soup.select("article"):
        link = article.select_one('a[href^="/zh/video/"]')
        if not link:
            continue
        match = re.search(r"/zh/video/(\d+)", link.get("href", ""))
        if not match:
            continue
        title_tag = article.select_one("h2")
        if not title_tag:
            continue
        title = clean_text(title_tag.get_text(" ", strip=True))
        if not title:
            continue
        image_tag = article.select_one("img")
        image = image_from_tag(image_tag)
        artist_tag = article.select_one('a[href^="/zh/artist/"]')
        artist_name = clean_text(artist_tag.get_text(" ", strip=True)) if artist_tag else ""
        artist_username = ""
        if artist_tag:
            artist_username = artist_tag.get("href", "").rstrip("/").rsplit("/", 1)[-1]
        duration_text = ""
        for span in article.select("span"):
            text = clean_text(span.get_text(" ", strip=True))
            if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text):
                duration_text = text
                break
        items.append(_miasmr_item(
            video_id=int(match.group(1)),
            title=title,
            image=image,
            category_name=category_name,
            duration=parse_duration(duration_text or title),
            published=_miasmr_relative_date(article.get_text(" ", strip=True)),
            artist_name=artist_name,
            artist_username=artist_username,
        ))
    return items


def fetch_miasmr_category_page(category_id: int, page: int) -> dict | None:
    url = (
        "https://miasmr.com/api/catalog/home-feed"
        f"?locale=zh&category={category_id}&page={page}"
    )
    return get_json(url)


def crawl_miasmr(
    conn: sqlite3.Connection,
    *,
    full: bool,
    limit: int | None = None,
):
    # Page 1 of each category is pre-rendered into the trigger page; the JSON
    # feed intentionally starts at page 2.  Combining both gives complete
    # coverage with ~130 light requests instead of one request per video.
    tasks = list(MIASMR_CATEGORIES.items())
    if limit:
        tasks = tasks[:limit]

    trigger_items: dict[int, dict] = {}
    for index, (category_id, (name, slug)) in enumerate(tasks):
        cards: list[dict] = []
        for attempt in range(2):
            html = get_html(f"https://miasmr.com/zh?trigger={slug}")
            if html:
                cards = parse_miasmr_cards(html, name)
                if cards:
                    break
            # The site throttles bursts; page 1 is worth a short cooldown.
            time.sleep(10 + attempt * 8)
        for item in cards:
            trigger_items[int(item["native_order"])] = item
        log.info("miasmr: trigger %s -> %d first-page items", name, len(cards))
        if index + 1 < len(tasks):
            time.sleep(0.8)

    def fetch_pages(category_id: int):
        name = MIASMR_CATEGORIES[category_id][0]
        first = fetch_miasmr_category_page(category_id, 2)
        if not first:
            return []
        total = int(first.get("total") or 0)
        result: list[dict] = []
        pages = [2]
        if full and total:
            last_page = min(80, (total + 11) // 12 + 1)
            pages = list(range(2, last_page + 1))
        for page in pages:
            data = first if page == 2 else fetch_miasmr_category_page(category_id, page)
            if not data:
                continue
            for entry in data.get("items") or []:
                try:
                    video_id = int(entry["id"])
                except Exception:
                    continue
                artist = entry.get("artist") or {}
                category = entry.get("category") or {}
                item = _miasmr_item(
                    video_id=video_id,
                    title=clean_text(entry.get("title") or ""),
                    image=entry.get("cover_url") or "",
                    category_name=clean_text(category.get("name") or name),
                    duration=int(entry.get("duration") or 0) or None,
                    published=parse_date(entry.get("created_at")) or "",
                    artist_name=clean_text(artist.get("nickname") or ""),
                    artist_username=clean_text(artist.get("username") or ""),
                )
                result.append(item)
        return result

    api_items: dict[int, dict] = {}
    categories = [cid for cid, _ in tasks]
    for _, result in pmap(fetch_pages, categories, workers=4, label="miasmr feed"):
        for item in result or []:
            api_items[int(item["native_order"])] = item

    merged = dict(trigger_items)
    merged.update(api_items)

    if not full:
        existing = existing_ids(conn, "miasmr")
        merged = {
            video_id: item
            for video_id, item in merged.items()
            if item["id"] not in existing
        }

    items = list(merged.values())
    log.info("miasmr: %d unique items (%d first-page, %d feed)",
             len(items), len(trigger_items), len(api_items))
    for start in range(0, len(items), 100):
        upsert_items(conn, items[start:start + 100])


# ---------------------------------------------------------------------------
# 哔哩哔哩 (Bilibili search API)
# ---------------------------------------------------------------------------

BILI_CREATOR_MID = "27338152"
BILI_CREATOR_QUERIES = ["李允儿er的助眠小窝", "李允儿助眠"]

# (keyword, max full pages).  20 results per page.
BILI_KEYWORDS = [
    ("ASMR", 20),
    ("ASMR助眠", 12),
    ("助眠", 12),
    ("ASMR掏耳", 10),
    ("ASMR采耳", 10),
    ("ASMR口腔音", 8),
    ("ASMR白噪音", 8),
    ("ASMR角色扮演", 8),
    ("ASMR按摩", 8),
    ("ASMR触发音", 6),
    ("ASMR无人声", 6),
    ("ASMR哄睡", 6),
    ("ASMR轻语", 6),
    ("ASMR耳语", 6),
    ("ASMR剧情", 6),
    ("ASMR女仆", 5),
    ("ASMR护士", 5),
    ("ASMR医生", 5),
    ("ASMR理发", 5),
    ("ASMR洗头", 5),
    ("ASMR化妆", 5),
    ("ASMR敲击", 5),
    ("ASMR刮擦", 5),
    ("ASMR水声", 5),
    ("ASMR咀嚼", 5),
    ("ASMR史莱姆", 5),
    ("ASMR视觉", 4),
    ("ASMR直播回放", 4),
    ("哄睡", 10),
    ("掏耳", 8),
    ("采耳", 8),
]


def _bilibili_item(entry: dict) -> dict | None:
    bvid = clean_text(entry.get("bvid") or "")
    title = clean_text(re.sub(r"</?em[^>]*>", "", entry.get("title") or ""))
    if not bvid or not title:
        return None
    tags = [clean_text(part) for part in (entry.get("tag") or "").split(",") if clean_text(part)]
    author = clean_text(entry.get("author") or "")
    pic = entry.get("pic") or ""
    image = f"https:{pic}" if pic.startswith("//") else pic
    pubdate = int(entry.get("pubdate") or 0)
    published = (
        datetime.fromtimestamp(pubdate).strftime("%Y-%m-%d") if pubdate else ""
    )
    item = as_item(
        item_id=f"bilibili:w:{bvid}",
        site="bilibili",
        kind="work",
        media="video",
        title=title,
        url=f"https://www.bilibili.com/video/{bvid}",
        image=image,
        author=author,
        author_url=(
            f"https://space.bilibili.com/{entry.get('mid')}"
            if entry.get("mid") else ""
        ),
        description=clean_text(entry.get("description") or "")[:700],
        source_categories=["B站", clean_text(entry.get("typename") or "")],
        tags=tags,
        access="free",
        duration=parse_duration(entry.get("duration") or ""),
        published=published,
        native_order=pubdate,
    )
    if "B站" not in item["platforms"]:
        item["platforms"].append("B站")
    return item


def crawl_bilibili(
    conn: sqlite3.Connection,
    *,
    full: bool,
    page_limit: int | None = None,
):
    session = requests.Session()
    session.headers.update(HEADERS)
    session.headers["Referer"] = "https://www.bilibili.com/"
    try:
        session.get("https://www.bilibili.com/", timeout=30)
    except Exception:
        pass

    found: dict[str, dict] = {}
    url = "https://api.bilibili.com/x/web-interface/search/type"

    def collect(keyword: str, pages: int, order: str, creator_mid: str | None = None) -> None:
        for page in range(1, pages + 1):
            params = {
                "search_type": "video",
                "keyword": keyword,
                "page": page,
                "order": order,
            }
            try:
                response = session.get(url, params=params, timeout=35)
                if response.status_code == 412:
                    time.sleep(12)
                    response = session.get(url, params=params, timeout=35)
                if response.status_code != 200:
                    break
                payload = response.json()
                if payload.get("code") != 0:
                    log.warning("bilibili search code %s: %s", payload.get("code"), keyword)
                    break
                entries = (payload.get("data") or {}).get("result") or []
            except Exception as exc:  # noqa: BLE001
                log.warning("bilibili search failed: %s (%s)", keyword, exc)
                break
            if not entries:
                break
            for entry in entries:
                if creator_mid and str(entry.get("mid")) != creator_mid:
                    continue
                item = _bilibili_item(entry)
                if item:
                    found[item["id"]] = item
            log.info("bilibili: %s page %d -> %d total", keyword, page, len(found))
            time.sleep(1.1)

    for keyword, max_pages in BILI_KEYWORDS:
        if page_limit:
            pages_for_query = page_limit
        elif full:
            pages_for_query = max_pages
        else:
            # Startup/incremental runs only need the newest page per keyword;
            # the main keywords get a second page for safety.
            pages_for_query = 2 if keyword in ("ASMR", "ASMR助眠", "助眠") else 1
        collect(keyword, pages_for_query, "totalrank" if full else "pubdate")

    # Her channel is a key special case: the generic ASMR queries only surface
    # a handful of her hundreds of uploads, so query the channel name directly.
    target_pages = page_limit or (15 if full else 2)
    for keyword in BILI_CREATOR_QUERIES:
        collect(keyword, target_pages, "pubdate", creator_mid=BILI_CREATOR_MID)

    items = list(found.values())
    if not full:
        existing = existing_ids(conn, "bilibili")
        items = [item for item in items if item["id"] not in existing]
    for start in range(0, len(items), 80):
        upsert_items(conn, items[start:start + 80])
    log.info("bilibili: %d items", len(items))


# ---------------------------------------------------------------------------
# YouTube (public search page)
# ---------------------------------------------------------------------------

YOUTUBE_QUERIES = [
    "ASMR",
    "ASMR sleep",
    "ASMR ear cleaning",
    "ASMR roleplay",
    "ASMR no talking",
    "ASMR massage",
    "ASMR tapping",
    "ASMR whispering",
    "中文ASMR",
    "ASMR 助眠",
    "ASMR 掏耳",
    "ASMR 耳语",
    "ASMR ear massage",
    "ASMR spa",
    "ASMR barber",
    "ASMR makeup",
    "ASMR doctor",
    "ASMR girlfriend",
    "ASMR Korean",
    "ASMR Japanese",
    "ASMR 咀嚼",
    "ASMR 采耳",
    "ASMR 白噪音",
    "ASMR 角色扮演",
]


def _relative_date(text: str) -> str:
    now = datetime.now()
    text = (text or "").strip()
    if not text or "刚刚" in text or "just now" in text.lower():
        return now.strftime("%Y-%m-%d")
    units_cn = {"秒": 0, "分钟": 0, "小时": 0, "天": 1, "周": 7, "个月": 30, "年": 365}
    match = re.search(r"(\d+)\s*(秒|分钟|小时|天|周|个月|年)前", text)
    if match:
        return (now - timedelta(days=int(match.group(1)) * units_cn[match.group(2)])).strftime("%Y-%m-%d")
    units_en = {"second": 0, "minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}
    match = re.search(
        r"(\d+)\s*(second|minute|hour|day|week|month|year)s?\s+ago",
        text, re.IGNORECASE,
    )
    if match:
        return (now - timedelta(days=int(match.group(1)) * units_en[match.group(2).lower()])).strftime("%Y-%m-%d")
    return ""


def _youtube_item(video: dict, query: str) -> dict | None:
    video_id = clean_text(video.get("videoId") or "")
    title_runs = ((video.get("title") or {}).get("runs") or [])
    title = clean_text("".join(run.get("text", "") for run in title_runs))
    if not video_id or not title:
        return None
    length = ((video.get("lengthText") or {}).get("simpleText") or "")
    published = _relative_date((video.get("publishedTimeText") or {}).get("simpleText") or "")
    byline = ((video.get("longBylineText") or {}).get("runs") or [])
    author = clean_text(byline[0].get("text", "")) if byline else ""
    author_url = ""
    if byline:
        canonical = (
            byline[0].get("navigationEndpoint", {})
            .get("browseEndpoint", {})
            .get("canonicalBaseUrl", "")
        )
        if canonical:
            author_url = "https://www.youtube.com" + canonical
    thumbs = ((video.get("thumbnail") or {}).get("thumbnails") or [])
    image = thumbs[-1].get("url", "") if thumbs else f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    description = ""
    snippet = ((video.get("descriptionSnippet") or {}).get("runs") or [])
    if snippet:
        description = clean_text("".join(run.get("text", "") for run in snippet))
    item = as_item(
        item_id=f"youtube:w:{video_id}",
        site="youtube",
        kind="work",
        media="video",
        title=title,
        url=f"https://www.youtube.com/watch?v={video_id}",
        image=image,
        author=author,
        author_url=author_url,
        description=description,
        source_categories=["YouTube", query],
        tags=["YouTube", query],
        access="free",
        duration=parse_duration(length),
        published=published,
        native_order=0,
    )
    if "YouTube" not in item["platforms"]:
        item["platforms"].append("YouTube")
    return item


def crawl_youtube(
    conn: sqlite3.Connection,
    *,
    full: bool,
    page_limit: int | None = None,
):
    session = requests.Session()
    session.headers.update(HEADERS)
    session.headers["Accept-Language"] = "zh-CN,zh;q=0.9,en;q=0.8"
    found: dict[str, dict] = {}
    for query in YOUTUBE_QUERIES:
        try:
            response = session.get(
                "https://www.youtube.com/results",
                params={"search_query": query},
                timeout=45,
            )
            if response.status_code != 200:
                log.warning("youtube search %s: HTTP %s", query, response.status_code)
                continue
            match = re.search(r"var ytInitialData = (\{.*?\});</script>", response.text, re.S)
            if not match:
                log.warning("youtube search %s: no ytInitialData", query)
                continue
            payload = json.loads(match.group(1))
        except Exception as exc:  # noqa: BLE001
            log.warning("youtube search failed: %s (%s)", query, exc)
            continue

        def walk(node):
            if isinstance(node, dict):
                if "videoRenderer" in node:
                    yield node["videoRenderer"]
                for value in node.values():
                    yield from walk(value)
            elif isinstance(node, list):
                for value in node:
                    yield from walk(value)

        for video in walk(payload):
            item = _youtube_item(video, query)
            if item:
                found[item["id"]] = item
        log.info("youtube: %s -> %d total", query, len(found))
        time.sleep(0.8)

    items = list(found.values())
    if not full:
        existing = existing_ids(conn, "youtube")
        items = [item for item in items if item["id"] not in existing]
    for start in range(0, len(items), 60):
        upsert_items(conn, items[start:start + 60])
    remove_asmronline_duplicates(conn)
    log.info("youtube: %d items", len(items))


# ---------------------------------------------------------------------------
# Sleep Island (podcast episodes)
# ---------------------------------------------------------------------------

SLEEP_ISLAND_BASE = "https://www.sleepisland.org/en/podcasts/show-8882a38b0328"


def _sleep_island_item(button) -> dict | None:
    title = clean_text(button.get("data-title") or "")
    audio = (button.get("data-preview-src") or "").split("?")[0]
    cover = button.get("data-cover") or ""
    if not title or not audio:
        return None
    li = button.find_parent("li")
    published = ""
    duration = None
    if li:
        time_tag = li.find("time")
        if time_tag and time_tag.get("datetime"):
            published = parse_date(time_tag["datetime"]) or ""
        paragraph = li.find("p")
        if paragraph:
            duration = parse_duration(paragraph.get_text(" ", strip=True))
    published_dt = published or ""
    native = 0
    if published_dt:
        try:
            native = int(datetime.strptime(published_dt, "%Y-%m-%d").timestamp())
        except ValueError:
            native = 0
    item = as_item(
        item_id=f"sleepisland:w:{Path(audio).stem}",
        site="sleepisland",
        kind="work",
        media="audio",
        title=title,
        url=audio,
        image=cover,
        author="Sleep Island",
        author_url=SLEEP_ISLAND_BASE,
        description="Sleep Island 的 ASMR / 助眠播客单集，点击可在浏览器中直接播放。",
        source_categories=["Sleep Island", "播客"],
        tags=["Sleep Island", "ASMR", "播客"],
        access="free",
        duration=duration,
        published=published,
        native_order=native,
    )
    return item


def crawl_sleepisland(
    conn: sqlite3.Connection,
    *,
    full: bool,
    page_limit: int | None = None,
):
    pages = page_limit or (12 if full else 1)
    found: dict[str, dict] = {}
    for page in range(1, pages + 1):
        url = SLEEP_ISLAND_BASE if page == 1 else f"{SLEEP_ISLAND_BASE}/{page}"
        html = get_html(url)
        if not html:
            break
        soup = soup_of(html)
        buttons = soup.select("button.ep-play[data-preview-src]")
        if not buttons:
            break
        for button in buttons:
            item = _sleep_island_item(button)
            if item:
                found[item["id"]] = item
        log.info("sleepisland: page %d -> %d total", page, len(found))
        time.sleep(0.4)
    items = list(found.values())
    if not full:
        existing = existing_ids(conn, "sleepisland")
        items = [item for item in items if item["id"] not in existing]
    if items:
        upsert_items(conn, items)
    log.info("sleepisland: %d items", len(items))


# ---------------------------------------------------------------------------
# ASMR Online (curated YouTube directory)
# ---------------------------------------------------------------------------

ASMR_ONLINE_BASE = "https://asmronline.net/"


def _asmr_online_items(html: str, existing_youtube: set[str]) -> list[dict]:
    soup = soup_of(html)
    found: dict[str, dict] = {}
    for table in soup.find_all("table"):
        image = table.find("img", src=re.compile(r"ytimg\.com/vi/([^/]+)"))
        if not image:
            continue
        match = re.search(r"ytimg\.com/vi/([^/]+)", image.get("src", ""))
        if not match:
            continue
        video_id = match.group(1)
        if video_id in found or video_id in existing_youtube:
            continue
        title_tag = table.find("b")
        title = clean_text(title_tag.get_text(" ", strip=True) if title_tag else "")
        if not title or title == "ASMR Online":
            continue
        author = ""
        for font in table.find_all("font"):
            text = font.get_text(" ", strip=True)
            if "👤" in text:
                author = text.replace("👤", "").strip()
                break
        tags = []
        for font in table.find_all("font", size="1.7"):
            tag = font.get_text(" ", strip=True).rstrip(";").strip()
            if tag and tag not in tags:
                tags.append(tag)
        text = table.get_text(" ", strip=True)
        date_match = re.search(
            r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2}),\s+(\d{4})",
            text,
        )
        published = ""
        if date_match:
            try:
                published = datetime.strptime(
                    " ".join(date_match.groups()), "%b %d %Y"
                ).strftime("%Y-%m-%d")
            except ValueError:
                published = ""
        item = as_item(
            item_id=f"asmronline:w:{video_id}",
            site="asmronline",
            kind="work",
            media="video",
            title=title,
            url=f"https://www.youtube.com/watch?v={video_id}",
            image=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            author=author,
            description="ASMR Online 收录的 YouTube ASMR 视频。",
            source_categories=["ASMR Online"] + tags,
            tags=tags,
            access="free",
            published=published,
            native_order=0,
        )
        if "YouTube" not in item["platforms"]:
            item["platforms"].append("YouTube")
        found[video_id] = item
    return list(found.values())


def crawl_asmr_online(
    conn: sqlite3.Connection,
    *,
    full: bool,
    page_limit: int | None = None,
):
    pages = page_limit or (6 if full else 1)
    existing_youtube = {
        row[0].split("v=")[-1]
        for row in conn.execute("SELECT url FROM items WHERE site='youtube'")
    }
    existing = existing_ids(conn, "asmronline") if not full else set()
    items: list[dict] = []
    for page in range(pages):
        offset = page * 40
        url = ASMR_ONLINE_BASE if offset == 0 else f"{ASMR_ONLINE_BASE}index.php?website_section=&offset={offset}"
        html = get_html(url)
        if not html:
            break
        page_items = _asmr_online_items(html, existing_youtube)
        if not page_items and page > 0:
            break
        items.extend(item for item in page_items if item["id"] not in existing)
        log.info("asmronline: page %d -> %d total", page + 1, len(items))
        time.sleep(0.7)
    if items:
        for start in range(0, len(items), 60):
            upsert_items(conn, items[start:start + 60])
    log.info("asmronline: %d items", len(items))


# ---------------------------------------------------------------------------
# Lightweight "is there anything new?" checks (run on every launch)
# ---------------------------------------------------------------------------


def _db_has_item(conn: sqlite3.Connection, item_id: str) -> bool:
    return conn.execute("SELECT 1 FROM items WHERE id=?", (item_id,)).fetchone() is not None


def _db_max_native(conn: sqlite3.Connection, site: str) -> int:
    row = conn.execute(
        "SELECT MAX(native_order) FROM items WHERE site=?", (site,)
    ).fetchone()
    return int(row[0] or 0) if row and row[0] else 0


def _check_wp_site(conn: sqlite3.Connection, site: str, base: str) -> bool:
    data = get_json(
        f"{base}/wp-json/wp/v2/posts?per_page=1&orderby=date&order=desc&_fields=id,date"
    )
    if not isinstance(data, list) or not data:
        return False
    latest = data[0]
    latest_id = int(latest.get("id") or 0)
    latest_date = parse_date(latest.get("date")) or ""
    if latest_id > _db_max_native(conn, site):
        return True
    known = max_published(conn, site) or ""
    return bool(latest_date and known and latest_date > known)


def _check_author_site(conn: sqlite3.Connection, site: str, base: str, paths) -> bool:
    existing = existing_ids(conn, site)
    for path in paths.values():
        html = get_html(absolute(base, path))
        if not html:
            continue
        soup = soup_of(html)
        for card in soup.select(".list-item"):
            parsed = parse_author_card(card, site, "cn", base)
            if parsed and f"{site}:a:{parsed['id']}" not in existing:
                return True
    return False


def _check_miasmr(conn: sqlite3.Connection) -> bool:
    html = get_html("https://miasmr.com/zh")
    if not html:
        return False
    items = parse_miasmr_cards(html, "综合")
    if not items:
        # Fall back to the public feed's first page.
        data = fetch_miasmr_category_page(1, 2)
        entries = (data or {}).get("items") or []
        if not entries:
            return False
        return int(entries[0].get("id") or 0) > _db_max_native(conn, "miasmr")
    latest = max(int(item["native_order"]) for item in items)
    return latest > _db_max_native(conn, "miasmr")


def _check_bilibili(conn: sqlite3.Connection) -> bool:
    session = requests.Session()
    session.headers.update(HEADERS)
    session.headers["Referer"] = "https://www.bilibili.com/"
    try:
        session.get("https://www.bilibili.com/", timeout=25)
    except Exception:
        pass
    try:
        response = session.get(
            "https://api.bilibili.com/x/web-interface/search/type",
            params={"search_type": "video", "keyword": "ASMR", "page": 1, "order": "pubdate"},
            timeout=30,
        )
        if response.status_code != 200:
            return False
        payload = response.json()
    except Exception:
        return False
    if payload.get("code") != 0:
        return False
    for entry in (payload.get("data") or {}).get("result") or []:
        bvid = clean_text(entry.get("bvid") or "")
        if bvid and not _db_has_item(conn, f"bilibili:w:{bvid}"):
            return True
    return False


def _check_youtube(conn: sqlite3.Connection) -> bool:
    session = requests.Session()
    session.headers.update(HEADERS)
    session.headers["Accept-Language"] = "zh-CN,zh;q=0.9,en;q=0.8"
    try:
        response = session.get(
            "https://www.youtube.com/results",
            params={"search_query": "ASMR"},
            timeout=35,
        )
        if response.status_code != 200:
            return False
        match = re.search(r"var ytInitialData = (\{.*?\});</script>", response.text, re.S)
        if not match:
            return False
        payload = json.loads(match.group(1))
    except Exception:
        return False

    def walk(node):
        if isinstance(node, dict):
            if "videoRenderer" in node:
                yield node["videoRenderer"]
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    for video in walk(payload):
        video_id = clean_text(video.get("videoId") or "")
        if video_id and not _db_has_item(conn, f"youtube:w:{video_id}"):
            return True
    return False


def _check_sleepisland(conn: sqlite3.Connection) -> bool:
    html = get_html(SLEEP_ISLAND_BASE)
    if not html:
        return False
    soup = soup_of(html)
    for button in soup.select("button.ep-play[data-preview-src]"):
        audio = (button.get("data-preview-src") or "").split("?")[0]
        stem = Path(audio).stem
        if stem and not _db_has_item(conn, f"sleepisland:w:{stem}"):
            return True
    return False


def _check_asmr_online(conn: sqlite3.Connection) -> bool:
    html = get_html(ASMR_ONLINE_BASE)
    if not html:
        return False
    for video_id in dict.fromkeys(re.findall(r"ytimg\.com/vi/([^/]+)", html)):
        if not _db_has_item(conn, f"youtube:w:{video_id}") and not _db_has_item(
            conn, f"asmronline:w:{video_id}"
        ):
            return True
    return False


def site_needs_update(conn: sqlite3.Connection, site: str) -> bool:
    """One cheap request (or a few) to decide whether a site has new items."""
    try:
        if site == "asmrdq":
            return _check_author_site(
                conn, site, "https://asmrdq.com",
                {"cn": "/quanbuzuozhe/guoneizuozhe", "overseas": "/quanbuzuozhe/guowaizuozhe"},
            )
        if site == "asmr1":
            return _check_author_site(
                conn, site, "https://asmr1.com",
                {"cn": "/all/cn", "overseas": "/all/gw"},
            )
        if site == "asmrla":
            return _check_wp_site(conn, site, "https://asmrla.com")
        if site == "asmrzm2":
            return _check_wp_site(conn, site, "https://www.asmrzm2.com")
        if site == "miasmr":
            return _check_miasmr(conn)
        if site == "bilibili":
            return _check_bilibili(conn)
        if site == "youtube":
            return _check_youtube(conn)
        if site == "sleepisland":
            return _check_sleepisland(conn)
        if site == "asmronline":
            return _check_asmr_online(conn)
    except Exception:
        log.warning("update check failed for %s", site, exc_info=True)
        return False
    return False


def check_sites(conn: sqlite3.Connection, sites: Sequence[str]) -> list[str]:
    """Return only the sites that appear to have new content."""
    dirty: list[str] = []
    for site in sites:
        needed = site_needs_update(conn, site)
        log.info("check %s: %s", site, "new content" if needed else "up to date")
        if needed:
            dirty.append(site)
    return dirty


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

SOURCES: dict[str, Callable[..., None]] = {
    "asmrdq": crawl_asmrdq,
    "asmr1": crawl_asmr1,
    "asmrla": crawl_asmrla,
    "miasmr": crawl_miasmr,
    "asmrzm2": crawl_asmrzm2,
    "bilibili": crawl_bilibili,
    "youtube": crawl_youtube,
    "sleepisland": crawl_sleepisland,
    "asmronline": crawl_asmr_online,
}


def crawl_all(
    db_path: str | Path | None = None,
    *,
    full: bool = True,
    sites: Sequence[str] | None = None,
    page_limit: int | None = None,
    limit: int | None = None,
) -> None:
    path = Path(db_path or config.db_path())
    if full and path.name == "seed.db" and path.exists():
        path.unlink()
    conn = connect(path)
    init_db(conn)
    started = time.time()
    selected = list(sites or SOURCES)
    if not full:
        known = [site for site in selected if site in SOURCES]
        try:
            dirty = check_sites(conn, known)
        except Exception:
            log.exception("site check failed; falling back to full incremental crawl")
            dirty = known
        log.info("startup check: %d/%d sites have new content", len(dirty), len(known))
        selected = dirty
    for site in selected:
        if site not in SOURCES:
            log.warning("unknown site: %s", site)
            continue
        log.info("=== %s ===", site)
        try:
            if site == "miasmr":
                crawl_miasmr(conn, full=full, limit=limit)
            else:
                SOURCES[site](conn, full=full, page_limit=page_limit)
            log.info("%s done (total %d)", site, count_items(conn))
        except Exception:
            log.exception("%s failed", site)
    remove_asmronline_duplicates(conn)
    rebuild_fts(conn)
    now_text = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    set_meta(conn, "last_check", now_text)
    set_meta(conn, "last_sync", now_text)
    set_meta(conn, "total_items", str(count_items(conn)))
    conn.execute("PRAGMA optimize")
    conn.commit()
    final_conn = connect(path)
    final_total = count_items(final_conn)
    final_conn.close()
    conn.close()
    log.info("finished in %.1fs, %d items -> %s", time.time() - started, final_total, path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Crawl ASMR sites into SQLite")
    parser.add_argument("--db", default=str(Path(config.data_dir()) / "seed.db"))
    parser.add_argument("--full", action="store_true", help="rebuild the database")
    parser.add_argument("--incremental", action="store_true", help="only fetch new items")
    parser.add_argument("--site", action="append", choices=list(SOURCES))
    parser.add_argument("--page-limit", type=int, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    full = not args.incremental
    crawl_all(
        args.db,
        full=full,
        sites=args.site,
        page_limit=args.page_limit,
        limit=args.limit,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
