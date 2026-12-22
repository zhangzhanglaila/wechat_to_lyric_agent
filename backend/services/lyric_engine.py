"""
Lyric Prompt Engine - 高质量歌词 / 诗歌生成

设计要点（针对旧版效果差的问题重写）：
1. 单次 LLM 调用输出结构化 JSON（标题 / 风格 / BPM / 情绪 / 段落 / Hook）
2. 引用聊天素材：说话人、高频词、原话金句、最后一条消息，强制落地细节
3. Few-shot 示例给出「好歌词长什么样」的参照
4. 硬性规则：押韵、每行字数、Hook 重复次数、禁止套话意象
5. 后处理校验（LRC 结构 / 字数 / Hook 重复 / 押韵率），不合格自动重写一次
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from pypinyin import Style, lazy_pinyin

from backend.services.chat_parser import ChatSummary

# ==================== 风格配置 ====================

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


# ==================== Prompt 构建 ====================


def style_label(style: Optional[str], mode: str) -> str:
    if style and style in STYLE_LABELS:
        return STYLE_LABELS[style]
    return "现代诗" if mode == "poem" else "抖音伤感"


def _density_rule(density: Optional[str]) -> str:
    return {
        "short": "每行 5-9 个字，句句短促",
        "medium": "每行 8-14 个字",
        "long": "每行 12-20 个字",
    }.get(density or "short", "每行 5-9 个字，句句短促")


def _expression_rule(expression: Optional[str]) -> str:
    return {
        "direct": "直给、口语化、不绕弯",
        "metaphor": "用具体意象承载情绪，少用形容词",
        "self_mock": "可以自嘲、带一点反差和黑色幽默",
    }.get(expression or "direct", "直给、口语化、不绕弯")


def _rhyme_rule(style: Optional[str], mode: str) -> str:
    mode_name = resolve_rhyme_mode(style, mode)
    return {
        "even": "每个段落内偶数行尾字押韵（韵母相同或相近），副歌必须押韵",
        "all": "每一行尾字都要押韵；说唱段落尽量双押（最后两个字韵母相同或相近）",
        "aabb": "相邻两行为一组互相押韵（AABB），每组两行尾字韵母相同或相近",
        "abab": "隔行交叉押韵（ABAB）：第 1、3 行互押，第 2、4 行互押",
        "free": "不强制押韵，但同一段内节奏要统一",
    }.get(mode_name, "偶数行尾字押韵")


def _banned_cliche_text() -> str:
    return "、".join(f"「{c}」" for c in BANNED_CLICHES)


def build_material_block(text: str, summary: Optional[ChatSummary]) -> str:
    if summary is not None:
        return summary.to_prompt_block()
    clean = (text or "").strip()
    if not clean:
        return "【输入】\n（无）"
    return f"【输入主题】\n{clean[:2000]}"


def build_lyric_messages(
    text: str,
    summary: Optional[ChatSummary],
    style: Optional[str],
    mode: str = "lyrics",
    expression: Optional[str] = None,
    lyric_density: Optional[str] = None,
    intensity: Optional[float] = None,
    seed_words: Optional[List[str]] = None,
    extra_instruction: str = "",
) -> Tuple[str, str]:
    """返回 (system_prompt, user_prompt)。"""
    is_poem = mode == "poem"
    style_name = style_label(style, mode)
    guide = STYLE_GUIDE.get(style or ("modern" if is_poem else "douyin_sad"), "")
    material = build_material_block(text, summary)

    structure = POEM_STRUCTURE if is_poem else DEFAULT_STRUCTURE
    structure_desc = " → ".join(SECTION_LABELS[s] for s in structure)
    hook_rule = (
        "副歌（chorus）最多 4 行，必须反复出现至少 2 次，且两次文字完全一致；副歌第一行就是最洗脑的核心句"
        if not is_poem
        else "核心段落（chorus）可重复一次，但诗句不必押韵"
    )
    rhyme_mode = resolve_rhyme_mode(style, mode)
    rhyme_rule = _rhyme_rule(style, mode)
    relation_rule = ""
    if summary is not None:
        rel = getattr(summary, "relationship", "") or "未明确"
        relation_rule = f"\n关系：对话双方是「{rel}」，称呼、语气和场景要符合这段关系。"
    lyric_rules = f"""
