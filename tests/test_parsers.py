import json
from pathlib import Path

from bs4 import BeautifulSoup

from asmr_hub.crawl import (
    parse_author_card,
    parse_miasmr_cards,
    wp_post_to_item,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_asmrdq_card():
    soup = BeautifulSoup((FIXTURES / "asmrdq_list.html").read_text(encoding="utf-8"), "lxml")
    card = soup.select_one(".list-item")
    item = parse_author_card(card, "asmrdq", "cn", "https://asmrdq.com")
    assert item
    assert item["title"]
    assert item["id"] > 0
    assert item["image"].startswith("https://")


def test_asmr1_card():
    soup = BeautifulSoup((FIXTURES / "asmr1_list.html").read_text(encoding="utf-8"), "lxml")
    card = soup.select_one(".list-item")
    item = parse_author_card(card, "asmr1", "cn", "https://asmr1.com")
    assert item
    assert item["title"]
    assert item["description"]


def test_miasmr_trigger_cards():
    html = (FIXTURES / "miasmr_trigger.html").read_text(encoding="utf-8")
    items = parse_miasmr_cards(html, "耳朵清洁")
    assert len(items) >= 7
    first = items[0]
    assert first["site"] == "miasmr"
    assert first["duration"]
    assert first["image"].startswith("https://")
    assert "耳部护理" in first["categories"] or "综合" in first["categories"]


def test_wp_post_conversion():
    posts = json.loads((FIXTURES / "asmrla_posts.json").read_text(encoding="utf-8"))
    item = wp_post_to_item(
        posts[0], site="asmrla", kind="work", region="cn",
        cat_map={}, tag_map={}, media="audio",
    )
    assert item["id"].startswith("asmrla:w:")
    assert item["title"]
    assert item["image"].startswith("https://")
    assert item["duration"] in (None, 0) or item["duration"] > 0
