from pathlib import Path

from asmr_hub import config
from asmr_hub.db import connect, init_db, set_meta, upsert_items
from asmr_hub.main import ensure_database
from asmr_hub.taxonomy import as_item


def item(id_, title):
    return as_item(
        item_id=id_, site="asmrla", kind="work", title=title,
        url=f"https://asmrla.com/{id_}.html", description="",
        published="2026-01-01", native_order=1,
    )


def test_old_database_is_upgraded_and_favorites_survive(tmp_path, monkeypatch):
    old = tmp_path / "asmr.db"
    seed = tmp_path / "seed.db"

    conn = connect(old)
    init_db(conn)
    upsert_items(conn, [item("asmrla:w:old", "旧数据")])
    conn.execute("INSERT INTO favorites(item_id, added_at) VALUES(?,?)", ("asmrla:w:old", "2026-01-01"))
    set_meta(conn, "dataset_version", "old")
    conn.commit()
    conn.close()

    conn = connect(seed)
    init_db(conn)
    upsert_items(conn, [
        item("asmrla:w:old", "旧数据"),
        item("asmrla:w:new1", "新数据一"),
        item("asmrla:w:new2", "新数据二"),
    ])
    set_meta(conn, "dataset_version", "new")
    conn.commit()
    conn.close()

    monkeypatch.setattr(config, "db_path", lambda: old)
    monkeypatch.setattr(config, "seed_path", lambda: seed)
    ensure_database()

    conn = connect(old)
    try:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3
        assert conn.execute("SELECT value FROM meta WHERE key='dataset_version'").fetchone()[0] == "new"
        assert conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM items_fts").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM items WHERE title='新数据二'").fetchone()[0] == 1
    finally:
        conn.close()
