"""
Lyric styles / rhyme modes / few-shot examples.

Split out of lyric_engine to keep prompt definitions in one focused module.
"""
from __future__ import annotations

from typing import Dict, Optional

STYLE_LABELS: Dict[str, str] = {
    "douyin_sad": "抖音伤感",
    "rap": "中文说唱",
    "emo_pop": "Emo流行",
    "pop": "流行",
    "heartbreak": "失恋",
    "folk": "民谣",
    "jay_chou": "周杰伦式",
    "modern": "现代诗",
    "classical": "古典诗",
    "imagist": "意象派",
    "diary": "日记体",
}

STYLE_GUIDE: Dict[str, str] = {
    "douyin_sad": "短句口语、副歌极简洗脑、情绪在 Hook 爆发，像短视频热歌",
    "rap": "节奏密集、双押/尾韵、有态度和反击感，主歌可以叙事",
    "emo_pop": "情绪外露、自嘲或崩溃感、直给不绕弯",
    "pop": "旋律感强、画面温柔、副歌好唱",
    "heartbreak": "克制隐忍、用具体细节写遗憾，不喊口号",
    "folk": "叙事民谣、白描、有时间地点和物件，像讲故事",
    "jay_chou": "意象跳跃、含蓄留白、有一点古典气质",
    "modern": "现代诗：自由分行、意象新鲜、留白、不押韵",
    "classical": "古典诗：凝练、有古意但不堆砌辞藻",
    "imagist": "意象派：用具体的物和动作呈现，不解释情绪",
    "diary": "日记体：第一人称、日常片段、结尾有一句回望",
}

SECTION_ALIASES: Dict[str, str] = {
    "intro": "intro", "开场": "intro", "前奏": "intro",
    "verse": "verse", "主歌": "verse", "verse1": "verse", "verse2": "verse",
    "pre_hook": "pre_hook", "pre-hook": "pre_hook", "prehook": "pre_hook", "预副歌": "pre_hook", "前hook": "pre_hook",
    "chorus": "chorus", "hook": "chorus", "副歌": "chorus",
    "bridge": "bridge", "桥段": "bridge",
    "outro": "outro", "结尾": "outro", "尾声": "outro",
}

SECTION_LABELS: Dict[str, str] = {
    "intro": "开场",
    "verse": "主歌",
    "pre_hook": "预副歌",
    "chorus": "副歌",
    "bridge": "桥段",
    "outro": "结尾",
}

# 老版本高频出现、但没有信息量的 AI 套话意象
BANNED_CLICHES = [
    "雨打湿空荡的站台", "烟灰缸堆满了烟头", "原来快乐会过期",
    "泪湿了眼眶", "心碎成一地", "回忆像潮水", "时间会治愈一切",
]

DEFAULT_STRUCTURE = ["intro", "verse", "pre_hook", "chorus", "verse", "chorus", "outro"]
POEM_STRUCTURE = ["verse", "verse", "chorus", "verse", "outro"]

# 每个风格的押韵模式：even(偶数行) / all(句句押) / aabb / abab / free
RHYME_MODES: Dict[str, str] = {
    "douyin_sad": "even",
    "rap": "all",
    "emo_pop": "even",
    "pop": "even",
    "heartbreak": "even",
    "folk": "even",
    "jay_chou": "even",
    "classical": "aabb",
    "modern": "free",
    "imagist": "free",
    "diary": "free",
}

RHYME_MODE_LABELS: Dict[str, str] = {
    "even": "偶数行押韵",
    "all": "句句押韵（并尽量双押）",
    "aabb": "相邻两行互押（AABB）",
    "abab": "隔行交叉押韵（ABAB）",
    "free": "自由押韵",
}


def resolve_rhyme_mode(style: Optional[str], mode: str = "lyrics") -> str:
    """根据风格 + 模式决定押韵方式。"""
    if mode == "poem":
        return "free"
    return RHYME_MODES.get(style or "", "even")

# ==================== Few-shot ====================

