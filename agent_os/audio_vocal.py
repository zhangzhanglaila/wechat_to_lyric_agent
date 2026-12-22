"""
Vocal synthesis: formant-based singing synthesizer (local, deterministic) and optional
edge-tts speech mode.
"""
from __future__ import annotations

import math
import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np

from agent_os.audio_core import SR, STYLE_TTS_PARAMS, TTS_VOICE_MAP, resample_linear, save_wav, to_stereo
from agent_os.melody_generator import MelodySpec, pitch_to_midi

# ==================== 共振峰歌声合成 ====================

# 每个韵母的共振峰目标（Hz）：F1, F2, F3
_VOWEL_FORMANTS: Dict[str, Tuple[float, float, float]] = {
    "a": (900, 1300, 2700),
    "o": (600, 1000, 2600),
    "e": (550, 1250, 2600),
    "i": (320, 2600, 3200),
    "u": (380, 750, 2500),
    "v": (320, 2100, 2900),
    "n": (300, 1400, 2500),
}

# 声母分类（粗略）：爆破 / 擦音 / 塞擦 / 鼻音 / 边音 / 其它
_PLOSIVES = set("bdgptk")
_FRICATIVES = set("fshx")
_AFFRICATES = set("jqzc")
_NASALS = set("mn")
_LIQUIDS = set("lr")


def _vowel_of_syllable(char: str) -> str:
    """用 pypinyin 取韵母的首个元音，决定共振峰。"""
    try:
        from pypinyin import Style, lazy_pinyin

        finals = lazy_pinyin(char, style=Style.FINALS, strict=False)
        fin = finals[0] if finals else "a"
        for ch in fin:
            if ch in "aoeiuv":
                return ch
        return "e"
    except Exception:
        return "a"


def _initial_of_syllable(char: str) -> str:
    try:
        from pypinyin import Style, lazy_pinyin

        initials = lazy_pinyin(char, style=Style.INITIALS, strict=False)
        return initials[0] if initials else ""
    except Exception:
        return ""


def _formant_filter(signal: np.ndarray, sr: int, formants: Tuple[float, float, float]) -> np.ndarray:
    """
    并联二阶带通（Formant 滤波器），仅用 numpy 实现。
    对每个共振峰用二阶谐振器，按带宽衰减。
    """
    out = np.zeros_like(signal)
    weights = (1.0, 0.65, 0.35)
    bandwidths = (90.0, 120.0, 170.0)
    for f, bw, w in zip(formants, bandwidths, weights):
        r = math.exp(-math.pi * bw / sr)
        theta = 2 * math.pi * f / sr
        a1 = -2 * r * math.cos(theta)
        a2 = r * r
        b0 = (1 - r) * math.sqrt(1 - 2 * r * math.cos(2 * theta) + r * r)
        # 直接形式二阶 IIR，向量化不便，使用 scipy 若可用，否则循环
        try:
            from scipy.signal import lfilter

            y = lfilter([b0], [1.0, a1, a2], signal)
        except Exception:
            y = np.zeros_like(signal)
            y1 = y2 = 0.0
            x1 = x2 = 0.0
            for i in range(len(signal)):
                x = signal[i]
                v = b0 * x - a1 * y1 - a2 * y2
                y2, y1 = y1, v
                y[i] = v
        out += y * w
    return out


def _glottal_source(freq_curve: np.ndarray, sr: int) -> np.ndarray:
    """
    根据逐样本基频曲线生成声门脉冲源（带限锯齿波近似：sum sin(k*phi)/k）。
    相位通过积分基频得到，自然支持滑音/颤音。
    """
    phase = np.cumsum(freq_curve / sr) * 2 * np.pi
    source = np.zeros_like(phase)
    for k in range(1, 14):
        source += np.sin(k * phase) / (k ** 1.15)
    # 轻微气声
    rng = np.random.default_rng(12345)
    source += rng.standard_normal(len(source)) * 0.015
    return source