硬性要求：
1. 必须从「聊天素材」里取至少 3 个具体细节（人名/时间/物件/原话），不允许整首空泛抒情。
2. 歌词中至少直接化用 1 句素材里的原话或最后一条消息。{relation_rule}
3. 结构：{structure_desc}，用 sections 数组表示；没有歌词的行不要编造多余段落。
4. {hook_rule}。
5. 押韵方式：{RHYME_MODE_LABELS.get(rhyme_mode, rhyme_rule)}。{rhyme_rule}
6. 句式：{_density_rule(lyric_density)}；表达：{_expression_rule(expression)}。
7. 风格：{style_name}（{guide}）。
8. 禁止以下老套句子：{_banned_cliche_text()}。
9. 禁止出现「AI 味」总结句（例如「时间会治愈一切」），结尾要具体、留白或有画面。
10. 每行 4-20 个字，不要写英文，不要写段落说明，不要在行内加【】标记。
"""
    emotion_rule = ""
    if intensity is not None:
        emotion_rule = f"情绪强度（0-1）：{intensity:.1f}，强度越高情绪越外放。\n"
    seed_rule = ""
    if seed_words:
        seed_rule = f"可优先使用的意象/关键词（但不要求全部出现）：{'、'.join(seed_words[:12])}\n"
    extra = f"\n额外要求：{extra_instruction}\n" if extra_instruction else ""

    fewshot = select_fewshot(style, mode)
    schema = """{
  "title": "歌名（4-10字，有画面感）",
  "style": "风格key",
  "bpm": 90,
  "emotion": "joy|warmth|sadness|anger|nostalgia|loneliness|hope|regret 之一",
  "story": {"relationship": "恋人|朋友|家人|其他", "turning_point": "一处转折（10字内）", "ending": "结尾情绪落点（10字内）"},
  "sections": [
    {"type": "intro|verse|pre_hook|chorus|bridge|outro", "lines": ["歌词行", "..."]}
  ]
}"""

    system = (
        "你是一位获奖无数的华语流行歌词作者，擅长把聊天记录写成有细节、有画面、能唱的歌词。"
        "你只输出合法 JSON，不输出解释、Markdown 代码块或任何多余文字。"
    )
    user = f"""请根据下面的聊天素材创作一首中文{"现代诗" if is_poem else "歌词"}。

{material}
{emotion_rule}{seed_rule}
{lyric_rules}{extra}
输出 JSON 结构（严格遵守，字段名不可变）：
{schema}

参考示例（仅学习结构和质量，不要照抄内容）：
{fewshot.full if hasattr(fewshot, 'full') else fewshot}
现在请输出 JSON："""
    return system, user


def build_rewrite_prompt(
    payload: Dict[str, Any],
    issues: List[str],
    summary: Optional[ChatSummary],
    mode: str,
    style: Optional[str],
    expression: Optional[str] = None,
    lyric_density: Optional[str] = None,
) -> Tuple[str, str]:
    """后处理校验不通过时的定向重写 prompt。"""
    system = "你是严格的华语歌词编辑。只输出修正后的合法 JSON，不输出任何解释。"
    material = summary.to_prompt_block(1200) if summary else "（无）"
    issue_text = "\n".join(f"- {x}" for x in issues)
    current = json.dumps(payload, ensure_ascii=False, indent=1)
    user = f"""下面这首歌存在以下问题，请只修改有问题的地方，保留仍然合格的内容，重新输出完整 JSON：
{issue_text}

【必须遵守】
- 风格：{style_label(style, mode)}；句式：{_density_rule(lyric_density)}；表达：{_expression_rule(expression)}
- 结构：{DEFAULT_STRUCTURE if mode != 'poem' else POEM_STRUCTURE}，副歌（chorus）至少出现 2 次且文字完全一致
- 押韵：{_rhyme_rule(style, mode)}
- 至少化用素材中 1 句原话
- 禁止：{_banned_cliche_text()}

【聊天素材摘要】
{material}

【当前歌词 JSON】
{current}

