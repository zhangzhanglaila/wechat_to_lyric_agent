"""
Melody Generator - 确定性旋律生成

替掉旧版的「LLM 输出音符文本 + random 游走」：
- 固定随机种子（由歌词 + 风格哈希决定），同一输入永远得到同一旋律
- 段落动机（motif）：主歌 A / 副歌 B / 桥段 C 各自有固定轮廓，重复段落复用同一动机
- 和弦进行使用正确的三和弦（旧版根音有调性错误）
- 每个歌词字对应一个音符，标点对应休止；输出带绝对起拍时间（start_beat）
- 整曲包含前奏 / 段落间过门 / 尾奏，小节边界对齐 4/4
"""
from __future__ import annotations

import hashlib
import math
import random
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List, Optional

# ==================== 数据结构 ====================


@dataclass
class NoteSpec:
    pitch: str          # "C4" / "REST"
    duration: float     # 拍
    lyric: str = ""
    start_beat: float = 0.0
    section: str = "verse"
    midi: int = 0
    tone: int = 0      # 普通话声调 1-4（0=轻声/非汉字）

    @property
    def is_rest(self) -> bool:
        return self.pitch.upper() == "REST"


@dataclass
class MelodySpec:
    key: str = "C_major"
    bpm: int = 90
    time_sig: str = "4/4"
    notes: List[NoteSpec] = field(default_factory=list)
    sections: List[Dict] = field(default_factory=list)
    chords: List[int] = field(default_factory=list)
    total_beats: float = 0.0
    prelude_beats: float = 8.0
    outro_beats: float = 4.0
    seed: str = ""

    @property
    def beat_seconds(self) -> float:
        return 60.0 / max(1, self.bpm)

    @property
    def duration_seconds(self) -> float:
        return self.total_beats * self.beat_seconds


@dataclass
class MusicStyle:
    """唱歌引擎需要的风格参数（不依赖旧 art_layer）。"""
    name: str = "抖音伤感"
    key: str = "C_major"
    bpm: int = 90
    lyric_density: str = "short"   # short / medium / long
    melody_pattern: str = "smooth"  # jump / smooth / flat


# ==================== 音阶与和弦 ====================

SCALES: Dict[str, List[str]] = {
    "C_major": ["C4", "D4", "E4", "F4", "G4", "A4", "B4", "C5", "D5", "E5"],
    "A_minor": ["A3", "B3", "C4", "D4", "E4", "F4", "G4", "A4", "B4", "C5"],
    "G_major": ["G3", "A3", "B3", "C4", "D4", "E4", "F#4", "G4", "A4", "B4"],
    "E_minor": ["E3", "F#3", "G3", "A3", "B3", "C4", "D4", "E4", "F#4", "G4"],
    "F_major": ["F3", "G3", "A3", "Bb3", "C4", "D4", "E4", "F4", "G4", "A4"],
    "D_minor": ["D3", "E3", "F3", "G3", "A3", "Bb3", "C4", "D4", "E4", "F4"],
}

# 每个调性一条四小节循环的和弦进行（根音三和弦，MIDI 编号）
CHORD_PROGRESSIONS: Dict[str, List[List[int]]] = {
    # I – V – vi – IV
    "C_major": [[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]],
    # i – VI – III – VII
    "A_minor": [[57, 60, 64], [53, 57, 60], [60, 64, 67], [55, 59, 62]],
    # I – V – vi – IV
    "G_major": [[55, 59, 62], [50, 54, 57], [52, 55, 59], [48, 52, 55]],
    # i – VI – III – VII
    "E_minor": [[52, 55, 59], [48, 52, 55], [55, 59, 62], [50, 54, 57]],
    # I – V – vi – IV
    "F_major": [[53, 57, 60], [48, 52, 55], [50, 53, 57], [46, 50, 53]],
    # i – VI – III – VII
    "D_minor": [[50, 53, 57], [46, 50, 53], [53, 57, 60], [48, 52, 55]],
}

NOTE_TO_MIDI = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8,
    "A": 9, "A#": 10, "Bb": 10, "B": 11,
}