FEWSHOT_LYRIC = """【聊天素材】
【聊天素材】共 12 条消息，说话人：阿诚 / 小雨
高频词：咖啡店、白裙子、樱花、拉钩、礼物
最后一条消息：「下周一起去看樱花吧，不许反悔」
值得写进歌词的原话/金句：
  - 「你当时穿了一条白裙子」
  - 「拉钩上吊一百年不许变」
  - 「下周一起去看樱花吧，不许反悔」

【输出】
{
  "title": "樱花与白裙",
  "style": "douyin_sad",
  "bpm": 92,
  "emotion": "warmth",
  "sections": [
    {"type": "intro", "lines": ["咖啡店 靠窗的座位", "你穿着白裙 低下头笑"]},
    {"type": "verse", "lines": ["你说我紧张得 话都说不清", "我只好把喜欢 藏进那杯拿铁", "拉钩上吊 一百年不许变", "你说这是 我们说好的永远"]},
    {"type": "pre_hook", "lines": ["可后来 消息停在了那天"]},
    {"type": "chorus", "lines": ["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"]},
    {"type": "verse", "lines": ["相册翻到 那一页樱花", "我们说好 要一起看日出", "现在只剩 聊天框里的话", "一句一句 都成了昨天"]},
    {"type": "chorus", "lines": ["樱花开了 你没来", "白裙子 还停在脑海", "说好的 永远都在", "怎么就散成尘埃"]},
    {"type": "outro", "lines": ["下次樱花 开的时候", "就当我 替你去了吧"]}
  ]
}
"""

FEWSHOT_POEM = """【聊天素材】
【聊天素材】共 8 条消息，说话人：老周 / 阿宁
高频词：站台、行李箱、雨
最后一条消息：「车要开了」

【输出】
{
  "title": "站台",
  "style": "modern",
  "bpm": 0,
  "emotion": "sadness",
  "sections": [
    {"type": "verse", "lines": ["雨落在站台的边缘", "行李箱的轮子停住", "你把伞递给我", "自己却站在雨里"]},
    {"type": "verse", "lines": ["广播念着陌生的地名", "我数着屏幕上的数字", "车要开了", "你只说了一句路上小心"]},
    {"type": "chorus", "lines": ["有些告别没有回头", "像雨落进水里", "没有声音"]},
    {"type": "verse", "lines": ["后来我学会看天气", "也学会给伞留一个位置"]},
    {"type": "outro", "lines": ["站台很长", "雨一直没有停"]}
  ]
}
"""

FEWSHOT_RAP = """【聊天素材】
【聊天素材】共 10 条消息，说话人：阿哲 / 小凯
高频词：出租屋、泡面、合同、加班、房租
最后一条消息：「这个月又交不起房租了」
值得写进歌词的原话/金句：
  - 「别总想着钱，先想想怎么活」
  - 「这个月又交不起房租了」

【输出】
{
  "title": "出租屋的月亮",
  "style": "rap",
  "bpm": 138,
  "emotion": "hope",
  "story": {"relationship": "朋友", "turning_point": "签了合同才发现被坑", "ending": "咬牙熬过今晚"},
  "sections": [
    {"type": "verse", "lines": ["出租屋的灯 亮到凌晨三点半", "泡面泡软 我的脾气和晚饭", "合同签完 才发现是坑我半年", "他们说熬过今晚 明天就会变"]},
    {"type": "pre_hook", "lines": ["可明天 从来不会自己来"]},
    {"type": "chorus", "lines": ["出租屋的月亮 照着我这摊", "口袋比脸干净 心气却没断", "别人怎么看我 我懒得去管", "熬过今晚 明天就得算"]},
    {"type": "verse", "lines": ["老板说年轻人 别总想着钱", "我笑着点头 把委屈咽进泡面", "房租催了三遍 我把头抬起来", "这不叫认命 这叫先活着再翻盘"]},
    {"type": "chorus", "lines": ["出租屋的月亮 照着我这摊", "口袋比脸干净 心气却没断", "别人怎么看我 我懒得去管", "熬过今晚 明天就得算"]},
    {"type": "outro", "lines": ["灯关了 月亮还亮着", "明天 我自己来"]}
  ]
}
"""

