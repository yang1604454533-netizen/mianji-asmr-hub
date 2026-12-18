import json
import shutil
import threading
import urllib.error
import urllib.parse
import urllib.request

from asmr_hub import config
from asmr_hub import server as server_mod


def get(base, path):
    with urllib.request.urlopen(base + path, timeout=15) as response:
        return response.status, json.load(response)


def post(base, path, payload, origin=None):
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    request = urllib.request.Request(
        base + path, data=data, headers=headers, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_api_smoke(tmp_path, monkeypatch):
    db = tmp_path / "asmr.db"
    shutil.copy2(config.seed_path(), db)
    monkeypatch.setattr(config, "db_path", lambda: db)

    opened = []
    monkeypatch.setattr(server_mod.webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)

    httpd, port = server_mod.create_server(0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        status, meta = get(base, "/api/meta")
        assert status == 200
        assert meta["version"] == config.VERSION
        assert meta["total"] == 61539
        assert len(meta["sites"]) == 15

        status, data = get(base, "/api/items?per_page=5")
        assert status == 200 and data["total"] == 61539
        assert data["facets"].get("roles")
        assert "ratings" not in data["facets"]

        status, data = get(base, "/api/items?per_page=5&q=" + urllib.parse.quote("李允儿"))
        assert data["total"] == 297

        status, data = get(base, "/api/items?per_page=5&site=bilibili&role=" + urllib.parse.quote("女仆"))
        assert status == 200
        assert data["total"] > 0
        assert all(item["site"] == "bilibili" for item in data["items"])

        status, data = get(base, "/api/items?per_page=5&site=sleepisland")
        assert data["total"] == 338
        assert all(item["media"] == "audio" for item in data["items"])

        status, data = get(base, "/api/items?per_page=5&site=youtube")
        assert data["total"] == 616

        for site_key, expected in (
            ("asmrone", 14000), ("asmrsp", 17947), ("niconico", 7000),
            ("asmr521", 4485), ("ufov8", 184), ("applepodcast", 161),
            ("bilibili", 4922),
        ):
            status, data = get(base, f"/api/items?per_page=1&site={site_key}")
            assert status == 200 and data["total"] == expected, site_key

        status, data = get(base, "/api/items?per_page=5&page=2")
        assert status == 200 and data["page"] == 2

        status, item = get(base, "/api/random?site=bilibili")
        assert status == 200 and item["item"]["site"] == "bilibili"

        status, fav = post(base, "/api/fav", {"id": "bilibili:w:BV11FkezbE2m", "value": True})
        assert status == 200 and fav["favorite"] is True
        status, fav2 = post(base, "/api/fav", {"id": "bilibili:w:BV11FkezbE2m", "value": False})
        assert status == 200 and fav2["favorite"] is False

        status, result = post(base, "/api/open", {"id": "bilibili:w:BV11FkezbE2m"})
        assert status == 200 and opened

        status, result = post(base, "/api/open-search", {"platform": "google", "q": "ASMR 掏耳"})
        assert status == 200
        assert "google.com" in opened[-1]

        status, result = post(base, "/api/open-search", {"platform": "unknown", "q": "ASMR"})
        assert status == 400

        status, result = post(
            base, "/api/fav", {"id": "bilibili:w:BV11FkezbE2m", "value": True},
            origin="http://evil.example",
        )
        assert status == 403

        try:
            get(base, "/api/discover")
            assert False, "discover removed"
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
