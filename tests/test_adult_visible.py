import json
import shutil
import threading
import urllib.parse
import urllib.request

from asmr_hub import config
from asmr_hub import server as server_mod


def get(base, path):
    with urllib.request.urlopen(base + path, timeout=20) as response:
        return response.status, json.load(response)


def test_adult_items_are_visible_everywhere(tmp_path, monkeypatch):
    db = tmp_path / "asmr.db"
    shutil.copy2(config.seed_path(), db)
    monkeypatch.setattr(config, "db_path", lambda: db)

    httpd, port = server_mod.create_server(0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        status, meta = get(base, "/api/meta")
        assert status == 200
        assert meta["total"] == 17265

        status, data = get(base, "/api/items?per_page=5&q=R18")
        assert status == 200
        assert data["total"] >= 247
        assert len(data["items"]) == 5
        assert all(item["adult"] for item in data["items"])

        status, page = get(base, "/api/items?per_page=120&site=asmrzm2")
        assert status == 200
        assert page["total"] == 6071
        assert any(item["adult"] for item in page["items"])

        status, single = get(
            base, "/api/items?per_page=1&site=asmrzm2&q=" + urllib.parse.quote("巨乳")
        )
        assert status == 200
        assert single["total"] >= 1
        assert single["items"] and single["items"][0]["adult"] is True
        assert single["facets"]["total"] == single["total"]

        status, data = get(base, "/api/random?site=asmrzm2&q=R18")
        assert status == 200
        assert data["item"] is not None
    finally:
        httpd.shutdown()
        httpd.server_close()