def synth_syllable(
    char: str,
    midi_note: int,
    duration: float,
    sr: int = SR,
    vibrato_depth: float = 0.012,
    vibrato_rate: float = 5.4,
    legato_from: Optional[float] = None,
) -> np.ndarray:
    """
    合成单个歌词字的歌声：
    声母（噪声/爆破/鼻音）+ 韵母（共振峰滤波的声门源）+ 滑音 + 颤音 + 包络。
    """
    total = max(1, int(duration * sr))
    target_freq = 440.0 * 2 ** ((midi_note - 69) / 12)

    # --- 声母时长 ---
    initial = _initial_of_syllable(char) if re.match(r"[一-鿿]", char) else ""
    consonant_sec = 0.0
    if initial in _PLOSIVES:
        consonant_sec = min(0.045, duration * 0.18)
    elif initial in _AFFRICATES:
        consonant_sec = min(0.06, duration * 0.22)
    elif initial in _FRICATIVES:
        consonant_sec = min(0.075, duration * 0.25)
    elif initial in _NASALS:
        consonant_sec = min(0.05, duration * 0.18)
    elif initial in _LIQUIDS:
        consonant_sec = min(0.04, duration * 0.15)
    c_len = int(consonant_sec * sr)
    v_len = total - c_len

    out = np.zeros(total)

    # --- 声母 ---
    if c_len > 0:
        rng = np.random.default_rng(abs(hash(char)) % (2 ** 32))
        noise = rng.standard_normal(c_len)
        env = np.linspace(0.2, 1.0, c_len) if initial not in _PLOSIVES else np.zeros(c_len)
        if initial in _PLOSIVES:
            burst = min(c_len, int(0.012 * sr))
            env[-burst:] = np.linspace(1.0, 0.0, burst)
        if initial in _NASALS:
            # 鼻音：低频嗡鸣而非纯噪声
            t = np.arange(c_len) / sr
            noise = 0.5 * np.sin(2 * np.pi * 250 * t) + 0.3 * noise
        elif initial in _LIQUIDS:
            t = np.arange(c_len) / sr
            noise = 0.35 * np.sin(2 * np.pi * target_freq * t) + 0.2 * noise
        # 擦音/塞擦做高通近似（一阶差分）
        if initial in _FRICATIVES or initial in _AFFRICATES or initial in _PLOSIVES:
            noise = np.diff(noise, prepend=0.0)
        out[:c_len] = noise * env * 0.22

    # --- 韵母：基频曲线（滑音 + 颤音）---
    if v_len > 0:
        t = np.arange(v_len) / sr
        freq_curve = np.full(v_len, target_freq)
        if legato_from and legato_from > 0 and v_len > int(0.06 * sr):
            glide = min(int(0.05 * sr), v_len // 3)
            start_f = 440.0 * 2 ** ((legato_from - 69) / 12)
            freq_curve[:glide] = np.linspace(start_f, target_freq, glide)
        # 颤音：延迟进入，尾部更明显
        vib_env = np.clip((t - 0.12) / 0.25, 0.0, 1.0)
        freq_curve = freq_curve * (1 + vibrato_depth * vib_env * np.sin(2 * np.pi * vibrato_rate * t))
        source = _glottal_source(freq_curve, sr)
        vowel = _vowel_of_syllable(char) if re.match(r"[一-鿿]", char) else "a"
        formants = _VOWEL_FORMANTS.get(vowel, _VOWEL_FORMANTS["a"])
        # 音高越高，共振峰略上移
        shift = 1.0 + max(-0.12, min(0.18, (midi_note - 60) * 0.012))
        voiced = _formant_filter(source, sr, tuple(f * shift for f in formants))
        # 加一点干声，避免过度滤波发闷
        voiced = voiced * 1.6 + source * 0.05
        peak = np.max(np.abs(voiced))
        if peak > 0:
            voiced = voiced / peak * 0.8
        # ADSR
        attack = min(int(0.015 * sr), v_len // 4)
        decay = min(int(0.06 * sr), v_len // 4)
        release = min(int(0.04 * sr), v_len // 3)
        env = np.ones(v_len) * 0.82
        if attack > 0:
            env[:attack] = np.linspace(0.0, 1.0, attack)
        if decay > 0 and attack + decay <= v_len:
            env[attack:attack + decay] = np.linspace(1.0, 0.82, decay)
        if release > 0:
            env[-release:] = np.linspace(0.82, 0.0, release)
        out[c_len:] += voiced * env

    return out


class VocalGenerator:
    """歌声合成：formant（本地共振峰歌声，默认）/ speech（edge-tts 朗读，可选）"""

    @staticmethod
    def _get_voice(emotion: str, voice_override: str = "") -> str:
        if voice_override:
            return voice_override
        for key, voice in TTS_VOICE_MAP.items():
            if key in (emotion or "").lower():
                return voice
        return TTS_VOICE_MAP["default"]

    @staticmethod
    def _get_tts_params(style: str) -> dict:
        for key, params in STYLE_TTS_PARAMS.items():
            if key in (style or "").lower():
                return params
        return STYLE_TTS_PARAMS["default"]

    @staticmethod
    async def generate_synth_singing(
        melody: MelodySpec,
        lyrics: str = "",
        emotion: str = "",
        style: str = "",
        output_dir: str = "",
        sr: int = SR,
    ) -> str:
        """
        共振峰歌声合成主入口：逐字按旋律音高/起拍合成，严格对齐伴奏时间轴。
        返回 WAV 路径（长度 = melody.duration_seconds）。
        """
        if not output_dir:
            import tempfile

            output_dir = tempfile.mkdtemp(prefix="sing_vocal_")
        os.makedirs(output_dir, exist_ok=True)

        beat_sec = melody.beat_seconds
        total_sec = max(melody.duration_seconds, max((n.start_beat + n.duration for n in melody.notes), default=0) * beat_sec) + 0.5
        buffer = np.zeros(int(total_sec * sr) + sr // 10)

        notes = [n for n in melody.notes if not n.is_rest and n.lyric]
        prev_midi: Optional[int] = None
        prev_end_sample = -10 ** 9
        for n in notes:
            start = int(n.start_beat * beat_sec * sr)
            dur = max(0.08, n.duration * beat_sec * 0.95)
            legato = prev_midi if (0 <= start - prev_end_sample < int(0.08 * sr)) else None
            audio = synth_syllable(n.lyric, n.midi or pitch_to_midi(n.pitch), dur, sr=sr, legato_from=legato)
            end = min(len(buffer), start + len(audio))
            if start < len(buffer) and end > start:
                buffer[start:end] += audio[: end - start]
            prev_midi = n.midi or pitch_to_midi(n.pitch)
            prev_end_sample = start + len(audio)

        # 整体软限幅 + 归一
        peak = np.max(np.abs(buffer)) if buffer.size else 0.0
        if peak > 0:
            buffer = np.tanh(buffer / max(peak, 1e-6) * 1.2) * 0.82

        out_path = os.path.join(output_dir, "vocal_synth.wav")
        # 人声居中（立体声容器，便于与立体声伴奏直接混合）
        save_wav(to_stereo(buffer, 0.0), out_path, sr)
        return out_path

    @staticmethod
    async def generate_singing_vocals(
        melody: MelodySpec,
        lyrics: str = "",
        emotion: str = "",
        style: str = "",
        voice_override: str = "",
        output_dir: str = "",
    ) -> str:
        """
        兼容旧调用名：默认走共振峰歌声合成（本地、确定性）。
        """
        return await VocalGenerator.generate_synth_singing(
            melody, lyrics, emotion, style, output_dir=output_dir
        )

    @staticmethod
    async def generate_speech_lines(
        lyrics: str,
        emotion: str = "",
        style: str = "",
        voice_override: str = "",
        output_dir: str = "",
    ) -> str:
        """
        可选：edge-tts 逐行朗读（对照用）。网络不可用时抛出异常，由上层回退。
        """
        import edge_tts  # noqa: F401  延迟导入，未安装时直接失败

        if not output_dir:
            import tempfile

            output_dir = tempfile.mkdtemp(prefix="sing_speech_")
        os.makedirs(output_dir, exist_ok=True)
        voice = VocalGenerator._get_voice(emotion, voice_override)
        rate = VocalGenerator._get_tts_params(style).get("rate", "+10%")
        lines = [x.strip() for x in re.sub(r"【[^】]*】", "", lyrics or "").splitlines() if x.strip()]
        if not lines:
            raise ValueError("没有可朗读的歌词")
        segs: List[np.ndarray] = []
        import tempfile

        for i, line in enumerate(lines):
            mp3_path = os.path.join(output_dir, f"line_{i:02d}.mp3")
            communicate = edge_tts.Communicate(line, voice, rate=rate)
            await communicate.save(mp3_path)
            from pydub import AudioSegment

            seg = AudioSegment.from_file(mp3_path)
            sr = seg.frame_rate
            arr = np.array(seg.get_array_of_samples(), dtype=np.float64) / 32768.0
            if seg.channels > 1:
                arr = arr.reshape(-1, seg.channels).mean(axis=1)
            arr = resample_linear(arr, sr, SR)
            segs.append(arr)
            segs.append(np.zeros(int(0.15 * SR)))
        combined = np.concatenate(segs) if segs else np.zeros(SR)
        out_path = os.path.join(output_dir, "vocal_speech.wav")
        save_wav(combined, out_path, SR)
        return out_path