FEWSHOT_FOLK = """【聊天素材】
【聊天素材】共 9 条消息，说话人：阿远 / 母亲
高频词：老屋、车站、行李箱、毛衣、电话
最后一条消息：「回去吧，车上别睡过头」
值得写进歌词的原话/金句：
  - 「毛衣带上，北方冷」
  - 「回去吧，车上别睡过头」

【输出】
{
  "title": "行李箱里的毛衣",
  "style": "folk",
  "bpm": 84,
  "emotion": "warmth",
  "story": {"relationship": "家人", "turning_point": "车站告别", "ending": "回程路上的牵挂"},
  "sections": [
    {"type": "intro", "lines": ["老屋的灯 还亮在村口", "车站的风 吹乱了衣袖"]},
    {"type": "verse", "lines": ["你往行李箱 塞了一件毛衣", "说北方冷 别冻着自己", "我嫌它太厚 你却没再提", "转身的时候 你偷偷擦了眼睛"]},
    {"type": "pre_hook", "lines": ["车开的时候 你还在挥手"]},
    {"type": "chorus", "lines": ["行李箱里的毛衣 还带着你的气息", "电话那头的你 总说家里都好别惦记", "我把想说的话 全写进这条短信里", "等我回来的时候 换我陪你"]},
    {"type": "verse", "lines": ["异乡的夜里 我第一次想家", "拨通电话 却只说一句还好啊", "你说天冷记得加衣 别太晚回家", "我嗯了一声 眼泪却掉在电话卡"]},
    {"type": "chorus", "lines": ["行李箱里的毛衣 还带着你的气息", "电话那头的你 总说家里都好别惦记", "我把想说的话 全写进这条短信里", "等我回来的时候 换我陪你"]},
    {"type": "outro", "lines": ["车窗外 田埂向后退去", "我知道 有一盏灯一直为我亮着"]}
  ]
}
"""

FEWSHOT_POP = """【聊天素材】
【聊天素材】共 8 条消息，说话人：小林 / 阿夏
高频词：操场、篮球、晚风、奶茶、图书馆
最后一条消息：「明天还来操场吗」
值得写进歌词的原话/金句：
  - 「你打球的时候 我在看台数晚风」
  - 「明天还来操场吗」

【输出】
{
  "title": "操场的晚风",
  "style": "pop",
  "bpm": 100,
  "emotion": "joy",
  "story": {"relationship": "恋人", "turning_point": "看台上的等待", "ending": "关于明天的约定"},
  "sections": [
    {"type": "intro", "lines": ["傍晚的操场 灯刚刚亮起", "你抱着篮球 站在风里"]},
    {"type": "verse", "lines": ["你说图书馆 太安静了没意思", "我却在那里 偷偷写你的名字", "奶茶三分糖 你喜欢的口味", "我记得比自己的生日 还要清楚"]},
    {"type": "pre_hook", "lines": ["铃声响起 心跳也快了一拍"]},
    {"type": "chorus", "lines": ["操场的晚风 吹动你的衣角", "我在看台上 把心事数了又数", "明天还来吗 这句话我在心里练习", "只想听你说 一句好啊"]},
    {"type": "verse", "lines": ["球场的灯 照着你跑过来的影子", "你说今天的球 进得特别容易", "我把嘴角的笑意 藏进晚风里", "这条路 能不能走得慢一点"]},
    {"type": "chorus", "lines": ["操场的晚风 吹动你的衣角", "我在看台上 把心事数了又数", "明天还来吗 这句话我在心里练习", "只想听你说 一句好啊"]},
    {"type": "outro", "lines": ["晚风还在吹 操场一直亮着灯"]}
  ]
}
"""

FEWSHOT_BY_STYLE: Dict[str, str] = {
    "douyin_sad": FEWSHOT_LYRIC,
    "heartbreak": FEWSHOT_LYRIC,
    "emo_pop": FEWSHOT_LYRIC,
    "jay_chou": FEWSHOT_LYRIC,
    "rap": FEWSHOT_RAP,
    "folk": FEWSHOT_FOLK,
    "pop": FEWSHOT_POP,
    "modern": FEWSHOT_POEM,
    "classical": FEWSHOT_POEM,
    "imagist": FEWSHOT_POEM,
    "diary": FEWSHOT_POEM,
}


def select_fewshot(style: Optional[str], mode: str) -> str:
    """按风格选择 few-shot；歌词默认用抖音伤感示例，诗歌默认用现代诗示例。"""
    if style and style in FEWSHOT_BY_STYLE:
        return FEWSHOT_BY_STYLE[style]
    return FEWSHOT_POEM if mode == "poem" else FEWSHOT_LYRIC

