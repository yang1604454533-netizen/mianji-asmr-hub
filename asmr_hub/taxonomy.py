"""Normalisation rules: categories, platforms, language, duration, access."""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Iterable, Sequence

CATEGORY_ORDER = [
    "角色扮演",
    "耳部护理",
    "口腔音",
    "咀嚼音",
    "敲击",
    "刮擦",
    "水声",
    "轻语",
    "按摩SPA",
    "化妆护理",
    "视觉ASMR",
    "史莱姆",
    "白噪音",
    "触发词",
    "心跳",
    "哄睡",
    "真人出镜",
    "直播",
    "合集",
    "综合",
]

# Keywords are matched against title + description + tags.  Order is priority.
CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("角色扮演", (
        "角色扮演", "情景剧", "情景", "剧情", "小剧场", "女友", "男朋友", "女朋友",
        "姐姐", "妹妹", "女仆", "执事", "护士", "医生", "老师", "同学", "空乘",
        "理发店", "沙龙", "美容院", "便利店", "旅馆", "酒店", "诊所", "恋人",
        "妻子", "丈夫", "魅魔", "兽耳", "猫娘", "狐娘", "cosplay", "role play",
        "roleplay", "role-play", " girlfriend", "boyfriend",
        "シチュエーション", "ロールプレイ", "お姉さん", "お姉ちゃん", "彼女",
        "メイド", "ナース", "癒し", "サービス", "コスプレ", "実演",
    )),
    ("耳部护理", (
        "掏耳", "采耳", "耳搔", "舔耳", "耳舐", "耳かき", "耳舐め", "耳按摩",
        "耳朵", "耳部", "耳穴", "耳烛", "棉签", "鹅毛棒", "耳勺", "耳毛",
        "ear cleaning", "ear licking", "ear massage", "ear care", "ear exam",
        "ear cleaning", "ear pickup", "耳かき", "耳舐め", "耳掃除", "耳マッサージ",
        "耳元", "綿棒",
    )),
    ("口腔音", (
        "口腔音", "管麦", "口水", "唾液", "舌", "舔", "啵啵", "啵", "唇",
        "mouth sound", "mouth sounds", "亲吻", "kiss", "kisses", "licking",
        "舐め", "唾液", "リップ", "キス", "ちゅっ", "舌",
    )),
    ("咀嚼音", (
        "咀嚼", "吃东西", "吃播", "零食", "糖果", "软糖", "薯片", "黄瓜",
        "香蕉", "冰块", "eating", "chewing", "mukbang", "美食", "food",
        "咀嚼", "食べ", "もぐもぐ", "食事", "お菓子",
    )),
    ("敲击", (
        "敲击", "敲打", "点敲", "木鱼", "玻璃杯", "杯子", "键盘", "tapping",
        "tap", "敲", "指敲", "タッピング", "叩き",
    )),
    ("刮擦", (
        "刮擦", "摩擦", "刷子", "梳子", "指甲", "海绵", "麦克风", "刮",
        "scratching", "brushing", "brush", "梳", "スクラッチ", "ブラッシング",
        "爪", "ブラシ",
    )),
    ("水声", (
        "水声", "水流", "气泡", "雨声", "下雨", "洗澡", "洗头", "淋浴",
        "water", "liquid", "bubble", "rain", "shower", "水音", "泡", "雨",
        "シャワー", "お風呂",
    )),
    ("轻语", (
        "耳语", "轻语", "低语", "悄悄话", "呢喃", "细语", "whisper",
        "whispering", "soft spoken", "soft-spoken", "囁き", "ささやき",
    )),
    ("按摩SPA", (
        "按摩", "推拿", "spa", "精油", "乳液", "头部按摩", "肩颈", "揉",
        "massage", "oiling", "oil massage", "マッサージ", "オイル", "エステ",
        "リンパ",
    )),
    ("化妆护理", (
        "化妆", "美发", "理发", "剪发", "洗头", "美容", "护肤", "直板夹",
        "卷发", "梳头", "美甲", "修眉", "makeup", "skincare", "hair",
        "haircut", "hairdresser", "护理", "メイク", "美容", "ヘア",
        "シャンプー", "カット",
    )),
    ("视觉ASMR", (
        "视觉", "手势", "灯光", "4k", "高清", "画面", "visual", "手部",
        "眼神", "靠近镜头", "轻触镜头", "touching camera", "close up",
        "視覚", "ジェスチャー",
    )),
    ("史莱姆", ("史莱姆", "slime", "捏捏", "起泡胶", "スライム")),
    ("白噪音", (
        "白噪音", "白噪声", "环境音", "风扇", "篝火", "海浪", "森林",
        "white noise", "ambient", "noise", "ホワイトノイズ", "環境音", "雨音",
        "焚き火",
    )),
    ("触发词", (
        "触发词", "trigger word", "trigger words", "催眠", "暗示", "命令",
        "计数", "数数", "hypnosis", "トリガーワード", "催眠", "暗示",
    )),
    ("心跳", ("心跳", "heartbeat", "心脏", "脉搏", "心音", "鼓動")),
    ("哄睡", (
        "哄睡", "入睡", "失眠", "安眠", "睡觉", "睡眠", "sleep",
        "sleepy", "insomnia", "goodnight", "おやすみ", "添い寝", "睡眠",
        "不眠", "寝かしつけ",
    )),
    ("真人出镜", ("真人", "出镜", "露脸", "实写", "cos", "cosplay", "実写")),
    ("直播", ("直播", "live", "回放", "录播", "直播回放", "生放送", "ライブ")),
    ("合集", ("合集", "合辑", "完整版", "长时", "小时", "精选", "长篇", "全集", "長時間", "総集編", "まとめ")),
]

