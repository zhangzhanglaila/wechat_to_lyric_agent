"""
Lyric Prompt Engine - 高质量歌词 / 诗歌生成

模块职责（2026-12 拆分后）：
- lyric_styles: 风格配置、押韵模式、few-shot 示例
- lyric_utils: JSON 提取、输出规范化、纯文本 / LRC 转换
- lyric_validation: 押韵 / 结构 / 套话 / 素材覆盖校验
- lyric_scoring: 透明规则质量评分
- 本文件：prompt 构建、生成主流程、LLM 评审与局部改写流程
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from backend.services.chat_parser import ChatSummary
from backend.services.lyric_scoring import evaluate_quality
from backend.services.lyric_styles import (
    BANNED_CLICHES,
    DEFAULT_STRUCTURE,
    FEWSHOT_BY_STYLE,
    FEWSHOT_FOLK,
    FEWSHOT_LYRIC,
    FEWSHOT_POEM,
    FEWSHOT_POP,
    FEWSHOT_RAP,
    POEM_STRUCTURE,
    RHYME_MODE_LABELS,
    RHYME_MODES,
    SECTION_ALIASES,
    SECTION_LABELS,
    STYLE_GUIDE,
    STYLE_LABELS,
    resolve_rhyme_mode,
    select_fewshot,
)
from backend.services.lyric_utils import (
    _clean_line,
    _fallback_title,
    _strip_code_fence,
    extract_hook,
    extract_json_object,
    flatten_sections,
    normalize_payload,
    normalize_section_type,
    to_lrc,
    to_plain_text,
)
from backend.services.lyric_validation import (
    check_rhyme,
    double_rhyme_rate,
    validate_payload,
)

__all__ = [
    "STYLE_LABELS", "STYLE_GUIDE", "SECTION_ALIASES", "SECTION_LABELS",
    "BANNED_CLICHES", "DEFAULT_STRUCTURE", "POEM_STRUCTURE",
    "RHYME_MODES", "RHYME_MODE_LABELS", "resolve_rhyme_mode",
    "FEWSHOT_LYRIC", "FEWSHOT_POEM", "FEWSHOT_RAP", "FEWSHOT_FOLK", "FEWSHOT_POP",
    "FEWSHOT_BY_STYLE", "select_fewshot",
    "build_material_block", "build_lyric_messages", "build_rewrite_prompt",
    "extract_json_object", "normalize_section_type", "normalize_payload",
    "flatten_sections", "to_plain_text", "to_lrc",
    "check_rhyme", "double_rhyme_rate", "validate_payload",
    "LyricResult", "generate_lyrics", "extract_partial_lines", "extract_hook",
    "build_judge_prompt", "parse_judge", "evaluate_quality",
    "REWRITE_SECTION_INSTRUCTIONS", "build_section_rewrite_messages",
    "extract_rewritten_section", "apply_section_rewrite",
]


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