请输出修正后的完整 JSON："""
    return system, user


# ==================== JSON 解析与规范化 ====================


def _strip_code_fence(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def extract_json_object(raw: str) -> Optional[Dict[str, Any]]:
    """从模型输出中尽力提取 JSON 对象。"""
    text = _strip_code_fence(raw)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return None
    candidate = match.group(0)
    try:
        obj = json.loads(candidate)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        # 常见修复：去掉尾逗号
        fixed = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            obj = json.loads(fixed)
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None


def normalize_section_type(value: Any) -> str:
    raw = str(value or "").strip().lower()
    raw = raw.strip("【】[]")
    return SECTION_ALIASES.get(raw, "verse")


def normalize_payload(
    payload: Dict[str, Any],
    mode: str,
    style: Optional[str],
    summary: Optional[ChatSummary],
    user_text: str,
) -> Dict[str, Any]:
    """把模型输出规整成固定结构，容忍缺字段 / 别名。"""
    title = str(payload.get("title") or "").strip() or _fallback_title(summary, user_text)
    bpm = payload.get("bpm")
    try:
        bpm = int(float(bpm))
    except (TypeError, ValueError):
        bpm = 90 if mode != "poem" else 0
    bpm = max(0, min(200, bpm))

    sections_raw = payload.get("sections")
    sections: List[Dict[str, Any]] = []
    if isinstance(sections_raw, list):
        for item in sections_raw:
            if not isinstance(item, dict):
                continue
            sec_type = normalize_section_type(item.get("type") or item.get("section"))
            lines_raw = item.get("lines")
            if isinstance(lines_raw, str):
                lines_raw = [lines_raw]
            lines = [
                _clean_line(x)
                for x in (lines_raw or [])
                if isinstance(x, str) and _clean_line(x)
            ]
            if lines:
                sections.append({"type": sec_type, "lines": lines[:8]})
    if not sections:
        # 兜底：没有 sections 时使用 lines 字段
        flat = payload.get("lines") or payload.get("text") or []
        if isinstance(flat, str):
            flat = [x for x in flat.splitlines() if x.strip()]
        flat = [_clean_line(x) for x in flat if isinstance(x, str) and _clean_line(x)]
        if flat:
            sections = [{"type": "verse", "lines": flat[:8]}]

    emotion = str(payload.get("emotion") or (summary.emotion if summary else "nostalgic")).strip().lower()
    story_raw = payload.get("story")
    story: Dict[str, str] = {}
    if isinstance(story_raw, dict):
        for key in ("relationship", "turning_point", "ending"):
            val = story_raw.get(key)
            if isinstance(val, str) and val.strip():
                story[key] = val.strip()[:30]
    return {
        "title": title[:20],
        "style": style or str(payload.get("style") or ("modern" if mode == "poem" else "douyin_sad")),
        "bpm": bpm,
        "emotion": emotion,
        "story": story,
        "sections": sections,
    }


def _clean_line(line: str) -> str:
    text = line.strip()
    text = re.sub(r"^[【\[]([^】\]]{1,10})[】\]]\s*", "", text)
    text = re.sub(r"^\s*\d+[.、)]\s*", "", text)
    text = text.strip("「」\"'“” ")
    return text.strip()


def _fallback_title(summary: Optional[ChatSummary], text: str) -> str:
    if summary and summary.keywords:
        return summary.keywords[0][:10]
    clean = re.sub(r"\s+", " ", (text or "").strip())
    return (clean[:10] or "未命名")


def flatten_sections(sections: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    for section in sections:
        for line in section.get("lines", []):
            rows.append((section.get("type", "verse"), line))
    return rows


def to_plain_text(payload: Dict[str, Any], with_markers: bool = False) -> str:
    """把结构化结果转成纯文本（可选保留【段落】标记）。"""
    lines: List[str] = []
    for section in payload.get("sections", []):
        sec_type = section.get("type", "verse")
        if with_markers:
            lines.append(f"【{SECTION_LABELS.get(sec_type, sec_type)}】")
        lines.extend(section.get("lines", []))
    return "\n".join(lines)


def to_lrc(payload: Dict[str, Any], bpm: Optional[int] = None) -> str:
    """生成 LRC 时间轴：按 BPM 与每行字数估算时间。"""
    effective_bpm = bpm or payload.get("bpm") or 90
    if effective_bpm <= 0:
        effective_bpm = 90
    beat_sec = 60.0 / effective_bpm
    lines_out: List[str] = []
    t = 0.0
    for section in payload.get("sections", []):
        sec_type = section.get("type", "verse")
        if sec_type in ("chorus", "hook"):
            t += beat_sec * 2
        for line in section.get("lines", []):
            ms = int(t * 1000)
            mm = ms // 60000
            ss = (ms % 60000) // 1000
            cs = (ms % 1000) // 10
            lines_out.append(f"[{mm:02d}:{ss:02d}.{cs:02d}] {line}")
            # 每字约半拍，最短 1 拍
            t += max(1.0, len(line) * 0.5) * beat_sec
    return "\n".join(lines_out)


# ==================== 校验（押韵 / 结构 / 重复） ====================


def _line_final(text: str) -> str:
    clean = re.sub(r"[^一-鿿A-Za-z0-9]", "", text or "")
    return clean[-1] if clean else ""


def _rhyme_of(char: str) -> str:
    if not char or not re.match(r"[一-鿿]", char):
        return ""
    try:
        finals = lazy_pinyin(char, style=Style.FINALS, strict=False)
        return finals[0] if finals else ""
    except Exception:
        return ""


def _rhyme_tail(text: str, n: int = 1) -> List[str]:
    """取一行最后 n 个汉字的韵母组（用于双押检查）。"""
    clean = re.sub(r"[^一-鿿]", "", text or "")
    chars = list(clean[-n:])
    while len(chars) < n:
        chars.insert(0, "")
    return [_normalize_rhyme(_rhyme_of(c)) for c in chars]


def check_rhyme(lines: List[str], mode: str = "even") -> Tuple[bool, float]:
    """
    按指定模式检查押韵（返回 是否合格, 押韵率）：
    - even：偶数行互押
    - all ：所有行互押（任意两行碰韵，取最多数组）
    - aabb：1-2 押、3-4 押 …
    - abab：1-3 押、2-4 押 …
    - free：直接通过
    """
    if mode == "free" or len(lines) < 2:
        return True, 1.0

    if mode == "even":
        groups = [_normalize_rhyme(_rhyme_of(_line_final(x))) for x in lines[1::2]]
        groups = [g for g in groups if g]
        if len(groups) < 2:
            return True, 1.0
        main = Counter(groups).most_common(1)[0][0]
        rate = sum(1 for g in groups if g == main) / len(groups)
        return rate >= 0.75, rate

    if mode == "all":
        groups = [_normalize_rhyme(_rhyme_of(_line_final(x))) for x in lines]
        groups = [g for g in groups if g]
        if len(groups) < 2:
            return True, 1.0
        main = Counter(groups).most_common(1)[0][0]
        rate = sum(1 for g in groups if g == main) / len(groups)
        return rate >= 0.7, rate

    if mode in ("aabb", "abab"):
        pairs = []
        if mode == "aabb":
            pairs = [(lines[i], lines[i + 1]) for i in range(0, len(lines) - 1, 2)]
        else:
            pairs = [(lines[i], lines[i + 2]) for i in range(0, len(lines) - 2, 2)]
        if not pairs:
            return True, 1.0
        ok_pairs = 0
        for a, b in pairs:
            ra = _normalize_rhyme(_rhyme_of(_line_final(a)))
            rb = _normalize_rhyme(_rhyme_of(_line_final(b)))
            if ra and rb and ra == rb:
                ok_pairs += 1
        rate = ok_pairs / len(pairs)
        return rate >= 0.75, rate

    return True, 1.0


def double_rhyme_rate(lines: List[str]) -> float:
    """双押率：相邻行最后两个字的韵母组都相同或相近的比例。"""
    if len(lines) < 2:
        return 0.0
    hits = 0
    total = 0
    for a, b in zip(lines, lines[1:]):
        ta, tb = _rhyme_tail(a, 2), _rhyme_tail(b, 2)
        if not all(ta) or not all(tb):
            continue
        total += 1
        if ta == tb:
            hits += 1
    return hits / total if total else 0.0


def _normalize_rhyme(r: str) -> str:
    """把韵母归到常见押韵大组（十三辙的简化版）。"""
    if not r:
        return ""
    if r in ("iang", "uang", "ang"):
        return "ang"
    if r in ("ian", "uan", "ang", "an") or r == "an":
        return "an"
    if r in ("ing", "eng", "ong", "iong"):
        return "eng"
    if r == "en":
        return "eng"
    if r in ("ai", "uai"):
        return "ai"
    if r in ("ei", "ui", "uei"):
        return "ei"
    if r in ("ao", "iao"):
        return "ao"
    if r in ("ou", "iu", "iou"):
        return "ou"
    if r in ("ie", "ue", "ve", "üe"):
        return "ie"
    # 介音开头（i/u/ü + 韵腹）归并到韵腹
    if r[0] in "iyu" and len(r) > 1:
        return _normalize_rhyme(r[1:])
    return r


def _same_rhyme(a: str, b: str) -> bool:
    if not a or not b:
        return False
    na, nb = _normalize_rhyme(a), _normalize_rhyme(b)
    return a == b or na == nb


def validate_payload(
    payload: Dict[str, Any],
    mode: str,
    summary: Optional[ChatSummary],
    style: Optional[str] = None,
) -> List[str]:
    """返回问题列表，空列表表示通过。"""
    issues: List[str] = []
    sections = payload.get("sections") or []
    if not sections:
        return ["sections 为空，没有任何歌词行"]

    all_lines = [line for _, line in flatten_sections(sections)]
    if len(all_lines) < 6:
        issues.append(f"总行数太少（只有 {len(all_lines)} 行），至少需要 6 行")

    bad_len = [x for x in all_lines if len(x) < 4 or len(x) > 20]
    if bad_len:
        issues.append(f"有 {len(bad_len)} 行字数不在 4-20 字范围内，例如「{bad_len[0][:24]}」")

    rhyme_mode = resolve_rhyme_mode(style, mode)
    if mode != "poem":
        choruses = [s.get("lines", []) for s in sections if s.get("type") in ("chorus", "hook")]
        if len(choruses) < 2:
            issues.append("副歌（chorus）不足 2 次，必须重复至少 2 次")
        elif choruses[0] != choruses[1]:
            issues.append("两次副歌文字不一致，必须完全重复")
        if not payload.get("title"):
            issues.append("缺少歌名 title")
        for sec_index, s in enumerate(sections):
            if s.get("type") in ("chorus", "hook") or len(s.get("lines", [])) < 2:
                continue
            ok, rate = check_rhyme(s.get("lines", []), rhyme_mode)
            if not ok:
                issues.append(
                    f"第 {sec_index + 1} 段（{s.get('type')}）押韵率偏低（{rate:.0%}），请按「{RHYME_MODE_LABELS.get(rhyme_mode, rhyme_mode)}」修改"
                )
                break

    plain = to_plain_text(payload)
    banned_hit = [c for c in BANNED_CLICHES if c in plain]
    if banned_hit:
        issues.append(f"出现了禁止的套话：「{banned_hit[0]}」")

    if summary is not None:
        details = summary.keywords + summary.golden_lines + [summary.last_message]
        # 统计命中的具体素材（取 2 字以上的词，人名词也算）
        hit = 0
        for item in details:
            if not item:
                continue
            if len(item) >= 2 and item[:2] in plain:
                hit += 1
        for p in summary.participants:
            name = p.get("name", "")
            if name and name in plain:
                hit += 1
        if hit < 2:
            issues.append("歌词没有引用足够的聊天素材，至少需要 2 个具体细节（人名/高频词/原话）")

    return issues


# ==================== 生成主流程 ====================


@dataclass
class LyricResult:
    payload: Dict[str, Any]
    raw_outputs: List[str] = field(default_factory=list)
    issues_history: List[List[str]] = field(default_factory=list)
    llm_calls: int = 0
    elapsed: float = 0.0
    path: str = "fast"
    request_id: str = ""
    attempted_rewrite: bool = False

    @property
    def text(self) -> str:
        return to_plain_text(self.payload)

    @property
    def text_with_markers(self) -> str:
        return to_plain_text(self.payload, with_markers=True)


LLMStreamFn = Callable[[str, str, float], Awaitable[str]]


async def call_llm_stream(
    system: str, user: str, temperature: float = 0.75, timeout: float = 60.0
) -> str:
    """
    通过统一客户端调用 LLM（流式收集全文）。
    延迟导入，方便测试时注入 fake。
    """
    from backend.services.llm_client import get_client

    return await get_client().complete(system, user, temperature=temperature, timeout=timeout)


async def generate_lyrics(
    text: str,
    summary: Optional[ChatSummary],
    style: Optional[str] = None,
    mode: str = "lyrics",
    expression: Optional[str] = None,
    lyric_density: Optional[str] = None,
    intensity: Optional[float] = None,
    seed_words: Optional[List[str]] = None,
    request_id: str = "",
    llm_fn: Optional[LLMStreamFn] = None,
    max_rewrites: int = 1,
) -> LyricResult:
    """单次 LLM 生成 + 校验 + 可选一次定向重写。"""
    t0 = time.time()
    call = llm_fn or call_llm_stream
    raw_outputs: List[str] = []
    issues_history: List[List[str]] = []
    llm_calls = 0

    system, user = build_lyric_messages(
        text, summary, style, mode, expression, lyric_density, intensity, seed_words
    )
    raw = await call(system, user, 0.75)
    llm_calls += 1
    raw_outputs.append(raw)

    obj = extract_json_object(raw)
    if obj is None:
        issues = ["模型输出不是合法 JSON"]
        issues_history.append(issues)
        payload = _fallback_payload(raw, text, mode, style, summary)
    else:
        payload = normalize_payload(obj, mode, style, summary, text)
        issues = validate_payload(payload, mode, summary, style)
        issues_history.append(issues)

    attempted_rewrite = False
    rewrites = 0
    while issues and rewrites < max_rewrites:
        rewrites += 1
        attempted_rewrite = True
        r_system, r_user = build_rewrite_prompt(
            payload, issues, summary, mode, style, expression, lyric_density
        )
        raw = await call(r_system, r_user, 0.6)
        llm_calls += 1
        raw_outputs.append(raw)
        obj = extract_json_object(raw)
        if obj is None:
            issues_history.append(["重写输出不是合法 JSON"])
            continue
        new_payload = normalize_payload(obj, mode, style, summary, text)
        new_issues = validate_payload(new_payload, mode, summary, style)
        issues_history.append(new_issues)
        # 只有比原来更好才采用重写结果（问题数更少）
        if len(new_issues) <= len(issues):
            payload = new_payload
            issues = new_issues
        if not issues:
            break

    # 最终仍缺歌名等情况兜底
    payload.setdefault("title", _fallback_title(summary, text))

    return LyricResult(
        payload=payload,
        raw_outputs=raw_outputs,
        issues_history=issues_history,
        llm_calls=llm_calls,
        elapsed=round(time.time() - t0, 2),
        path="fast",
        request_id=request_id,
        attempted_rewrite=attempted_rewrite,
    )


def _fallback_payload(
    raw: str, text: str, mode: str, style: Optional[str], summary: Optional[ChatSummary]
) -> Dict[str, Any]:
    """模型完全没输出 JSON 时，把纯文本按行收进 verse，避免直接报错。"""
    lines = [_clean_line(x) for x in _strip_code_fence(raw).splitlines()]
    lines = [x for x in lines if x and not x.startswith("{") and not x.startswith('"')]
    if not lines:
        lines = ["你说的每一句我都记得"]
    return {
        "title": _fallback_title(summary, text),
        "style": style or ("modern" if mode == "poem" else "douyin_sad"),
        "bpm": 0 if mode == "poem" else 90,
        "emotion": summary.emotion if summary else "nostalgic",
        "sections": [{"type": "verse", "lines": lines[:12]}],
    }


# ==================== 流式部分渲染 ====================


def extract_partial_lines(raw: str) -> str:
    """
    从尚未完整的 JSON 流里尽力提取已经写出的歌词行，用于前端打字机展示。
    """
    if not raw:
        return ""
    lines: List[str] = []
    for match in re.finditer(r'"lines"\s*:\s*\[(.*?)(?:\]|$)', raw, re.S):
        body = match.group(1)
        for item in re.findall(r'"((?:[^"\\]|\\.)*)"', body):
            try:
                text = json.loads(f'"{item}"')
            except json.JSONDecodeError:
                text = item
            text = _clean_line(text)
            if text:
                lines.append(text)
    return "\n".join(lines)


def extract_hook(payload: Dict[str, Any]) -> str:
    """优先取第一次副歌的第一行，其次取出现次数最多的行。"""
    sections = payload.get("sections") or []
    for section in sections:
        if section.get("type") in ("chorus", "hook") and section.get("lines"):
            return section["lines"][0]
    lines = [line for _, line in flatten_sections(sections)]
    if not lines:
        return ""
    counts = {line: lines.count(line) for line in set(lines)}
    return max(counts, key=counts.get)


# ==================== LLM 评审（Advanced Mode） ====================


JUDGE_SYSTEM = (
    "你是挑剔的华语音乐制作人和作词人。你只输出合法 JSON，不输出任何解释。"
)


def build_judge_prompt(
    candidates: List[Dict[str, Any]], summary: Optional[ChatSummary], style: Optional[str], mode: str
) -> Tuple[str, str]:
    material = summary.to_prompt_block(1500) if summary else "（无）"
    blocks = []
    for i, c in enumerate(candidates):
        blocks.append(f"候选{i + 1}：\n{to_plain_text(c)}")
    kind = "诗歌" if mode == "poem" else "歌词"
    schema = '{"scores": [{"index": 1, "hook": 0, "imagery": 0, "fit": 0, "craft": 0, "total": 0}], "best": 1, "reason": "一句话"}'
    user = (
        f"请从以下候选{kind}中选出最适合的一首，按四个维度各打 0-10 分：\n"
        "- hook：核心句是否抓耳、可复述\n"
        "- imagery：是否有具体画面（而不是空泛抒情）\n"
        "- fit：是否贴合聊天素材（具体细节、情绪）\n"
        "- craft：押韵、节奏、避免套话\n\n"
        f"【风格】{style_label(style, mode)}\n"
        f"【聊天素材】\n{material}\n\n"
        + "\n\n".join(blocks)
        + f"\n\n输出 JSON：{schema}\n"
    )
    return JUDGE_SYSTEM, user


def parse_judge(raw: str, candidate_count: int) -> Optional[Dict[str, Any]]:
    obj = extract_json_object(raw)
    if not obj:
        return None
    scores = obj.get("scores")
    if not isinstance(scores, list) or not scores:
        return None
    valid = []
    for s in scores:
        if not isinstance(s, dict):
            continue
        try:
            idx = int(s.get("index", 0)) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= idx < candidate_count:
            total = s.get("total")
            try:
                total = float(total)
            except (TypeError, ValueError):
                total = sum(float(s.get(k, 0) or 0) for k in ("hook", "imagery", "fit", "craft"))
            valid.append({"index": idx + 1, "total": total, "raw": s})
    if not valid:
        return None
    valid.sort(key=lambda x: x["total"], reverse=True)
    return {"scores": valid, "best": valid[0]["index"], "reason": str(obj.get("reason", ""))[:200]}


# ==================== 质量检查评分（透明规则，不做伪评分） ====================


def _detail_hits(plain: str, summary: Optional[ChatSummary]) -> int:
    if summary is None:
        return 0
    hit = 0
    seen: set = set()
    items: List[str] = list(summary.keywords) + list(summary.golden_lines) + [summary.last_message]
    for p in summary.participants:
        items.append(p.get("name", ""))
    for item in items:
        if not item or len(item) < 2 or item in seen:
            continue
        seen.add(item)
        if item[:2] in plain or (len(item) >= 4 and item[:4] in plain):
            hit += 1
    return hit


def evaluate_quality(
    payload: Dict[str, Any],
    mode: str,
    summary: Optional[ChatSummary],
    style: Optional[str] = None,
) -> Tuple[float, Dict[str, float]]:
    """
    用可解释的规则给出 0-1 质量分（只用于展示/对比，不假装是审美判断）：
    - structure: 有副歌重复、段落完整
    - line_length: 行长度合规率
    - rhyme: 段落押韵率
    - detail: 聊天素材命中率
    - hook: Hook 是否简洁可记
    - freshness: 未出现禁用套话
    """
    sections = payload.get("sections") or []
    all_lines = [line for _, line in flatten_sections(sections)]
    details: Dict[str, float] = {}

    # structure
    if mode == "poem":
        details["structure"] = 1.0 if len(sections) >= 3 else 0.5
    else:
        choruses = [s.get("lines", []) for s in sections if s.get("type") in ("chorus", "hook")]
        if len(choruses) >= 2 and choruses[0] == choruses[1]:
            details["structure"] = 1.0
        elif len(choruses) >= 1:
            details["structure"] = 0.6
        else:
            details["structure"] = 0.2

    # line length
    if all_lines:
        ok = sum(1 for x in all_lines if 4 <= len(x) <= 20)
        details["line_length"] = round(ok / len(all_lines), 2)
    else:
        details["line_length"] = 0.0

    # rhyme average across sections (respects style rhyme mode)
    rhyme_mode = resolve_rhyme_mode(style, mode)
    rates: List[float] = []
    for s in sections:
        lines = s.get("lines", [])
        if len(lines) >= 2:
            _, rate = check_rhyme(lines, rhyme_mode)
            rates.append(rate)
    details["rhyme"] = round(sum(rates) / len(rates), 2) if rates else (1.0 if mode == "poem" else 0.0)

    # double rhyme (双押) for rap
    non_chorus_lines: List[str] = []
    for s in sections:
        if s.get("type") not in ("chorus", "hook"):
            non_chorus_lines.extend(s.get("lines", []))
    if mode != "poem" and rhyme_mode == "all":
        details["double_rhyme"] = round(double_rhyme_rate(non_chorus_lines), 2)

    # detail
    plain = to_plain_text(payload)
    if summary is not None:
        hits = _detail_hits(plain, summary)
        details["detail"] = round(min(1.0, hits / 4.0), 2)
    else:
        details["detail"] = 1.0  # 非聊天输入不适用

    # hook
    hook = extract_hook(payload) if mode != "poem" else ""
    if mode == "poem":
        details["hook"] = 1.0
    elif hook and 3 <= len(hook) <= 12:
        details["hook"] = 1.0
    elif hook:
        details["hook"] = 0.6
    else:
        details["hook"] = 0.0

    # freshness
    banned_hit = any(c in plain for c in BANNED_CLICHES)
    details["freshness"] = 0.0 if banned_hit else 1.0

    weights = {
        "structure": 0.20,
        "line_length": 0.15,
        "rhyme": 0.15,
        "detail": 0.25,
        "hook": 0.15,
        "freshness": 0.10,
    }
    if "double_rhyme" in details:
        weights = {**weights, "double_rhyme": 0.10}
        weights["rhyme"] = 0.10
    total = sum(details[k] * w for k, w in weights.items())
    details["total"] = round(min(1.0, total), 2)
    return details["total"], details


# ==================== 局部改写（改这一段） ====================


REWRITE_SECTION_INSTRUCTIONS: Dict[str, str] = {
    "shorter": "这一段更短、更凝练，每行 4-7 个字",
    "longer": "这一段更长、细节更多，每行 8-14 个字",
    "more_colloquial": "这一段更口语化、更直白，像在跟人说话",
    "more_poetic": "这一段更有画面感和诗意，用具体意象代替直白抒情",
    "rhyme": "这一段按当前押韵方式重写，确保偶数行严格押韵",
    "change_hook": "把这一段的核心句（第一行）换成更抓耳、更容易记住的一句",
    "keep_meaning": "保留这一段的意思和情绪，换一种说法重写，不要照抄",
}


def build_section_rewrite_messages(
    payload: Dict[str, Any],
    section_index: int,
    instruction: str = "",
    preset: Optional[str] = None,
    style: Optional[str] = None,
    mode: str = "lyrics",
    summary: Optional[ChatSummary] = None,
) -> Tuple[str, str]:
    """构造「只改某一段」的 prompt，返回 (system, user)。"""
    sections = payload.get("sections") or []
    if not (0 <= section_index < len(sections)):
        raise ValueError("section_index 超出范围")
    target = sections[section_index]
    target_lines = "\n".join(target.get("lines", []))
    full_text = to_plain_text(payload)
    guide = STYLE_GUIDE.get(style or payload.get("style") or "", "")
    rhyme_rule = _rhyme_rule(style or payload.get("style"), mode)
    extra_inst = instruction.strip()
    if preset and preset in REWRITE_SECTION_INSTRUCTIONS:
        extra_inst = (REWRITE_SECTION_INSTRUCTIONS[preset] + "。" + extra_inst).strip()
    if not extra_inst:
        extra_inst = "在保持整体风格与情绪的前提下重写这一段。"
    material = summary.to_prompt_block(1200) if summary else "（无）"
    section_type = target.get("type", "verse")
    system = (
        "你是严格的华语歌词编辑。只输出合法 JSON，不输出任何解释、Markdown 代码块或多余文字。"
    )
    user = f"""请只重写下面这首歌的第 {section_index + 1} 段（类型：{section_type}），其他段落保持不变。