SOURCE_CATEGORY_MAP = {
    # 番茄助眠 triggers
    "mix-asmr": "综合",
    "mixed asmr": "综合",
    "role-play": "角色扮演",
    "role play": "角色扮演",
    "mouth-sounds": "口腔音",
    "mouth sounds": "口腔音",
    "ear-cleaning": "耳部护理",
    "ear cleaning": "耳部护理",
    "visual-asmr": "视觉ASMR",
    "visual asmr": "视觉ASMR",
    "scratching": "刮擦",
    "eating-sounds": "咀嚼音",
    "eating sounds": "咀嚼音",
    "massage": "按摩SPA",
    "liquid-sounds": "水声",
    "liquid sounds": "水声",
    "heartbeat": "心跳",
    "whispering": "轻语",
    "tapping": "敲击",
    "slime": "史莱姆",
    "trigger-words": "触发词",
    "trigger words": "触发词",
    "white-noise": "白噪音",
    "white noise": "白噪音",
    # 中文ASMR / 助眠啦 / 第一站 / 大全
    "中文asmr": None,
    "有真人类": "真人出镜",
    "有真人": "真人出镜",
    "真人": "真人出镜",
    "在线视频": None,
    "在线音频": None,
    "国内助眠": None,
    "国外助眠": None,
    "b站助眠": None,
    "vip下载": None,
    "vip在线": None,
    "vip可见": None,
    "vip补档": None,
    "助眠下载": None,
    "助眠在线": None,
    "圈内资讯": None,
    "其它": "综合",
    "其他": "综合",
    "免费分享": None,
    "仅限会员": None,
    "会员限定": None,
    "直播": "直播",
    "主播": "直播",
    "女性向": None,
    "宅男视频": None,
}

PLATFORM_ORDER = [
    "抖音", "快手", "B站", "斗鱼", "虎牙", "YouTube", "NICONICO",
    "猫耳FM", "荔枝FM", "YY", "熊猫TV", "微博", "X", "Fantia", "Fanbox",
    "Fanclub", "CI-EN", "Patreon", "DLsite", "其他",
]

PLATFORM_ALIASES = {
    "抖音": ("抖音", "douyin", "tiktok"),
    "快手": ("快手", "kuaishou"),
    "B站": ("b站", "bilibili", "哔哩哔哩", "哔哩"),
    "斗鱼": ("斗鱼", "douyu"),
    "虎牙": ("虎牙", "huya"),
    "YouTube": ("youtube", "油管", "ytb", "you tube"),
    "NICONICO": ("niconico", "nico", "ニコニコ"),
    "猫耳FM": ("猫耳fm", "猫耳", "missevan"),
    "荔枝FM": ("荔枝fm", "荔枝", "lizhi"),
    "YY": ("yy直播", "yy"),
    "熊猫TV": ("熊猫tv", "panda"),
    "微博": ("微博", "weibo"),
    "X": ("twitter", "推特", "x.com"),
    "Fantia": ("fantia",),
    "Fanbox": ("fanbox", "pixiv fanbox"),
    "Fanclub": ("fanclub", "ファンクラブ"),
    "CI-EN": ("ci-en", "cien"),
    "Patreon": ("patreon",),
    "DLsite": ("dlsite",),
}

