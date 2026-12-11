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
