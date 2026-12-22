"""
Demo data used when no LLM API key is configured (or DEMO_MODE=1).

Lets anyone clone the repo and experience the full UI without a key:
lyrics are generated locally from a built-in sample, and Sing can still run
the local synth/TTS engine.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.services.chat_parser import ChatSummary

_POEM = {
    "title": "站台",
    "style": "modern",
    "bpm": 0,
    "emotion": "sadness",
    "sections": [
        {"type": "verse", "lines": ["雨落在站台的边缘", "行李箱的轮子停住", "你把伞递给我", "自己却站在雨里"]},
        {"type": "verse", "lines": ["广播念着陌生的地名", "我数着屏幕上的数字", "车要开了", "你只说了一句路上小心"]},
        {"type": "chorus", "lines": ["有些告别没有回头", "像雨落进水里", "没有声音"]},
        {"type": "verse", "lines": ["后来我学会看天气", "也学会给伞留一个位置"]},
        {"type": "outro", "lines": ["站台很长", "雨一直没有停"]},
    ],
}

# 按情绪/风格的 Demo 词库：{who} / {word1} / {word2} / {gold} 会替换为聊天里真实出现的人名、
# 高频词、金句，让无 Key 的 Demo 也贴着输入；每个模板都满足对应风格的押韵模式与行字数。
_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "sakura": {
        "title": "樱花与白裙",
        "bpm": 92,
        "story": {"relationship": "恋人", "turning_point": "拉钩约定", "ending": "一起看樱花"},
        "intro": ["把「{word1}」写了又删", "你穿着白裙 低下头笑"],
        "verse1": ["{who}说我紧张得 话都说不清", "我只好把喜欢 藏在心里面", "{gold}", "你说这是 我们说好的永远"],
        "pre_hook": ["后来每个 普通的日子"],
        "chorus": ["说好的 永远都在", "白裙子 还停在脑海", "{word1} 还留在口袋", "怎么就 散成尘埃"],
        "verse2": ["把「{word2}」写进歌里面", "我们说好 要一起走到很远", "现在只剩 聊天框里的留言", "一句一句 都写成了纪念"],
        "outro": ["下次花开 的时候", "就当我 替你去了吧"],
    },
    "sad": {
        "title": "等不到的天亮",
        "bpm": 84,
        "story": {"relationship": "恋人", "turning_point": "那句「算了吧」", "ending": "各自走散"},
        "intro": ["{word1} 还在原地", "你说算了 我数着呼吸"],
        "verse1": ["{who}说别再等 会有人来", "把{word2} 轻轻收进口袋", "{gold}", "原来告别 不用彩排"],
        "pre_hook": ["那天的风 吹冷了后来的夜"],
        "chorus": ["你说别等 我偏要等", "把回忆 折成纸船", "{word1} 还在原地打转", "却再也 靠不了岸"],
        "verse2": ["{word2} 被翻了很多遍", "每次想起 都像昨天", "聊天记录 停在那一页", "再没人对我说 晚安"],
        "outro": ["那盏灯 我自己来关", "你的名字 就留在那年"],
    },
    "joy": {
        "title": "奶茶与晴天",
        "bpm": 104,
        "story": {"relationship": "恋人", "turning_point": "笨拙的告白", "ending": "明天一起看海"},
        "intro": ["{word1} 买了两杯", "你说顺路 其实绕了三条街"],
        "verse1": ["{who}说从借伞那天 就开始了", "我假装听不懂 耳根红到耳边", "{gold}", "笨蛋 你的心意 藏了好多年"],
        "pre_hook": ["风把心事 吹成了晴天"],
        "chorus": ["{word1} 还冒着热气", "你说喜欢 我假装不在意", "明天看海 我答应你", "把心跳 藏进浪花里"],
        "verse2": ["把{word2} 写进备忘录", "我数着 明天几点见面", "你说要去 查一查天气", "我笑你 笨得有点甜"],
        "outro": ["{word2} 明天是晴天", "我的心 也是"],
    },
    "graduation": {
        "title": "十年后的校门",
        "bpm": 88,
        "story": {"relationship": "朋友", "turning_point": "散伙饭上的约定", "ending": "十年后母校门口见"},
        "intro": ["想起{word1} 南门的小店", "你还记得 我们坐的那桌"],
        "verse1": ["{who}说四年 一眨眼就过", "军训晒黑的 还没白回来", "{gold}", "说好青春 不许先离开"],
        "pre_hook": ["举起杯 谁都没先开口"],
        "chorus": ["南门的灯 还亮在夜里", "我们约好 一定要再见", "各奔东西 别红着眼", "把名字 刻在毕业那天"],
        "verse2": ["{word2} 被翻了很多遍", "谁混得好 记得多请几回", "我点了 三盘最爱的毛肚", "笑着说 以后不许掉队"],
        "outro": ["十年后 母校门口", "谁迟到了 谁先哭"],
    },
    "rap": {
        "title": "火锅与兄弟",
        "bpm": 96,
        "story": {"relationship": "朋友", "turning_point": "抢着买单", "ending": "下周老地方见"},
        "intro": ["锅底咕嘟咕嘟 冒着泡转圈", "空调开到最大 也压不住这热情满天"],
        "verse1": [
            "{who}一拍桌子说 今天谁也别想免单",
            "我抓起菜单就喊 毛肚三盘先点单",
            "热气糊了眼镜 谁也看不清谁翻脸",
            "辣得舌头打结 还在抢锅里那半边",
        ],
        "pre_hook": ["{gold}"],
        "chorus": ["火锅还冒着烟 都在眼前", "谁请客不重要 开心才是重点", "聊到{word1} 笑声不断", "吃完这顿 明天的事明天再算"],
        "verse2": [
            "吃到最后一口 抢着把账算完",
            "买单的人抢着付 老板笑得很圆满",
            "聊到{word2} 一遍又一遍",
            "散场时谁又喊 下周老地方团圆",
        ],
        "outro": ["散场时有人喊 下周再来团圆", "一群人笑着说明年 还要这样团圆"],
    },
}

_SAD_EMOTIONS = ("sadness", "loneliness", "regret", "anger")


def _pick_template(style: Optional[str], emotion: Optional[str]) -> Dict[str, Any]:
    style = style or ""
    if style == "rap":
        return _TEMPLATES["rap"]
    if style == "classical":
        # 古典诗走 AABB 韵：rap 模板每段两两互押且行字数合 4-20，直接复用
        return _TEMPLATES["rap"]
    if style in ("heartbreak", "emo_pop"):
        return _TEMPLATES["sad"]
    if style == "pop":
        return _TEMPLATES["joy"]
    if style == "folk":
        return _TEMPLATES["graduation"]
    if style in ("douyin_sad", "jay_chou"):
        return _TEMPLATES["sad"] if emotion in _SAD_EMOTIONS else _TEMPLATES["sakura"]
    if emotion in _SAD_EMOTIONS:
        return _TEMPLATES["sad"]
    if emotion == "joy":
        return _TEMPLATES["joy"]
    if emotion == "nostalgic":
        return _TEMPLATES["graduation"]
    return _TEMPLATES["sakura"]


def demo_lyric_payload(mode: str, style: Optional[str], summary: Optional[ChatSummary]) -> Dict[str, Any]:
    if mode == "poem":
        return {**_POEM, "style": style or "modern"}

    names = [p.get("name", "") for p in (summary.participants if summary else []) if p.get("name")]
    who = names[0] if names else "你"
    if summary:
        from backend.services.chat_summary import _gift_words

        words = _gift_words(list(summary.keywords), limit=4)
    else:
        words = []
    # 优先选择具象、适合入词的高频词（避免对话残片如「别跟我」「洗完」当意象）
    bad_chars = "别我你他她它的了吗呢吧啊呀哦嗯哈不没叠好放"
    clean_words = [w for w in words if not any(c in w for c in bad_chars)]
    concrete_hint = "樱花奶茶火锅烟火咖啡相册书店晴天礼物毛肚母校操场散伙饭包厢照片裙子星星月亮风花雪夜"
    preferred = [w for w in clean_words if any(c in w for c in concrete_hint) or len(w) >= 3]
    picked = preferred + [w for w in clean_words if w not in preferred]
    word1 = picked[0] if picked else "樱花"
    word2 = picked[1] if len(picked) > 1 else word1
    gold = (summary.golden_lines[0][:16] if summary and summary.golden_lines else "") or "你说的每句 我都记在心里"

    emotion = summary.emotion if summary else "warmth"
    tpl = _pick_template(style, emotion)
    fill = {"who": who, "word1": word1, "word2": word2, "gold": gold}

    def fill_lines(lines: List[str]) -> List[str]:
        return [x.format(**{k: str(v) for k, v in fill.items()})[:20] for x in lines]

    chorus = fill_lines(tpl["chorus"])
    return {
        "title": tpl["title"],
        "style": style or "douyin_sad",
        "bpm": tpl["bpm"],
        "emotion": emotion,
        "story": tpl.get("story", {}),
        "sections": [
            {"type": "intro", "lines": fill_lines(tpl["intro"])},
            {"type": "verse", "lines": fill_lines(tpl["verse1"])},
            {"type": "pre_hook", "lines": fill_lines(tpl["pre_hook"])},
            {"type": "chorus", "lines": chorus},
            {"type": "verse", "lines": fill_lines(tpl["verse2"])},
            {"type": "chorus", "lines": chorus},
            {"type": "outro", "lines": fill_lines(tpl["outro"])},
        ],
    }
