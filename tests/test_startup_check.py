from asmr_hub import crawl as crawl_mod
from asmr_hub.db import connect, init_db, upsert_items
from asmr_hub.taxonomy import as_item


def _item(id_, native=10, published="2026-01-02"):
    return as_item(
        item_id=id_, site="asmrla", kind="work", title="测试",
        url="https://asmrla.com/1.html", native_order=native,
        published=published,
    )


def test_wp_check_detects_newer_post(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    conn = connect(db)
    init_db(conn)
    upsert_items(conn, [_item("asmrla:w:10")])
    monkeypatch.setattr(
        crawl_mod, "get_json",
        lambda url: [{"id": 11, "date": "2026-01-03T00:00:00"}],
    )
    assert crawl_mod._check_wp_site(conn, "asmrla", "https://asmrla.com") is True
    monkeypatch.setattr(
        crawl_mod, "get_json",
        lambda url: [{"id": 10, "date": "2026-01-02T00:00:00"}],
    )
    assert crawl_mod._check_wp_site(conn, "asmrla", "https://asmrla.com") is False
    conn.close()


def test_incremental_crawl_skips_clean_sites(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    conn = connect(db)
    init_db(conn)
    upsert_items(conn, [_item("asmrla:w:10")])
    conn.close()

    calls = []
    monkeypatch.setattr(crawl_mod, "check_sites", lambda conn, sites: [])
    for name in list(crawl_mod.SOURCES):
        monkeypatch.setitem(
            crawl_mod.SOURCES, name,
            (lambda label: lambda *a, **k: calls.append(label))(name),
        )
    crawl_mod.crawl_all(db, full=False)
    assert calls == []

    conn = connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 1
        assert conn.execute("SELECT value FROM meta WHERE key='last_check'").fetchone()[0]
    finally:
        conn.close()


def test_incremental_crawl_only_touches_dirty_sites(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    conn = connect(db)
    init_db(conn)
    conn.close()

    calls = []
    monkeypatch.setattr(crawl_mod, "check_sites", lambda conn, sites: ["asmrla"])

    def fake_asmrla(conn, *, full, page_limit=None):
        calls.append("asmrla")
        upsert_items(conn, [_item("asmrla:w:99", native=99)])

    monkeypatch.setitem(crawl_mod.SOURCES, "asmrla", fake_asmrla)
    crawl_mod.crawl_all(db, full=False, sites=["asmrla", "youtube"])
    assert calls == ["asmrla"]
