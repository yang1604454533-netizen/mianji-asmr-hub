import tempfile
from pathlib import Path

from asmr_hub.db import (
    connect,
    init_db,
    query_items,
    toggle_favorite,
    upsert_items,
)
from asmr_hub.taxonomy import as_item


def make_item(id_, title, site="asmrla", kind="work", **kwargs):
    return as_item(
        item_id=id_,
        site=site,
        kind=kind,
        title=title,
        url="https://asmrla.com/1.html",
        description=kwargs.get("description", ""),
        source_categories=kwargs.get("source_categories", []),
        tags=kwargs.get("tags", []),
        duration=kwargs.get("duration"),
        published=kwargs.get("published", "2026-12-01"),
        native_order=kwargs.get("native_order", 1),
    )


def test_query_filters_and_search():
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "test.db"
        conn = connect(db)
        init_db(conn)
        upsert_items(conn, [
            make_item("asmrla:w:1", "深夜掏耳 49min", duration=2940,
                      source_categories=["在线音频"], tags=["舔耳"]),
            make_item("asmrla:w:2", "口腔音 角色扮演 20min", duration=1200,
                      source_categories=["在线视频"], tags=["口腔音"]),
            make_item("asmr1:a:3", "小耳朵助眠", site="asmr1", kind="author",
                      description="B站助眠主播"),
            make_item("asmrla:w:4", "女仆咖啡厅的护士姐姐用棉签掏耳 R18", duration=1500),
        ])

        result = query_items(conn, q="深夜", page=1, per_page=10)
        assert result["total"] == 1
        assert result["items"][0]["id"] == "asmrla:w:1"
        assert result["items"][0]["duration"] == 2940

        result = query_items(conn, q="口腔音", page=1, per_page=10)
        assert result["total"] == 1
        assert "口腔音" in result["items"][0]["categories"]

        result = query_items(conn, filters={"kind": ["author"]})
        assert result["total"] == 1
        assert result["items"][0]["id"] == "asmr1:a:3"

        # Adult items are now included; no hidden tier.
        result = query_items(conn, filters={"role": ["女仆"]})
        assert result["total"] == 1
        result = query_items(conn, q="R18")
        assert result["total"] == 1
        assert "roles" in result["facets"] and "props" in result["facets"]

        result = query_items(conn, filters={"duration": ["short"]})
        assert result["total"] == 0

        favorite = toggle_favorite(conn, "asmrla:w:1", True)
        assert favorite is True
        result = query_items(conn, filters={"fav": ["1"]})
        assert result["total"] == 1

        conn.close()