PUNCTUATION = set("，。！？、；：\"\"''《》（）()…—~～,.!?;: \t")


def pitch_to_midi(pitch: str) -> int:
    if pitch.upper() == "REST":
        return 0
    match = re.match(r"^([A-G][#b]?)(\d)$", pitch)
    if not match:
        return 60
    note_name, octave = match.groups()
    return (int(octave) + 1) * 12 + NOTE_TO_MIDI[note_name]


def midi_to_pitch(midi: int) -> str:
    if midi <= 0:
        return "REST"
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    return f"{names[midi % 12]}{midi // 12 - 1}"


def get_scale_for_emotion(emotion: str) -> str:
    mapping = {
        "sad": "A_minor", "sadness": "A_minor", "regret": "A_minor",
        "nostalgic": "G_major", "nostalgia": "G_major",
        "joy": "C_major", "warmth": "C_major",
        "anger": "E_minor",
        "loneliness": "D_minor",
        "hope": "F_major",
    }
    low = (emotion or "").lower()
    for key, scale in mapping.items():
        if key in low:
            return scale
    return "C_major"


# ==================== 歌词结构解析 ====================


def parse_lyrics_sections(lyrics: str) -> List[Dict]:
    """
    把歌词文本拆成段落：
    - 支持纯文本（每行一句）或 {sections:[...]} JSON 字符串
    - 支持 【主歌】/【Hook】 标记
    """
    import json

    text = (lyrics or "").strip()
    if text.startswith("{"):
        try:
            obj = json.loads(text)
            if isinstance(obj, dict) and isinstance(obj.get("sections"), list):
                return _normalize_sections(obj["sections"])
        except (json.JSONDecodeError, ValueError):
            pass

    from backend.services.lyric_engine import normalize_section_type

    sections: List[Dict] = []
    current_type = "verse"
    current_lines: List[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        marker = re.match(r"^[【\[]([^】\]]{1,10})[】\]]\s*(.*)$", line)
        if marker:
            if current_lines:
                sections.append({"type": current_type, "lines": current_lines})
                current_lines = []
            current_type = normalize_section_type(marker.group(1))
            rest = marker.group(2).strip()
            if rest:
                current_lines.append(rest)
            continue
        current_lines.append(line)
    if current_lines:
        sections.append({"type": current_type, "lines": current_lines})
    if not sections:
        sections = [{"type": "verse", "lines": [x for x in text.splitlines() if x.strip()]}]
    return [s for s in sections if s["lines"]]


def _normalize_sections(raw_sections: List) -> List[Dict]:
    from backend.services.lyric_engine import normalize_section_type

    out: List[Dict] = []
    for item in raw_sections:
        if not isinstance(item, dict):
            continue
        lines = item.get("lines") or []
        if isinstance(lines, str):
            lines = [lines]
        lines = [str(x).strip() for x in lines if str(x).strip()]
        if lines:
            out.append({"type": normalize_section_type(item.get("type") or item.get("section")), "lines": lines})
    return out


def _split_syllables(line: str) -> List[str]:
    """一行歌词拆成「字」序列（去掉标点与空格）。"""
    return [c for c in line.strip() if c not in PUNCTUATION and not c.isspace()]


# ==================== 动机与旋律 ====================


def _seed_for(lyrics: str, style: MusicStyle) -> str:
    payload = f"{lyrics}|{style.name}|{style.bpm}|{style.key}|{style.melody_pattern}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@lru_cache(maxsize=4096)
def _tone_of_char(char: str) -> int:
    """返回汉字的普通话声调 1-4；轻声/非汉字返回 0。"""
    if not re.match(r"[一-鿿]", char):
        return 0
    try:
        from pypinyin import Style, lazy_pinyin

        tones = lazy_pinyin(char, style=Style.TONE3, strict=False)
        if not tones:
            return 0
        m = re.search(r"([1-4])$", tones[0])
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def _apply_tone_contour(scale: List[str], idx: int, tone: int, prev_idx: Optional[int]) -> int:
    """
    轻量「依字行腔」：
    - 3 声（上声）/ 4 声（去声）倾向下行或回落到低音
    - 1 声（阴平）/ 2 声（阳平）倾向上行或保持
    只在当前候选 ±1 个音级内调整，不破坏和弦骨架与重复段一致性。
    """
    n = len(scale)
    if n <= 1 or tone not in (1, 2, 3, 4):
        return idx
    if tone in (3, 4):
        if prev_idx is not None and idx > prev_idx and idx - 1 >= 0:
            return idx - 1
        if prev_idx is not None and idx == prev_idx and idx > 0:
            return idx - 1
        if prev_idx is not None and idx < prev_idx and idx - 1 >= 0:
            return idx - 1
    else:  # 1 / 2 声
        if prev_idx is not None and idx < prev_idx and idx + 1 < n:
            return idx + 1
        if prev_idx is not None and idx == prev_idx and idx + 1 < n:
            return idx + 1
    return idx


def _section_motif(section_type: str, scale: List[str], rng: random.Random, pattern: str) -> List[int]:
    """生成段落动机：返回相对轮廓（音级步进），同类型段落复用。"""
    if section_type in ("chorus", "hook"):
        contour = [1, 1, 2, -1, 1, -2, 1, 0, 2, -1, 1, -1, 0, 1, -1, 0]
        base = len(scale) // 2
    elif section_type == "pre_hook":
        contour = [0, 1, 1, 2, 1, 0, 2, -1]
        base = len(scale) // 2 - 1
    elif section_type == "verse":
        contour = [0, 1, 1, -1, 1, 1, -1, 0, 1, -1, 1, 0, -1, 1, 0, -1]
        base = max(1, len(scale) // 2 - 2)
    elif section_type == "bridge":
        contour = [2, -1, -2, 1, 1, -1, 2, -2]
        base = len(scale) // 2
    else:  # intro / outro
        contour = [0, 1, 2, 1, 0, -1, 0, 1]
        base = max(0, len(scale) // 2 - 1)

    jump_power = {"jump": 2, "smooth": 1, "flat": 1}.get(pattern, 1)
    motif: List[int] = []
    idx = base
    for step in contour:
        delta = int(step * jump_power) if step > 0 else -((-step) * jump_power) if step < 0 else 0
        if pattern == "flat" and abs(delta) > 1:
            delta = 0
        if pattern == "jump" and delta == 0 and rng.random() < 0.3:
            delta = rng.choice([-2, 2])
        idx = max(0, min(len(scale) - 1, idx + delta))
        motif.append(idx)
    return motif


def _chord_tone_idx(scale: List[str], chord: List[int], idx: int) -> int:
    """把动机里的索引吸附到当前和弦音（强拍更稳）。"""
    chord_pcs = {c % 12 for c in chord}
    for offset in (0, 1, -1, 2, -2):
        cand = idx + offset
        if 0 <= cand < len(scale) and pitch_to_midi(scale[cand]) % 12 in chord_pcs:
            return cand
    return idx


def _durations_for_line(char_count: int, density: str, rng: random.Random) -> List[float]:
    """给一行里的每个字分配时值（拍）。"""
    base = {"short": 0.5, "medium": 0.75, "long": 1.0}.get(density, 0.5)
    if char_count <= 0:
        return []
    durations: List[float] = []
    for i in range(char_count):
        d = base
        # 行尾长音
        if i == char_count - 1:
            d = 2.0 if density == "short" else 1.5
        elif char_count >= 4 and i == char_count - 2:
            d = min(1.0, base + 0.25)
        durations.append(d)
    # 规整到 0.25 拍网格
    return [max(0.25, round(d * 4) / 4) for d in durations]


def generate_melody(
    lyrics: str,
    style: Optional[MusicStyle] = None,
    emotion: str = "",
    seed: Optional[str] = None,
) -> MelodySpec:
    """
    生成完整旋律（确定性）。

    - 每个字一个音符，休止符与标点按半拍处理
    - 段落动机：同类型段落（如两次副歌）复用完全相同的旋律轮廓，歌词字数不同时截断/循环
    - 前奏 2 小节 + 段落间 1 拍过门 + 尾奏 1 小节
    """
    style = style or MusicStyle()
    key = style.key or get_scale_for_emotion(emotion)
    scale = SCALES.get(key, SCALES["C_major"])
    chords = CHORD_PROGRESSIONS.get(key, CHORD_PROGRESSIONS["C_major"])
    seed_str = seed or _seed_for(lyrics, style)
    rng = random.Random(seed_str)

    sections = parse_lyrics_sections(lyrics)
    if not sections:
        raise ValueError("没有解析到任何歌词行")

    # 为每种段落类型生成固定动机（副歌等高音区动机）
    motifs: Dict[str, List[int]] = {}
    for sec in sections:
        sec_type = sec["type"]
        if sec_type not in motifs:
            motifs[sec_type] = _section_motif(sec_type, scale, rng, style.melody_pattern)

    notes: List[NoteSpec] = []
    section_meta: List[Dict] = []
    beat = 0.0

    # 前奏：8 拍（2 小节）
    prelude_beats = 8.0
    beat = prelude_beats

    for sec_index, sec in enumerate(sections):
        sec_type = sec["type"]
        motif = motifs[sec_type]
        # 段落起点对齐到半拍网格，保证重复段落具有相同的相对节奏
        beat = math.ceil(beat * 2) / 2
        start_beat = beat
        line_note_counts: List[int] = []
        added = 0

        for line in sec["lines"]:
            beat = math.ceil(beat * 2) / 2
            chars = _split_syllables(line)
            if not chars:
                continue
            durations = _durations_for_line(len(chars), style.lyric_density, rng)
            prev_idx_in_line: Optional[int] = None
            # 按实际拍位确定和弦
            for i, ch in enumerate(chars):
                current_beat = beat + sum(durations[:i])
                # 段落相对拍位：保证重复段落（如两次副歌）得到完全相同的旋律
                rel_beat = current_beat - start_beat
                bar = int(rel_beat // 4)
                chord = chords[bar % len(chords)]
                m_idx = motif[added % len(motif)]
                # 行首 / 偶数拍吸附和弦音
                if i == 0 or abs(rel_beat % 4) < 0.01 or abs(rel_beat % 2) < 0.01:
                    m_idx = _chord_tone_idx(scale, chord, m_idx)
                # 依字行腔：按字的声调微调旋律走向
                tone = _tone_of_char(ch)
                m_idx = _apply_tone_contour(scale, m_idx, tone, prev_idx_in_line)
                prev_idx_in_line = m_idx
                pitch = scale[m_idx]
                notes.append(
                    NoteSpec(
                        pitch=pitch,
                        duration=durations[i],
                        lyric=ch,
                        start_beat=current_beat,
                        section=sec_type,
                        midi=pitch_to_midi(pitch),
                        tone=tone,
                    )
                )
                added += 1
                line_note_counts.append(len(chars))

            line_beats = sum(durations)
            beat += line_beats
            # 行尾休止 0.5 拍，让换气自然
            notes.append(
                NoteSpec(
                    pitch="REST",
                    duration=0.5,
                    lyric="",
                    start_beat=beat,
                    section=sec_type,
                    midi=0,
                )
            )
            beat += 0.5

        section_meta.append(
            {
                "index": sec_index,
                "type": sec_type,
                "start_beat": start_beat,
                "end_beat": beat,
                "lines": sec["lines"],
            }
        )
        # 段落间过门 1 拍
        if sec_index < len(sections) - 1:
            notes.append(
                NoteSpec(pitch="REST", duration=1.0, lyric="", start_beat=beat, section=sec_type, midi=0)
            )
            beat += 1.0

    # 尾奏 1 小节（4 拍）
    outro_beats = 4.0
    total_beats = beat + outro_beats

    return MelodySpec(
        key=key,
        bpm=style.bpm,
        time_sig="4/4",
        notes=notes,
        sections=section_meta,
        chords=[c for chord in chords for c in chord],
        total_beats=total_beats,
        prelude_beats=prelude_beats,
        outro_beats=outro_beats,
        seed=seed_str,
    )