MEMBER_MARKERS = (
    "vip", "会员", "仅限", "仅限会员", "fanclub", "fantia", "fanbox",
    "patreon", "nico限定", "有料", "付费", "卡密", "收费", "专属",
)
FREE_MARKERS = ("免费", "free", "公开")



# Conservative markers for the 18+ / adult tier.  These are only used to
# classify metadata so the app can offer an "常规内容 / 成人向" filter.
ADULT_WHITELIST = ("李允儿", "李允兒", "李允儿er", "yuner")

ADULT_MARKERS = (
    "r18", "r-18", "18禁", "18+", "成人向", "成人内容", "r指定",
    "エロ", "えっち", "エッチ", "おなにー", "オナニー", "おなさぽ", "オナサポ",
    "せっくす", "セックス", "ちんこ", "チンコ", "ちんぽ", "チンポ",
    "まんこ", "マンコ", "おまんこ", "ざーめん", "ザーメン", "精液",
    "ぱいずり", "パイズリ", "ふぇら", "フェラ", "てこき", "手コキ",
    "ディルド", "バイブ", "チ●", "チ○", "マ●", "マ○", "お●", "お○",
    "種付け", "孕ま", "膣", "アヘ", "喘", "あえぎ",
    "あなる", "アナル", "いかせ", "イカせ", "あくめ", "アクメ",
    "淫ら", "淫乱", "猥褻", "わいせつ", "裸体", "全裸", "半裸",
    "痴女", "痴漢", "寝取", "ntr", "調教", "緊縛", "縛り", "媚薬",
    "発情", "肉棒", "ペニス", "亀頭", "クリトリス", "乳首", "おっぱい",
    "巨乳", "爆乳", "中出し", "顔射", "潮吹き", "ぶっかけ", "孕ませ",
    "口交", "性交", "性爱", "做爱", "自慰", "手淫", "内射", "颜射",
    "射精", "肉棒", "阴茎", "阴道", "龟头", "阴蒂", "乳头", "巨乳",
    "爆乳", "乳交", "足交", "潮吹", "高潮", "淫荡", "淫乱", "骚货",
    "调教", "捆绑", "色情", "裸体", "全裸", "下体", "性器", "性欲",
    "发情", "媚药", "迷奸", "强暴", "轮奸", "援交", "卖淫", "嫖",
    "口爆", "吞精", "中出", "无套", "情趣内衣",
)

GENERIC_TAG_WORDS = {
    "中文asmr", "asmr", "主播", "up主", "vtuber", "声优", "cv", "女性向",
    "国内作者", "国外作者", "免费分享", "仅限会员", "会员限定", "有真人类",
    "有真人", "真人", "nico限定", "ni co限定", "其它", "其他", "站内",
    "活动福利", "卡密教程", "推荐", "b站", "fanbox", "fantia", "fanclub",
    "ci-en", "cien", "patreon", "dlsite", "youtube", "niconico", "抖音",
    "快手", "斗鱼", "虎牙", "猫耳fm", "荔枝fm", "yy", "熊猫tv", "微博",
    "twitter", "x", "同人音声", "在线音频", "在线视频", "舔耳", "口腔音",
    "耳部护理", "按摩", "轻语", "史莱姆", "哄睡", "助眠", "直播", "vip",
    "女声", "男声", "双人", "剧情", "角色扮演", "触发音", "白噪音",
}

_WS_RE = re.compile(r"\s+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af\u1100-\u11ff]")
_LATIN_RE = re.compile(r"[A-Za-z]{3,}")


def clean_text(value: str | None, limit: int | None = None) -> str:
    if not value:
        return ""
    value = html.unescape(_HTML_TAG_RE.sub(" ", value))
    value = value.replace("\u00a0", " ").replace("\u3000", " ")
    value = _WS_RE.sub(" ", value).strip()
    if limit and len(value) > limit:
        value = value[: limit - 1].rstrip() + "…"
    return value


