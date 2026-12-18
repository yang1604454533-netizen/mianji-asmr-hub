from bs4 import BeautifulSoup

from asmr_hub.crawl import _bilibili_item, _sleep_island_item, _youtube_item


def test_bilibili_adult_whitelist():
    entry = {
        "bvid": "BV1test",
        "title": "【ASMR】李允儿的成人向耳舐め",
        "author": "李允儿er的助眠小窝",
        "mid": 27338152,
        "pic": "//i0.hdslb.com/a.jpg",
        "pubdate": 1765000000,
        "duration": "20:15",
        "tag": "asmr,助眠",
        "description": "测试",
    }
    item = _bilibili_item(entry)
    assert item is not None
    assert item["adult"] is False
    assert item["site"] == "bilibili"
    assert item["platforms"] == ["B站"]


def test_bilibili_adult_other_creator_is_kept():
    entry = {
        "bvid": "BV2test",
        "title": "R18 口腔音",
        "author": "别的作者",
        "mid": 1,
        "pic": "//i0.hdslb.com/b.jpg",
        "pubdate": 1765000000,
        "duration": "10:00",
        "tag": "asmr",
    }
    item = _bilibili_item(entry)
    assert item is not None
    assert item["adult"] is True


def test_youtube_item_shape():
    video = {
        "videoId": "abc123",
        "title": {"runs": [{"text": "ASMR Ear Cleaning"}]},
        "thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/vi/abc123/hq720.jpg"}]},
        "publishedTimeText": {"simpleText": "2 days ago"},
        "lengthText": {"simpleText": "1:02:03"},
        "longBylineText": {"runs": [{"text": "Test ASMR", "navigationEndpoint": {"browseEndpoint": {"canonicalBaseUrl": "/@test"}}}]},
        "descriptionSnippet": {"runs": [{"text": "ear cleaning"}]},
    }
    item = _youtube_item(video, "ASMR")
    assert item is not None
    assert item["site"] == "youtube"
    assert item["url"].endswith("abc123")
    assert item["duration"] == 3723
    assert item["platforms"] == ["YouTube"]


def test_sleep_island_button():
    button = BeautifulSoup(
        '<button class="ep-play" data-title="ASMR Deep Sleep" '
        'data-preview-src="https://traffic.megaphone.fm/a.mp3?x=1" '
        'data-cover="https://is1-ssl.mzstatic.com/a.jpg"></button>',
        "lxml",
    ).button
    item = _sleep_island_item(button)
    assert item is not None
    assert item["site"] == "sleepisland"
    assert item["media"] == "audio"
    assert item["url"] == "https://traffic.megaphone.fm/a.mp3"


def test_asmrdy_card_and_item():
    from asmr_hub.crawl import _asmrdy_items

    html = """
    <ul>
      <li>
        <a class="auto" href="https://www.asmrdy.com/v_play/bXZfNDk4NzYtbm1fMQ==.html"
           title="要抱好顶 ASMR 紫色睡衣亲亲jiojio特写">
          <img data-original="https://oss.zklhy.com/wp-content/uploads/2026/12/a.jpg" src="blank.gif"/>
        </a>
        <div class="duration"><span class="qr">00:03:15</span></div>
        <a class="authorcss" href="https://www.asmrdy.com/要抱好顶"><p class="inzhuy left-1">要抱好顶</p><p class="inzhuy right-1">2天前</p></a>
      </li>
    </ul>
    """
    items = _asmrdy_items(html, "中国ASMR", "cn")
    assert len(items) == 1
    item = items[0]
    assert item["id"] == "asmrsp:w:49876"
    assert item["site"] == "asmrsp"
    assert item["title"] == "要抱好顶 ASMR 紫色睡衣亲亲jiojio特写"
    assert item["author"] == "要抱好顶"
    assert item["author_url"] == "https://www.asmrdy.com/要抱好顶"
    assert item["image"].startswith("https://oss.zklhy.com/")
    assert item["duration"] == 195
    assert item["published"]
    assert item["region"] == "cn"
    assert item["native_order"] == 49876


def test_asmrone_item_shape():
    from asmr_hub.crawl import _asmrone_item

    work = {
        "id": 1683351,
        "title": "【简体中文版】ASMR 助眠故事",
        "release": "2026-10-02",
        "duration": 2717,
        "name": "原初の白",
        "circle": {"id": 1005704, "name": "原初の白【特典全部更新】"},
        "tags": [
            {"name": "Fantasy", "i18n": {"zh-cn": {"name": "奇幻"}}},
            {"name": "ASMR"},
        ],
        "vas": [{"id": "x", "name": "雲八はち"}],
        "mainCoverUrl": "https://api.asmr.one/api/cover/1683351.jpg?type=main",
    }
    item = _asmrone_item(work)
    assert item is not None
    assert item["site"] == "asmrone"
    assert item["media"] == "audio"
    assert item["url"] == "https://asmr.one/works/1683351"
    assert item["author"] == "原初の白【特典全部更新】"
    assert item["author_url"] == "https://asmr.one/circles/1005704"
    assert item["duration"] == 2717
    assert item["published"] == "2026-10-02"
    assert "奇幻" in item["tags"] and "雲八はち" in item["tags"]
    assert item["native_order"] == 1683351


def test_niconico_item_shape():
    from asmr_hub.crawl import _niconico_item

    entry = {
        "contentId": "sm47176041",
        "title": "【睡眠用】ASMR ささやき",
        "tags": "睡眠導入 VOICEVOX ASMR 九州そら",
        "thumbnailUrl": "https://nicovideo.cdn.nimg.jp/thumbnails/47176041/a",
        "lengthSeconds": 938,
        "startTime": "2026-12-17T23:00:00+09:00",
        "genre": "エンターテイメント",
    }
    item = _niconico_item(entry)
    assert item is not None
    assert item["site"] == "niconico"
    assert item["media"] == "video"
    assert item["url"] == "https://www.nicovideo.jp/watch/sm47176041"
    assert item["duration"] == 938
    assert item["published"] == "2026-12-17"
    assert "ASMR" in item["tags"]
    assert item["language"] == "ja"
    assert item["region"] == "overseas"
    assert item["native_order"] == 47176041


def test_apple_podcast_item_shape():
    from asmr_hub.crawl import _apple_podcast_item

    entry = {
        "collectionId": 1825489182,
        "collectionName": "ASMR Rebecca",
        "artistName": "ASMR Rebecca",
        "trackViewUrl": "https://podcasts.apple.com/us/podcast/id1825489182",
        "artworkUrl600": "https://is1-ssl.mzstatic.com/image/thumb/a.jpg/600x600bb.jpg",
        "genres": ["Leisure", "Podcasts"],
        "releaseDate": "2026-12-12T08:00:00Z",
    }
    item = _apple_podcast_item(entry)
    assert item is not None
    assert item["site"] == "applepodcast"
    assert item["media"] == "audio"
    assert item["url"].startswith("https://podcasts.apple.com/")
    assert item["author"] == "ASMR Rebecca"
    assert item["published"] == "2026-12-12"
    assert item["access"] == "free"
    assert item["native_order"] == 1825489182
