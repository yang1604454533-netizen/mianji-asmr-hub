"""SQLite storage, filtering and facet aggregation."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import config
from .taxonomy import CATEGORY_ORDER, PLATFORM_ORDER

SCHEMA_VERSION = 1

LANGUAGE_LABELS = {
    "zh": "中文",
    "ja": "日语",
    "ko": "韩语",
    "en": "英语",
    "other": "其他",
}
REGION_LABELS = {"cn": "国内", "overseas": "海外", "unknown": "未知"}
MEDIA_LABELS = {"video": "视频", "audio": "音频", "author": "作者"}
ACCESS_LABELS = {"free": "免费", "member": "会员限定", "unknown": "未知"}
DURATION_LABELS = {
    "short": "15 分钟内",
    "mid": "15–30 分钟",
    "long": "30–60 分钟",
    "epic": "60 分钟以上",
}

SITE_ORDER = ["asmrdq", "asmr1", "asmrla", "miasmr", "asmrzm2", "bilibili", "youtube", "sleepisland", "asmronline", "asmr521", "ufov8", "asmrsp", "asmrone", "niconico", "applepodcast"]
DURATION_LABELS_ORDER = ["short", "mid", "long", "epic"]


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or config.db_path()), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS items (
            id TEXT PRIMARY KEY,
            site TEXT NOT NULL,
            kind TEXT NOT NULL,
            media TEXT NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            image TEXT,
            author TEXT,
            author_url TEXT,
            description TEXT,
            language TEXT,
            region TEXT,
            access TEXT,
            duration INTEGER,
            published TEXT,
            native_order INTEGER DEFAULT 0,
            raw_categories TEXT,
            raw_tags TEXT,
            adult INTEGER NOT NULL DEFAULT 0,
            fetched_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_items_site ON items(site);
        CREATE INDEX IF NOT EXISTS idx_items_kind ON items(kind);
        CREATE INDEX IF NOT EXISTS idx_items_lang ON items(language);
        CREATE INDEX IF NOT EXISTS idx_items_region ON items(region);
        CREATE INDEX IF NOT EXISTS idx_items_published ON items(published);

        CREATE TABLE IF NOT EXISTS item_categories (
            item_id TEXT NOT NULL,
            category TEXT NOT NULL,
            PRIMARY KEY (item_id, category)
        );
        CREATE INDEX IF NOT EXISTS idx_item_categories_cat
            ON item_categories(category);

        CREATE TABLE IF NOT EXISTS item_platforms (
            item_id TEXT NOT NULL,
            platform TEXT NOT NULL,
            PRIMARY KEY (item_id, platform)
        );
        CREATE INDEX IF NOT EXISTS idx_item_platforms_platform
            ON item_platforms(platform);

        CREATE TABLE IF NOT EXISTS item_traits (
            item_id TEXT NOT NULL,
            group_name TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (item_id, group_name, value)
        );
        CREATE INDEX IF NOT EXISTS idx_item_traits_group
            ON item_traits(group_name, value);

        CREATE TABLE IF NOT EXISTS favorites (
            item_id TEXT PRIMARY KEY,
            added_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
            title, author, description, raw_tags,
            content='items', content_rowid='rowid',
            tokenize='trigram'
        );

        CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
            INSERT INTO items_fts(rowid, title, author, description, raw_tags)
            VALUES (new.rowid, new.title, new.author, new.description, new.raw_tags);
        END;
        CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
            INSERT INTO items_fts(items_fts, rowid, title, author, description, raw_tags)
            VALUES ('delete', old.rowid, old.title, old.author, old.description, old.raw_tags);
        END;
        CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE ON items BEGIN
            INSERT INTO items_fts(items_fts, rowid, title, author, description, raw_tags)
            VALUES ('delete', old.rowid, old.title, old.author, old.description, old.raw_tags);
            INSERT INTO items_fts(rowid, title, author, description, raw_tags)
            VALUES (new.rowid, new.title, new.author, new.description, new.raw_tags);
        END;
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(items)")}
    if "adult" not in columns:
        conn.execute("ALTER TABLE items ADD COLUMN adult INTEGER NOT NULL DEFAULT 0")
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


def rebuild_fts(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO items_fts(items_fts) VALUES('rebuild')")
    conn.commit()


def set_meta(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()


def get_meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def _json_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _row_base(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "site": row["site"],
        "kind": row["kind"],
        "media": row["media"],
        "title": row["title"],
        "url": row["url"],
        "image": row["image"] or "",
        "author": row["author"] or "",
        "author_url": row["author_url"] or "",
        "description": row["description"] or "",
        "language": row["language"] or "other",
        "region": row["region"] or "unknown",
        "access": row["access"] or "unknown",
        "duration": row["duration"],
        "published": row["published"] or "",
        "native_order": row["native_order"] or 0,
        "adult": bool(row["adult"]) if "adult" in row.keys() else False,
        "categories": _json_list(row["raw_categories"]),
        "tags": _json_list(row["raw_tags"]),
        "platforms": [],
        "favorite": bool(row["favorite"]) if "favorite" in row.keys() else False,
    }


def upsert_items(conn: sqlite3.Connection, items: Iterable[dict[str, Any]]) -> int:
    """Insert or update items and their category/platform junctions."""
    rows = list(items)
    if not rows:
        return 0
    now = utc_now()
    with conn:
        for item in rows:
            conn.execute(
                """
                INSERT INTO items (
                    id, site, kind, media, title, url, image, author, author_url,
                    description, language, region, access, duration, published,
                    native_order, raw_categories, raw_tags, adult, fetched_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    site=excluded.site, kind=excluded.kind, media=excluded.media,
                    title=excluded.title, url=excluded.url, image=excluded.image,
                    author=excluded.author, author_url=excluded.author_url,
                    description=excluded.description, language=excluded.language,
                    region=excluded.region, access=excluded.access,
                    duration=excluded.duration, published=excluded.published,
                    native_order=excluded.native_order,
                    raw_categories=excluded.raw_categories,
                    raw_tags=excluded.raw_tags, adult=excluded.adult,
                    fetched_at=excluded.fetched_at
                """,
                (
                    item["id"],
                    item["site"],
                    item["kind"],
                    item["media"],
                    item["title"],
                    item["url"],
                    item.get("image") or "",
                    item.get("author") or "",
                    item.get("author_url") or "",
                    item.get("description") or "",
                    item.get("language") or "other",
                    item.get("region") or "unknown",
                    item.get("access") or "unknown",
                    item.get("duration"),
                    item.get("published") or "",
                    int(item.get("native_order") or 0),
                    json.dumps(item.get("categories") or [], ensure_ascii=False),
                    json.dumps(item.get("tags") or [], ensure_ascii=False),
                    1 if item.get("adult") else 0,
                    now,
                ),
            )
            conn.execute("DELETE FROM item_categories WHERE item_id=?", (item["id"],))
            for category in item.get("categories") or []:
                conn.execute(
                    "INSERT OR IGNORE INTO item_categories(item_id, category) VALUES (?,?)",
                    (item["id"], category),
                )
            conn.execute("DELETE FROM item_platforms WHERE item_id=?", (item["id"],))
            for platform in item.get("platforms") or []:
                conn.execute(
                    "INSERT OR IGNORE INTO item_platforms(item_id, platform) VALUES (?,?)",
                    (item["id"], platform),
                )
            conn.execute("DELETE FROM item_traits WHERE item_id=?", (item["id"],))
            for group, values in (item.get("traits") or {}).items():
                for value in values or []:
                    conn.execute(
                        "INSERT OR IGNORE INTO item_traits(item_id, group_name, value) "
                        "VALUES (?,?,?)",
                        (item["id"], group, value),
                    )
    return len(rows)


def existing_ids(conn: sqlite3.Connection, site: str) -> set[str]:
    return {
        row["id"]
        for row in conn.execute("SELECT id FROM items WHERE site=?", (site,))
    }


def max_published(conn: sqlite3.Connection, site: str) -> str | None:
    row = conn.execute(
        "SELECT MAX(published) AS m FROM items WHERE site=? AND published<>''",
        (site,),
    ).fetchone()
    return row["m"] if row and row["m"] else None


def count_items(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])


def _filters(filters: dict[str, Any] | None) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for key in (
        "site", "kind", "media", "category", "language", "region",
        "platform", "access", "duration", "role", "scene", "prop", "fav",
    ):
        value = (filters or {}).get(key)
        if not value:
            continue
        if isinstance(value, str):
            value = [value]
        value = [str(v) for v in value if str(v)]
        if value:
            out[key] = value
    return out


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _where(
    filters: dict[str, list[str]],
    q: str,
    *,
    exclude: str | None = None,
    use_fts: bool = False,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    if q:
        if use_fts:
            clauses.append("items_fts MATCH ?")
            params.append('"' + q.replace('"', '""') + '"')
        else:
            needle = f"%{_like_escape(q)}%"
            clauses.append(
                "(i.title LIKE ? ESCAPE '\\' OR i.author LIKE ? ESCAPE '\\' "
                "OR i.description LIKE ? ESCAPE '\\' OR i.raw_tags LIKE ? ESCAPE '\\')"
            )
            params.extend([needle, needle, needle, needle])

    def add_in(column: str, key: str, values: Sequence[str]) -> None:
        marks = ",".join("?" for _ in values)
        clauses.append(f"{column} IN ({marks})")
        params.extend(values)

    if filters.get("site") and exclude != "site":
        add_in("i.site", "site", filters["site"])
    if filters.get("kind") and exclude != "kind":
        add_in("i.kind", "kind", filters["kind"])
    if filters.get("media") and exclude != "media":
        add_in("i.media", "media", filters["media"])
    if filters.get("language") and exclude != "language":
        add_in("i.language", "language", filters["language"])
    if filters.get("region") and exclude != "region":
        add_in("i.region", "region", filters["region"])
    if filters.get("access") and exclude != "access":
        add_in("i.access", "access", filters["access"])
    if filters.get("category") and exclude != "category":
        marks = ",".join("?" for _ in filters["category"])
        clauses.append(
            "EXISTS (SELECT 1 FROM item_categories c "
            f"WHERE c.item_id=i.id AND c.category IN ({marks}))"
        )
        params.extend(filters["category"])
    if filters.get("platform") and exclude != "platform":
        marks = ",".join("?" for _ in filters["platform"])
        clauses.append(
            "EXISTS (SELECT 1 FROM item_platforms p "
            f"WHERE p.item_id=i.id AND p.platform IN ({marks}))"
        )
        params.extend(filters["platform"])
    for group_key, group_name in (("role", "role"), ("scene", "scene"), ("prop", "prop")):
        values = filters.get(group_key)
        if values and exclude != group_key:
            marks = ",".join("?" for _ in values)
            clauses.append(
                "EXISTS (SELECT 1 FROM item_traits tr "
                "WHERE tr.item_id=i.id AND tr.group_name=? "
                f"AND tr.value IN ({marks}))"
            )
            params.append(group_name)
            params.extend(values)
    if filters.get("duration") and exclude != "duration":
        duration_clauses = []
        for bucket in filters["duration"]:
            if bucket == "short":
                duration_clauses.append("(i.duration IS NOT NULL AND i.duration > 0 AND i.duration < 900)")
            elif bucket == "mid":
                duration_clauses.append("(i.duration >= 900 AND i.duration < 1800)")
            elif bucket == "long":
                duration_clauses.append("(i.duration >= 1800 AND i.duration < 3600)")
            elif bucket == "epic":
                duration_clauses.append("(i.duration >= 3600)")
        if duration_clauses:
            clauses.append("(" + " OR ".join(duration_clauses) + ")")
    if (filters.get("fav") if isinstance(filters, dict) else None):
        clauses.append("EXISTS (SELECT 1 FROM favorites fv WHERE fv.item_id=i.id)")

    return (" AND ".join(clauses) if clauses else "1=1"), params


def _facet_rows(
    conn: sqlite3.Connection,
    select_sql: str,
    filters: dict[str, list[str]],
    q: str,
    *,
    exclude: str,
    use_fts: bool,
) -> list[sqlite3.Row]:
    where, params = _where(filters, q, exclude=exclude, use_fts=use_fts)
    from_sql = (
        "items i JOIN items_fts ON items_fts.rowid=i.rowid"
        if use_fts
        else "items i"
    )
    sql = f"SELECT {select_sql} FROM {from_sql} WHERE {where} GROUP BY 1 ORDER BY 2 DESC"
    try:
        return list(conn.execute(sql, params))
    except sqlite3.OperationalError:
        return []


def query_items(
    conn: sqlite3.Connection,
    *,
    filters: dict[str, Any] | None = None,
    q: str = "",
    sort: str = "smart",
    page: int = 1,
    per_page: int = 48,
) -> dict[str, Any]:
    filters = _filters(filters)
    q = (q or "").strip()
    use_fts = len(q) >= 3
    from_sql = "items i"

    def make_count(fts: bool) -> tuple[str, list[Any]]:
        where, params = _where(filters, q, use_fts=fts)
        join = " JOIN items_fts ON items_fts.rowid=i.rowid" if fts else ""
        return f"SELECT COUNT(*) FROM items i{join} WHERE {where}", params

    count_sql, count_params = make_count(use_fts)
    total = int(conn.execute(count_sql, count_params).fetchone()[0])
    if total == 0 and use_fts:
        use_fts = False
        count_sql, count_params = make_count(False)
        total = int(conn.execute(count_sql, count_params).fetchone()[0])

    if use_fts:
        from_sql = "items i JOIN items_fts ON items_fts.rowid=i.rowid"

    where, params = _where(filters, q, use_fts=use_fts)
    if sort == "oldest":
        order = "CASE WHEN i.published IS NULL OR i.published='' THEN 1 ELSE 0 END, i.published ASC, i.native_order ASC"
    elif sort == "title":
        order = "i.title COLLATE NOCASE ASC"
    elif sort == "random":
        order = "RANDOM()"
    elif sort == "relevance" and use_fts:
        order = "bm25(items_fts), i.native_order DESC"
    elif sort == "smart" and q and use_fts:
        order = "bm25(items_fts), i.native_order DESC"
    else:
        order = "CASE WHEN i.published IS NULL OR i.published='' THEN 1 ELSE 0 END, i.published DESC, i.native_order DESC"

    page = max(1, int(page or 1))
    per_page = max(1, min(120, int(per_page or 48)))
    offset = (page - 1) * per_page
    sql = (
        "SELECT i.*, EXISTS(SELECT 1 FROM favorites fv WHERE fv.item_id=i.id) AS favorite "
        f"FROM {from_sql} WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?"
    )
    rows = list(conn.execute(sql, [*params, per_page, offset]))
    items = [_row_base(row) for row in rows]
    if items:
        ids = [item["id"] for item in items]
        marks = ",".join("?" for _ in ids)
        cat_map: dict[str, list[str]] = {i: [] for i in ids}
        for row in conn.execute(
            f"SELECT item_id, category FROM item_categories WHERE item_id IN ({marks})",
            ids,
        ):
            cat_map[row["item_id"]].append(row["category"])
        platform_map: dict[str, list[str]] = {i: [] for i in ids}
        for row in conn.execute(
            f"SELECT item_id, platform FROM item_platforms WHERE item_id IN ({marks})",
            ids,
        ):
            platform_map[row["item_id"]].append(row["platform"])
        trait_map: dict[str, dict[str, list[str]]] = {
            i: {"role": [], "scene": [], "prop": []} for i in ids
        }
        for row in conn.execute(
            f"SELECT item_id, group_name, value FROM item_traits "
            f"WHERE item_id IN ({marks})",
            ids,
        ):
            if row["group_name"] in trait_map[row["item_id"]]:
                trait_map[row["item_id"]][row["group_name"]].append(row["value"])
        for item in items:
            item["categories"] = sorted(
                cat_map.get(item["id"], []),
                key=lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else 99,
            )
            item["platforms"] = sorted(
                platform_map.get(item["id"], []),
                key=lambda p: PLATFORM_ORDER.index(p) if p in PLATFORM_ORDER else 99,
            )
            item["traits"] = trait_map.get(item["id"], {"role": [], "scene": [], "prop": []})

    facets = build_facets(conn, filters, q, total=total, use_fts=use_fts)
    return {
        "items": items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "has_more": offset + len(items) < total,
        "facets": facets,
        "query": q,
        "sort": sort,
    }


def _facet_list(rows: Iterable[sqlite3.Row], labels: dict[str, str] | None = None) -> list[dict]:
    out = []
    for row in rows:
        value = row[0]
        if value is None:
            continue
        out.append({
            "value": str(value),
            "label": (labels or {}).get(str(value), str(value)),
            "count": int(row[1]),
        })
    return out


def build_facets(
    conn: sqlite3.Connection,
    filters: dict[str, list[str]],
    q: str,
    *,
    total: int,
    use_fts: bool,
) -> dict[str, Any]:
    site_rows = _facet_rows(conn, "i.site, COUNT(DISTINCT i.id)", filters, q, exclude="site", use_fts=use_fts)
    site_counts = {row[0]: int(row[1]) for row in site_rows}
    sites = [
        {
            "value": key,
            "label": config.SITES[key]["name"],
            "count": site_counts.get(key, 0),
            "color": config.SITES[key]["color"],
        }
        for key in SITE_ORDER
    ]

    kind_rows = _facet_rows(conn, "i.kind, COUNT(DISTINCT i.id)", filters, q, exclude="kind", use_fts=use_fts)
    kind_counts = {row[0]: int(row[1]) for row in kind_rows}
    kinds = [{"value": "", "label": "全部", "count": kind_counts.get("work", 0) + kind_counts.get("author", 0)}]
    if kind_counts.get("work"):
        kinds.append({"value": "work", "label": "作品", "count": kind_counts["work"]})
    if kind_counts.get("author"):
        kinds.append({"value": "author", "label": "作者", "count": kind_counts["author"]})

    # Categories / platforms need a join, so query them explicitly.
    where, params = _where(filters, q, exclude="category", use_fts=use_fts)
    join = " JOIN items_fts ON items_fts.rowid=i.rowid" if use_fts else ""
    category_rows = list(conn.execute(
        f"SELECT c.category, COUNT(DISTINCT i.id) FROM items i{join} "
        f"JOIN item_categories c ON c.item_id=i.id WHERE {where} GROUP BY 1",
        params,
    ))
    category_map = {row[0]: int(row[1]) for row in category_rows}
    categories = [
        {"value": c, "label": c, "count": category_map.get(c, 0)}
        for c in CATEGORY_ORDER
        if category_map.get(c, 0) > 0 or c in filters.get("category", [])
    ]

    where, params = _where(filters, q, exclude="platform", use_fts=use_fts)
    platform_rows = list(conn.execute(
        f"SELECT p.platform, COUNT(DISTINCT i.id) FROM items i{join} "
        f"JOIN item_platforms p ON p.item_id=i.id WHERE {where} GROUP BY 1",
        params,
    ))
    platform_map = {row[0]: int(row[1]) for row in platform_rows}
    platforms = [
        {"value": p, "label": p, "count": platform_map.get(p, 0)}
        for p in PLATFORM_ORDER
        if platform_map.get(p, 0) > 0 or p in filters.get("platform", [])
    ]

    languages = _facet_list(
        _facet_rows(conn, "i.language, COUNT(DISTINCT i.id)", filters, q, exclude="language", use_fts=use_fts),
        LANGUAGE_LABELS,
    )
    regions = _facet_list(
        _facet_rows(conn, "i.region, COUNT(DISTINCT i.id)", filters, q, exclude="region", use_fts=use_fts),
        REGION_LABELS,
    )
    media = _facet_list(
        _facet_rows(conn, "i.media, COUNT(DISTINCT i.id)", filters, q, exclude="media", use_fts=use_fts),
        MEDIA_LABELS,
    )
    access = _facet_list(
        _facet_rows(conn, "i.access, COUNT(DISTINCT i.id)", filters, q, exclude="access", use_fts=use_fts),
        ACCESS_LABELS,
    )

    duration_facets = []
    for bucket in DURATION_LABELS_ORDER:
        bucket_filters = dict(filters)
        bucket_filters["duration"] = [bucket]
        where, params = _where(bucket_filters, q, use_fts=use_fts)
        count = int(conn.execute(
            f"SELECT COUNT(*) FROM items i{join} WHERE {where}", params
        ).fetchone()[0])
        if count or bucket in filters.get("duration", []):
            duration_facets.append({
                "value": bucket,
                "label": DURATION_LABELS[bucket],
                "count": count,
            })

    trait_facets: dict[str, list[dict]] = {}
    for facet_key, group_name in (("roles", "role"), ("scenes", "scene"), ("props", "prop")):
        where, params = _where(filters, q, exclude=group_name, use_fts=use_fts)
        join_trait = (
            " JOIN items_fts ON items_fts.rowid=i.rowid" if use_fts else ""
        )
        rows = list(conn.execute(
            f"SELECT tr.value, COUNT(DISTINCT i.id) FROM items i{join_trait} "
            f"JOIN item_traits tr ON tr.item_id=i.id "
            f"WHERE {where} AND tr.group_name=? GROUP BY 1 ORDER BY 2 DESC",
            [*params, group_name],
        ))
        selected = set(filters.get(group_name, []))
        trait_facets[facet_key] = [
            {"value": row[0], "label": row[0], "count": int(row[1])}
            for row in rows if row[1] > 0 or row[0] in selected
        ]

    favorites_count = int(conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0])
    return {
        "sites": sites,
        "kinds": kinds,
        "categories": categories,
        "platforms": platforms,
        "languages": languages,
        "regions": regions,
        "media": media,
        "access": access,
        "roles": trait_facets.get("roles", []),
        "scenes": trait_facets.get("scenes", []),
        "props": trait_facets.get("props", []),
        "durations": duration_facets,
        "favorites_count": favorites_count,
        "total": total,
    }


def get_item(conn: sqlite3.Connection, item_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT i.*, EXISTS(SELECT 1 FROM favorites fv WHERE fv.item_id=i.id) AS favorite "
        "FROM items i WHERE i.id=?",
        (item_id,),
    ).fetchone()
    if not row:
        return None
    item = _row_base(row)
    item["categories"] = [
        r[0] for r in conn.execute(
            "SELECT category FROM item_categories WHERE item_id=?", (item_id,)
        )
    ]
    item["platforms"] = [
        r[0] for r in conn.execute(
            "SELECT platform FROM item_platforms WHERE item_id=?", (item_id,)
        )
    ]
    traits = {"role": [], "scene": [], "prop": []}
    for row in conn.execute(
        "SELECT group_name, value FROM item_traits WHERE item_id=?", (item_id,)
    ):
        if row[0] in traits:
            traits[row[0]].append(row[1])
    item["traits"] = traits
    return item


def toggle_favorite(conn: sqlite3.Connection, item_id: str, value: bool | None = None) -> bool:
    exists = conn.execute("SELECT 1 FROM favorites WHERE item_id=?", (item_id,)).fetchone()
    if value is None:
        value = not bool(exists)
    with conn:
        if value:
            conn.execute(
                "INSERT INTO favorites(item_id, added_at) VALUES(?,?) "
                "ON CONFLICT(item_id) DO NOTHING",
                (item_id, utc_now()),
            )
        else:
            conn.execute("DELETE FROM favorites WHERE item_id=?", (item_id,))
    return value


def remove_asmronline_duplicates(conn: sqlite3.Connection) -> int:
    """Drop ASMR Online cards whose YouTube video is already indexed."""
    ids = [
        row[0] for row in conn.execute(
            "SELECT a.id FROM items a JOIN items y ON a.url=y.url "
            "WHERE a.site='asmronline' AND y.site='youtube'"
        )
    ]
    if not ids:
        return 0
    marks = ",".join("?" for _ in ids)
    with conn:
        for table in ("item_categories", "item_platforms", "item_traits"):
            conn.execute(f"DELETE FROM {table} WHERE item_id IN ({marks})", ids)
        conn.execute(f"DELETE FROM items WHERE id IN ({marks})", ids)
    return len(ids)


def random_item(
    conn: sqlite3.Connection,
    *,
    filters: dict[str, Any] | None = None,
    q: str = "",
) -> dict[str, Any] | None:
    result = query_items(
        conn, filters=filters, q=q, sort="random", page=1, per_page=1
    )
    return result["items"][0] if result["items"] else None