def _haystack(title: str, description: str, tags: Sequence[str]) -> str:
    return " ".join((title or "", description or "", " ".join(tags or []))).lower()


def detect_categories(
    title: str,
    description: str = "",
    tags: Sequence[str] = (),
    source_categories: Sequence[str] = (),
    kind: str = "work",
) -> list[str]:
    text = _haystack(title, description, tags)
    found: list[str] = []

    # Source taxonomy first (it is curated and more reliable than guessing).
    for raw in source_categories:
        mapped = SOURCE_CATEGORY_MAP.get((raw or "").strip().lower())
        if mapped and mapped not in found:
            found.append(mapped)

    for label, words in CATEGORY_RULES:
        if label in found:
            continue
        if any(word.lower() in text for word in words):
            found.append(label)

    # "综合" is only a fallback, never alongside real categories.
    found = [c for c in found if c != "综合"]
    ordered = [c for c in CATEGORY_ORDER if c in found]
    if not ordered:
        ordered = ["综合"]

    # Keep the strongest few, but always keep "直播" for live authors.
    if len(ordered) > 5:
        keep = ordered[:5]
        for special in ("直播", "真人出镜"):
            if special in ordered and special not in keep:
                keep[-1] = special
        ordered = list(dict.fromkeys(keep))
    return ordered




# ---------------------------------------------------------------------------
# Fine-grained traits (roles / scenes / props).  These are intentionally
# separate from the broad "内容主题" categories, so a card can be filtered by
# both "角色扮演" and "女仆 / 美容院 / 棉签".
# ---------------------------------------------------------------------------

