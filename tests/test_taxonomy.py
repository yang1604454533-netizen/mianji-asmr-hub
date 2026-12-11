from asmr_hub.taxonomy import (
    as_item,
    detect_access,
    detect_adult,
    detect_categories,
    detect_language,
    detect_traits,
    parse_duration,
    pick_author,
)


def test_duration_formats():
    assert parse_duration("49min") == 49 * 60
    assert parse_duration("60分钟哄睡") == 3600
    assert parse_duration("1小时30分") == 5400
    assert parse_duration("48:22") == 48 * 60 + 22
    assert parse_duration("01:02:03") == 3723
    assert parse_duration("没有时长") is None


def test_category_detection_chinese_and_japanese():
    cats = detect_categories("夜间耳朵寄存处｜掏耳·敲击·捂耳·乳液按摩")
    assert "耳部护理" in cats and "敲击" in cats and "按摩SPA" in cats
    cats = detect_categories("NICO限定[双葉いよ] 猫メイドの耳舐め ASMR")
    assert "角色扮演" in cats
    assert "耳部护理" in cats


def test_language_detection():
    assert detect_language("中文助眠掏耳") == "zh"
    assert detect_language("ASMR 耳かき 囁き") == "ja"
    assert detect_language("ASMR 뮤희 속삭임") == "ko"
    assert detect_language("ASMR ear cleaning no talking") == "en"


def test_author_from_tag_or_bracket():
    assert pick_author("秋水26.10月提督 60分钟哄睡", ["aki秋水", "在线音频"]) == "aki秋水"
    item = as_item(
        item_id="miasmr:w:1",
        site="miasmr",
        kind="work",
        title="[ASMR Bakery] 缓慢掏耳",
        url="https://miasmr.com/zh/video/1",
        author="ASMR Bakery",
    )
    assert item["categories"]
    assert item["language"] == "zh"


def test_traits_and_adult_filter():
    traits = detect_traits(
        "女仆咖啡厅的护士姐姐，用棉签和鹅毛棒给你掏耳",
        kind="work",
    )
    assert "女仆" in traits["role"]
    assert "护士" in traits["role"]
    assert "咖啡店" in traits["scene"] or "美容院/沙龙" in traits["scene"]
    assert "棉签" in traits["prop"]
    assert "鹅毛棒/羽毛" in traits["prop"]

    assert detect_adult("R18 耳舐め ASMR") is True
    assert detect_adult("安静掏耳助眠") is False


def test_access():
    assert detect_access(["免费分享"], []) == "free"
    assert detect_access(["仅限会员"], []) == "member"
    assert detect_access([], [], "miasmr") == "free"