【当前完整歌词】
{full_text}

【要重写的这一段】
{target_lines}

【改写要求】
{extra_inst}
- 风格：{style_label(style or payload.get("style"), mode)}（{guide}）
- 押韵方式：{RHYME_MODE_LABELS.get(resolve_rhyme_mode(style or payload.get("style"), mode), "偶数行押韵")}。{rhyme_rule}
- 行数与这一段接近（{len(target.get("lines", []))} 行左右），每行 4-20 字
- 不要出现老套句子：{_banned_cliche_text()}
- 如果这段是副歌（chorus），两句副歌必须逐字相同：新写法要同时用于所有副歌段落
- 仍然要贴合聊天素材（可参考）：{material[:600]}

输出 JSON：
{{"sections": [{{"type": "{section_type}", "lines": ["第一行", "..."]}}]}}
"""
    return system, user


def extract_rewritten_section(raw: str) -> Optional[List[str]]:
    """解析局部改写的返回：接受 {"sections":[...]} 或 {"lines":[...]} 或直接数组。"""
    obj = extract_json_object(raw)
    if obj is None:
        text = _strip_code_fence(raw)
        try:
            arr = json.loads(text)
        except json.JSONDecodeError:
            return None
        if isinstance(arr, list):
            obj = {"lines": arr}
        else:
            return None
    lines: List[str] = []
    if isinstance(obj.get("sections"), list):
        for sec in obj["sections"]:
            if isinstance(sec, dict):
                for x in sec.get("lines") or []:
                    if isinstance(x, str) and _clean_line(x):
                        lines.append(_clean_line(x))
    elif isinstance(obj.get("lines"), list):
        for x in obj["lines"]:
            if isinstance(x, str) and _clean_line(x):
                lines.append(_clean_line(x))
    return lines or None


def apply_section_rewrite(
    payload: Dict[str, Any], section_index: int, new_lines: List[str]
) -> Dict[str, Any]:
    """
    把新行应用到 payload：
    - 替换目标段
    - 如果目标段是副歌（chorus/hook），同步替换所有副歌段（保证两次副歌逐字一致）
    - 返回深拷贝后的新 payload
    """
    import copy

    new_payload = copy.deepcopy(payload)
    sections = new_payload.get("sections") or []
    if not (0 <= section_index < len(sections)):
        raise ValueError("section_index 超出范围")
    target_type = sections[section_index].get("type", "verse")
    sections[section_index]["lines"] = list(new_lines)
    if target_type in ("chorus", "hook"):
        for i, sec in enumerate(sections):
            if i != section_index and sec.get("type") == target_type:
                sec["lines"] = list(new_lines)
    return new_payload