TRAIT_RULES: dict[str, list[tuple[str, tuple[str, ...]]]] = {
    "role": [
        ("女仆", ("女仆", "メイド", "maid")),
        ("护士", ("护士", "ナース", "看護師", "nurse")),
        ("医生", ("医生", "医者", "お医者", "医師", "doctor")),
        ("姐姐", ("姐姐", "お姉", "お姉さん", "お姉ちゃん", "姉", "oneesan")),
        ("哥哥", ("哥哥", "お兄", "お兄さん", "お兄ちゃん", "兄")),
        ("妹妹", ("妹妹", "妹", "imouto")),
        ("女友", ("女友", "女朋友", "彼女", "恋人", "girlfriend")),
        ("男友", ("男友", "男朋友", "彼氏", "boyfriend")),
        ("猫娘", ("猫娘", "猫耳", "猫メイド", "ねこみみ", "獣耳", "兽耳", "kemonomimi")),
        ("魅魔", ("魅魔", "サキュバス", "succubus", "淫魔")),
        ("空乘", ("空乘", "空姐", "客室乗務員", "フライトアテンダント", "機内サービス", "キャビンアテンダント")),
        ("老师", ("老师", "先生", "教師", "teacher", "講師")),
        ("学生", ("学生", "生徒", "同級生", "学妹", "学姐", "後輩")),
        ("理发师", ("理发师", "美容师", "美容師", "スタイリスト", "エステティシャン", "hairdresser")),
        ("按摩师", ("按摩师", "マッサージ師", "セラピスト", "エステ", "整体師")),
        ("店员", ("店员", "店員", "服务员", "受付", "コンビニ店員", "カフェ店員")),
        ("主播", ("主播", "配信者", "ライバー", "アイドル", "偶像", "vtuber", "ブイチューバー")),
        ("巫女", ("巫女", "みこ", "miko", "神社")),
        ("吸血鬼", ("吸血鬼", "ヴァンパイア", "vampire")),
        ("精灵", ("精灵", "エルフ", "elf")),
        ("人妻", ("人妻", "奥さん", "熟女", "未亡人")),
        ("警察", ("警察", "お巡りさん", "刑事", "探偵", "警官", "警官")),
        ("上司", ("上司", "部長", "社長", "教官", "軍人")),
        ("公主", ("公主", "お姫様", "姫", "王女", "貴族")),
        ("幽灵", ("幽霊", "お化け", "妖怪", "モンスター", "ghost")),
        ("机器人", ("ロボット", "アンドロイド", "サイボーグ", "robot", "android")),
        ("修女", ("シスター", "修道女", "尼僧", "修女")),
        ("舞娘", ("踊り子", "ダンサー", "舞娘", "踊り")),
        ("执事", ("执事", "執事", "butler")),
    ],
    "scene": [
        ("掏耳/采耳", ("掏耳", "采耳", "耳かき", "耳掻き", "耳掃除", "ear cleaning", "ear pick")),
        ("美容院/沙龙", ("美容院", "美容室", "エステ", "サロン", "美顔", "フェイシャル")),
        ("理发店", ("理发店", "床屋", "ヘアサロン", "カット", "散髪", "hair salon")),
        ("诊所/医院", ("诊所", "医院", "病院", "クリニック", "診察", "検診", "看護", "入院")),
        ("学校/教室", ("学校", "教室", "放課後", "授業", "生徒会", "school")),
        ("办公室/职场", ("办公室", "会社", "オフィス", "残業", "会議", "職場", "office")),
        ("居家/卧室", ("居家", "おうち", "自宅", "部屋", "ベッド", "寝室", "お家")),
        ("酒店/旅馆", ("酒店", "ホテル", "旅館", "民宿", "宿泊")),
        ("飞机/机舱", ("飞机", "機内", "フライト", "空港", "ビジネスクラス", "ファーストクラス")),
        ("列车/电车", ("列车", "電車", "新幹線", "夜行バス", "railway")),
        ("浴室/淋浴", ("浴室", "お風呂", "シャワー", "バスルーム", "泡風呂", "入浴")),
        ("厨房/餐厅", ("厨房", "キッチン", "料理", "レストラン", "食堂", "クッキング")),
        ("便利店", ("コンビニ", "便利店", "夜勤", "convenience store")),
        ("咖啡店", ("喫茶店", "カフェ", "コーヒー", "咖啡")),
        ("图书馆", ("図書館", "图书馆", "本屋", "書店")),
        ("露营/户外", ("キャンプ", "露营", "焚き火", "テント", "海辺", "砂浜")),
        ("雨天/夜晚", ("雨音", "雨の日", "梅雨", "深夜", "夜中", "真夜中", "雨")),
        ("节日/活动", ("ハロウィン", "クリスマス", "お正月", "バレンタイン", "圣诞", "万圣节", "节日")),
        ("温泉/桑拿", ("温泉", "銭湯", "サウナ", "スパ施設", "スパサロン")),
        ("健身房/瑜伽", ("ジム", "ヨガ", "健身房", "トレーニング", "yoga")),
        ("游戏/虚拟世界", ("ゲーム", "游戏", "バーチャル", "VR", "virtual")),
        ("魔法/异世界", ("魔法", "魔女", "異世界", "ファンタジー", "异世界")),
        ("审讯/囚禁", ("取り調べ", "尋問", "監禁", "囚", "审讯", "囚禁")),
        ("客服/接待", ("カスタマーサポート", "客服", "受付", "案内", "接待")),
        ("哄睡/陪睡", ("添い寝", "哄睡", "おやすみ", "寝かしつけ", "陪睡")),
    ],
    "prop": [
        ("鹅毛棒/羽毛", ("鹅毛", "鵞毛", "羽毛棒", "フェザー", "羽根", "feather")),
        ("棉签", ("棉签", "綿棒", "cotton swab", "q-tip")),
        ("耳勺/耳搔", ("耳勺", "耳搔", "耳かき", "耳掻き", "イヤースプーン", "ear pick")),
        ("梳子/发刷", ("梳子", "くし", "ヘアブラシ", "コーム", "comb")),
        ("刷子", ("刷子", "ブラシ", "歯ブラシ", "メイクブラシ", "brush")),
        ("指甲", ("指甲", "爪", "ネイル", "nail")),
        ("玻璃杯", ("玻璃杯", "グラス", "ガラス", "コップ", "glass")),
        ("木鱼/铃", ("木鱼", "木魚", "鈴", "铃", "ベル", "りん")),
        ("键盘", ("键盘", "キーボード", "タイピング", "keyboard")),
        ("麦克风/3Dio", ("麦克风", "マイク", "3Dio", "KU100", "バイノーラル", "binaural", "neumann")),
        ("史莱姆", ("史莱姆", "スライム", "slime")),
        ("水/冰块", ("水音", "お水", "水を", "水の", "氷", "冰块", "炭酸", "水滴", "水流")),
        ("纸张/书本", ("紙", "ペーパー", "ノート", "ページ", "书本", "纸", "paper")),
        ("塑料袋", ("塑料袋", "ビニール", "袋子", "plastic bag")),
        ("泡沫", ("泡立て", "泡沫", "フォーム", "泡", "bubble")),
        ("沙子/贝壳", ("砂浜", "砂", "貝殻", "贝壳", "ビーズ", "sand")),
        ("布料/毛巾", ("タオル", "毛巾", "シルク", "絹", "衣擦れ", "シーツ", "布地")),
        ("蜡烛", ("蝋燭", "蜡烛", "キャンドル", "candle")),
        ("硬币", ("コイン", "硬币", "お金", "coin")),
        ("餐具", ("食器", "皿", "スプーン", "フォーク", "カトラリー", "餐具", "盘子")),
        ("糖果/零食", ("飴", "グミ", "チョコ", "糖果", "软糖", "零食", "お菓子")),
        ("水果/蔬菜", ("バナナ", "きゅうり", "りんご", "スイカ", "果物", "フルーツ", "香蕉", "黄瓜", "水果")),
        ("化妆品", ("化粧品", "コスメ", "メイク", "口紅", "リップクリーム", "パウダー", "ファンデ", "マスカラ")),
        ("精油/乳液", ("オイル", "精油", "ローション", "乳液", "クリーム", "ジェル", "保湿")),
        ("吹风机", ("ドライヤー", "吹风机", "ヘアドライヤー")),
        ("医疗器械", ("聴診器", "注射器", "体温計", "包帯", "絆創膏", "医療", "聴診", "手术刀")),
    ],
}

TRAIT_LIMITS = {"role": 3, "scene": 3, "prop": 4}


def detect_traits(
    title: str,
    description: str = "",
    tags: Sequence[str] = (),
    source_categories: Sequence[str] = (),
    kind: str = "work",
) -> dict[str, list[str]]:
    text = f"{title or ''} {' '.join(tags or ())} {' '.join(source_categories or ())}".lower()
    if kind == "author" and description:
        text += " " + description.lower()
    out: dict[str, list[str]] = {}
    for group, rules in TRAIT_RULES.items():
        found: list[str] = []
        for label, words in rules:
            if any(word.lower() in text for word in words):
                found.append(label)
        out[group] = found[: TRAIT_LIMITS[group]]
    return out


def detect_platforms(text: str, tags: Sequence[str] = ()) -> list[str]:
    blob = " " + " ".join((text or "", " ".join(tags or []))).lower() + " "
    found: list[str] = []
    for platform in PLATFORM_ORDER:
        for alias in PLATFORM_ALIASES.get(platform, (platform.lower(),)):
            if alias in blob:
                found.append(platform)
                break
    return found


def primary_platform(platforms: Sequence[str]) -> str | None:
    for platform in PLATFORM_ORDER:
        if platform in platforms and platform != "其他":
            return platform
    return platforms[0] if platforms else None


def detect_language(title: str, description: str = "", region: str | None = None) -> str:
    text = f"{title} {description}"
    if _HANGUL_RE.search(text):
        return "ko"
    if _KANA_RE.search(text):
        return "ja"
    han = len(_HAN_RE.findall(text))
    latin = len(_LATIN_RE.findall(text))
    if han >= 2 and han >= latin:
        return "zh"
    if latin >= 2 and han == 0:
        return "en"
    if han:
        return "zh"
    if region == "cn":
        return "zh"
    if region == "overseas":
        return "en"
    return "other"


def detect_region(language: str, explicit: str | None = None) -> str:
    if explicit in ("cn", "overseas"):
        return explicit
    if language == "zh":
        return "cn"
    if language in ("ja", "ko", "en"):
        return "overseas"
    return "unknown"


def detect_access(
    source_categories: Sequence[str] = (),
    tags: Sequence[str] = (),
    site: str = "",
) -> str:
    blob = " ".join(list(source_categories) + list(tags)).lower()
    if any(marker in blob for marker in MEMBER_MARKERS):
        return "member"
    if any(marker in blob for marker in FREE_MARKERS):
        return "free"
    if site == "miasmr":
        return "free"
    return "unknown"


def detect_adult(
    title: str,
    tags: Sequence[str] = (),
    source_categories: Sequence[str] = (),
) -> bool:
    blob = " ".join((title or "", " ".join(tags or ()), " ".join(source_categories or ()))).lower()
    if any(name.lower() in blob for name in ADULT_WHITELIST):
        return False
    return any(marker in blob for marker in ADULT_MARKERS)


def parse_duration(title: str, seconds: int | None = None) -> int | None:
    if seconds and seconds > 0:
        return int(seconds)
    if not title:
        return None
    text = title.lower()
    m = re.search(r"(\d{1,2}):(\d{2}):(\d{2})", text)
    if m:
        h, mi, s = (int(x) for x in m.groups())
        return h * 3600 + mi * 60 + s
    m = re.search(r"(\d{1,3}):(\d{2})", text)
    if m:
        mi, s = (int(x) for x in m.groups())
        return mi * 60 + s
    m = re.search(r"(\d{1,2})\s*(?:hour|hours|小时)\s*(?:(\d{1,2})\s*(?:min|分钟|分))?", text)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2) or 0) * 60
    m = re.search(r"(\d{1,3})\s*(?:min|mins|minute|minutes)\b", text)
    if m:
        return int(m.group(1)) * 60
    m = re.search(r"(\d{1,3})\s*(?:分钟|分)", text)
    if m:
        return int(m.group(1)) * 60
    m = re.search(r"(\d{1,3})\s*(?:sec|secs|second|seconds|秒)\b", text)
    if m:
        return int(m.group(1))
    return None


def pick_author(title: str, tags: Iterable[str]) -> str | None:
    """Use a tag that also appears in the title as the author, e.g. [双葉いよ]."""
    if not title:
        return None
    lowered = title.lower()
    candidates = []
    for tag in tags or ():
        tag = (tag or "").strip().lstrip("#").strip()
        if len(tag) < 2 or tag.lower() in GENERIC_TAG_WORDS:
            continue
        if tag.lower() in lowered:
            candidates.append(tag)
            continue
        # Tags often include a romanised prefix (aki秋水) while the title only
        # uses the Chinese part (秋水).
        cjk = "".join(_HAN_RE.findall(tag))
        if len(cjk) >= 2 and cjk in title:
            candidates.append(tag)
    if not candidates:
        return None
    return max(candidates, key=len)


def parse_date(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    for fmt in (
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(value[:19], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
            timezone.utc
        ).strftime("%Y-%m-%d")
    except ValueError:
        return None


def as_item(
    *,
    item_id: str,
    site: str,
    kind: str,
    title: str,
    url: str,
    image: str | None = None,
    author: str | None = None,
    author_url: str | None = None,
    description: str = "",
    source_categories: Sequence[str] = (),
    tags: Sequence[str] = (),
    language: str | None = None,
    region: str | None = None,
    access: str | None = None,
    duration: int | None = None,
    published: str | None = None,
    native_order: int = 0,
    media: str | None = None,
) -> dict:
    title = clean_text(title)
    description = clean_text(description)
    tags = [clean_text(t) for t in tags if clean_text(t)]
    source_categories = [clean_text(c) for c in source_categories if clean_text(c)]
    language = language or detect_language(title, description, region)
    region = detect_region(language, region)
    access = access or detect_access(source_categories, tags, site)
    if kind == "author":
        platform_text = f"{title} {description}"
    else:
        platform_text = f"{title} {' '.join(source_categories)}"
    platforms = detect_platforms(platform_text, tags)
    categories = detect_categories(
        title, description, tags, source_categories, kind
    )
    whitelisted = any(
        name.lower() in f"{title} {author or ''} {' '.join(tags)} {' '.join(source_categories)}".lower()
        for name in ADULT_WHITELIST
    )
    adult = False if whitelisted else detect_adult(title, tags, source_categories)
    traits = detect_traits(title, description, tags, source_categories, kind)
    if not media:
        media = "author" if kind == "author" else "video"
    return {
        "id": item_id,
        "site": site,
        "kind": kind,
        "media": media,
        "title": title,
        "url": url,
        "image": image or "",
        "author": author or "",
        "author_url": author_url or "",
        "description": description,
        "categories": categories,
        "platforms": platforms,
        "tags": tags,
        "language": language,
        "region": region,
        "access": access,
        "duration": duration,
        "published": published or "",
        "native_order": int(native_order or 0),
        "source_categories": source_categories,
        "adult": adult,
        "traits": traits,
    }
