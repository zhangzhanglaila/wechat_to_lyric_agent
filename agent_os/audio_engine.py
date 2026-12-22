"""
Audio Engine v2 - MIDI 编曲 + 共振峰歌声合成 + 混音母带

重构要点（针对旧版“带音调的朗读”问题）：
1. 伴奏：主旋律 + 和弦铺底 + 贝斯 + 轻鼓点，前奏/过门/尾奏齐全，按小节对齐
2. 歌声：本地共振峰歌声合成器（不依赖网络）
   - 按拼音韵母选择元音共振峰 F1/F2/F3，逐字发声
   - 声母做噪声/爆破处理，带连音滑音、颤音、气声
   - 每个歌词字严格落在旋律音符的音高与起拍上 → 真正“唱”出来
3. 混音：人声严格按前奏偏移对齐到伴奏时间轴，软限幅 + 响度归一
4. 可选 edge-tts 朗读模式（speech）作为对照，网络不可用时自动回退
"""
from __future__ import annotations

import logging
import math
import os
import re
import wave
from typing import Dict, List, Optional, Tuple

import numpy as np

from agent_os.melody_generator import (
    CHORD_PROGRESSIONS,
    MelodySpec,
    pitch_to_midi,
)

logger = logging.getLogger(__name__)

# ==================== 配置 ====================

SOUNDFONT_URL = "https://www.synthfont.com/TimGM6mb.sf2"
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SOUNDFONT_PATH = os.path.join(_PROJECT_ROOT, "assets", "soundfonts", "TimGM6mb.sf2")
SING_OUTPUT_DIR = os.path.join(_PROJECT_ROOT, "output", "sing")


def _resolve_setting_path(value: str, default_rel: str) -> str:
    """把配置里的相对路径解析到项目根目录。"""
    p = value or default_rel
    return p if os.path.isabs(p) else os.path.join(_PROJECT_ROOT, p)


def get_soundfont_path() -> str:
    """统一从 backend.config（含 .env）读取 soundfont 路径；配置不可用时回退默认值。"""
    try:
        from backend.config import get_settings

        return str(get_settings().soundfont_path_resolved)
    except Exception:
        env_path = os.getenv("SOUNDFONT_PATH")
        return _resolve_setting_path(env_path, os.path.join("assets", "soundfonts", "TimGM6mb.sf2")) if env_path else DEFAULT_SOUNDFONT_PATH


def get_sing_output_dir() -> str:
    """统一从 backend.config（含 .env）读取输出目录；配置不可用时回退默认值。"""
    try:
        from backend.config import get_settings

        return str(get_settings().sing_output_path)
    except Exception:
        env_path = os.getenv("SING_OUTPUT_DIR")
        return _resolve_setting_path(env_path, os.path.join("output", "sing")) if env_path else SING_OUTPUT_DIR

# 可选：edge-tts 声音映射（仅 speech 模式 / 用户显式选择时使用）
TTS_VOICE_MAP = {
    "default": "zh-CN-XiaoxiaoNeural",
    "sad": "zh-CN-XiaoxiaoNeural",
    "nostalgic": "zh-CN-XiaoxiaoNeural",
    "joy": "zh-CN-XiaoxiaoNeural",
    "anger": "zh-CN-YunyangNeural",
    "warmth": "zh-CN-XiaoxiaoNeural",
    "loneliness": "zh-CN-XiaoxiaoNeural",
    "hope": "zh-CN-XiaoxiaoNeural",
    "regret": "zh-CN-XiaoxiaoNeural",
}

STYLE_TTS_PARAMS = {
    "douyin_sad": {"rate": "+10%"},
    "rap": {"rate": "+25%"},
    "emo_pop": {"rate": "+15%"},
    "heartbreak": {"rate": "+8%"},
    "folk": {"rate": "+5%"},
    "jay_chou": {"rate": "+10%"},
    "pop": {"rate": "+12%"},
    "default": {"rate": "+10%"},
}

# 默认采样率（44.1kHz 立体声）
SR = 44100


def _ensure_output_dir() -> None:
    os.makedirs(get_sing_output_dir(), exist_ok=True)


# ==================== 通用音频工具 ====================


def save_wav(audio: np.ndarray, path: str, sample_rate: int = SR) -> str:
    """保存 float 数组为 16-bit WAV。支持一维（单声道）或 (N, 2) 立体声。"""
    audio = np.asarray(audio, dtype=np.float64)
    if audio.ndim == 1:
        audio = audio[:, None]
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 1.0:
        audio = audio / peak
    pcm = np.clip(audio * 32767.0, -32768, 32767).astype(np.int16)
    channels = pcm.shape[1]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with wave.open(path, "w") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return path


def load_wav_stereo(path: str) -> Tuple[np.ndarray, int]:
    """读取 WAV 为 (N, 2) float64 立体声（单声道文件自动复制到左右声道）。"""
    with wave.open(path, "rb") as wf:
        channels = wf.getnchannels()
        width = wf.getsampwidth()
        sr = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    if width != 2:
        raise ValueError("仅支持 16-bit WAV")
    data = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32768.0
    if channels == 1:
        data = data.reshape(-1, 1)
        data = np.repeat(data, 2, axis=1)
    elif channels == 2:
        data = data.reshape(-1, 2)
    else:
        data = data.reshape(-1, channels)
        mono = data.mean(axis=1, keepdims=True)
        data = np.repeat(mono, 2, axis=1)
    return data, sr


def load_wav_mono(path: str) -> Tuple[np.ndarray, int]:
    """读取 WAV 为 mono float64（兼容旧接口）。"""
    data, sr = load_wav_stereo(path)
    return data.mean(axis=1), sr


def to_stereo(audio: np.ndarray, pan: float = 0.0) -> np.ndarray:
    """一维或 (N, 2) 音频转成立体声；pan 为 -1(左) ~ +1(右)，等功率声像。"""
    audio = np.asarray(audio, dtype=np.float64)
    if audio.ndim == 2 and audio.shape[1] == 2:
        return audio
    mono = audio.reshape(-1, audio.shape[-1]) if audio.ndim == 2 else audio
    if mono.ndim == 2:
        mono = mono.mean(axis=1)
    angle = (max(-1.0, min(1.0, pan)) + 1.0) * math.pi / 4.0
    left = mono * math.cos(angle) * math.sqrt(2.0) * 0.70710678
    right = mono * math.sin(angle) * math.sqrt(2.0) * 0.70710678
    return np.stack([left, right], axis=1)


def resample_linear(audio: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or audio.size == 0:
        return audio
    if audio.ndim == 2:
        return np.stack(
            [resample_linear(audio[:, ch], src_sr, dst_sr) for ch in range(audio.shape[1])], axis=1
        )
    new_len = max(1, int(round(len(audio) * dst_sr / src_sr)))
    x_old = np.linspace(0, 1, len(audio), endpoint=False)
    x_new = np.linspace(0, 1, new_len, endpoint=False)
    return np.interp(x_new, x_old, audio)


# ==================== MIDI 编曲 ====================


class MidiSynthesizer:
    """旋律 + 和弦 + 贝斯 + 鼓 → MIDI → 立体声音频

    - 段落能量：intro 轻 / verse 中 / pre_hook 渐强 / chorus 满 / outro 收
    - 编曲声像：主旋律居中、铺底左右展开(-0.35)、贝斯居中、鼓组居中
    - 渲染：FluidSynth(立体声) → pretty_midi 分轨渲染(含 numpy 鼓组) → numpy 回退
    """

    # 段落能量系数
    ENERGY = {
        "intro": 0.55,
        "verse": 0.72,
        "pre_hook": 0.85,
        "chorus": 1.0,
        "hook": 1.0,
        "bridge": 0.62,
        "outro": 0.42,
    }

    @staticmethod
    def _section_at(melody: MelodySpec, beat: float) -> str:
        if beat < melody.prelude_beats - 0.01:
            return "intro"
        if beat >= melody.total_beats - melody.outro_beats - 0.01:
            return "outro"
        for sec in getattr(melody, "sections", []) or []:
            if sec.get("start_beat", 0) - 0.01 <= beat < sec.get("end_beat", 0) - 0.01:
                return sec.get("type", "verse")
        return "verse"

    @staticmethod
    def melody_to_midi(melody: MelodySpec, output_path: str) -> str:
        import mido

        mid = mido.MidiFile(ticks_per_beat=480)
        tpb = mid.ticks_per_beat

        def beat_to_tick(beat: float) -> int:
            return max(0, int(round(beat * tpb)))

        def build_track(program: Optional[int], channel: int, events: List[Tuple[float, str, int, int]]) -> mido.MidiTrack:
            track = mido.MidiTrack()
            if program is not None:
                track.append(mido.Message("program_change", program=program, channel=channel, time=0))
            events = sorted(events, key=lambda e: (e[0], 0 if e[1] == "off" else 1))
            last_tick = 0
            for beat, kind, note, vel in events:
                tick = beat_to_tick(beat)
                delta = max(0, tick - last_tick)
                last_tick = tick
                if kind == "on":
                    track.append(mido.Message("note_on", note=note, velocity=max(1, min(127, int(vel))), channel=channel, time=delta))
                else:
                    track.append(mido.Message("note_off", note=note, velocity=0, channel=channel, time=delta))
            return track

        tempo_track = mido.MidiTrack()
        tempo_track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(melody.bpm), time=0))
        tempo_track.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
        mid.tracks.append(tempo_track)

        # --- 主旋律（力度随段落能量变化）---
        lead_events: List[Tuple[float, str, int, int]] = []
        for n in melody.notes:
            if n.is_rest:
                continue
            midi_num = n.midi or pitch_to_midi(n.pitch)
            if midi_num <= 0:
                continue
            energy = MidiSynthesizer.ENERGY.get(n.section, 0.75)
            vel = 78 + 30 * energy
            start = n.start_beat
            end = start + n.duration * 0.92
            lead_events.append((start, "on", midi_num, vel))
            lead_events.append((end, "off", midi_num, 0))
        mid.tracks.append(build_track(program=0, channel=0, events=lead_events))

        # --- 和弦铺底 ---
        chord_prog = CHORD_PROGRESSIONS.get(melody.key, CHORD_PROGRESSIONS["C_major"])
        total_beats = melody.total_beats or max((n.start_beat + n.duration for n in melody.notes), default=8.0)
        pad_events: List[Tuple[float, str, int, int]] = []
        bars = int(math.ceil(total_beats / 4.0))
        for bar in range(bars):
            triad = chord_prog[bar % len(chord_prog)]
            bar_start = bar * 4.0
            bar_len = min(4.0, total_beats - bar_start)
            energy = MidiSynthesizer.ENERGY.get(MidiSynthesizer._section_at(melody, bar_start), 0.75)
            pad_vel = 40 + 24 * energy
            for note in triad:
                note = note - 12 if note - 12 >= 36 else note
                pad_events.append((bar_start, "on", note, pad_vel))
                pad_events.append((bar_start + bar_len * 0.96, "off", note, 0))
        mid.tracks.append(build_track(program=89, channel=1, events=pad_events))

        # --- 贝斯 ---
        bass_events: List[Tuple[float, str, int, int]] = []
        for bar in range(bars):
            triad = chord_prog[bar % len(chord_prog)]
            root = triad[0] - 24
            fifth = triad[2] - 24
            while root < 28:
                root += 12
            while fifth < 28:
                fifth += 12
            bar_start = bar * 4.0
            bar_len = min(4.0, total_beats - bar_start)
            energy = MidiSynthesizer.ENERGY.get(MidiSynthesizer._section_at(melody, bar_start), 0.75)
            bass_vel = 52 + 28 * energy
            bass_events.append((bar_start, "on", root, bass_vel))
            bass_events.append((bar_start + bar_len * 0.45, "off", root, 0))
            bass_events.append((bar_start + bar_len * 0.5, "on", fifth, bass_vel - 8))
            bass_events.append((bar_start + bar_len * 0.95, "off", fifth, 0))
        mid.tracks.append(build_track(program=33, channel=2, events=bass_events))

        # --- 鼓组（按段落能量编排）---
        drum_events: List[Tuple[float, str, int, int]] = []
        last_chorus_bar = max(
            (bar for bar in range(bars)
             if MidiSynthesizer._section_at(melody, bar * 4.0) == "chorus"),
            default=-1,
        )
        for bar in range(bars):
            bar_start = bar * 4.0
            if bar_start + 4.0 > total_beats - melody.outro_beats + 0.01:
                continue  # 尾奏不打鼓
            sec = MidiSynthesizer._section_at(melody, bar_start)
            energy = MidiSynthesizer.ENERGY.get(sec, 0.75)
            if sec == "intro":
                # 前奏：仅弱拍踩镲，建立律动
                for h in (1.0, 3.0):
                    drum_events.append((bar_start + h, "on", 42, 28))
                    drum_events.append((bar_start + h + 0.05, "off", 42, 0))
                continue
            if sec == "pre_hook":
                # 预副歌：底鼓渐强，引导进入副歌
                step = 4.0 / 8.0
                for k in range(8):
                    vel = 38 + k * 5
                    drum_events.append((bar_start + k * step, "on", 36, vel))
                    drum_events.append((bar_start + k * step + 0.08, "off", 36, 0))
                continue

            # verse / chorus / bridge
            kick_vel = 78 + 18 * energy
            snare_vel = 54 + 22 * energy
            hat_vel = 30 + 16 * energy
            is_chorus = sec in ("chorus", "hook")
            # 底鼓
            kick_beats = (0.0, 2.0) + ((2.5,) if is_chorus else ())
            for b in kick_beats:
                drum_events.append((bar_start + b, "on", 36, kick_vel))
                drum_events.append((bar_start + b + 0.1, "off", 36, 0))
            # 军鼓
            snare_beats = (1.0, 3.0) if not is_chorus else (1.0, 3.0)
            for b in snare_beats:
                drum_events.append((bar_start + b, "on", 38, snare_vel))
                drum_events.append((bar_start + b + 0.1, "off", 38, 0))
            # 踩镲
            hat_div = 0.5 if is_chorus else 1.0
            for k in range(int(4.0 / hat_div)):
                b = k * hat_div
                if is_chorus and k % 2 == 1:
                    drum_events.append((bar_start + b, "on", 46, hat_vel))  # 开镲
                    drum_events.append((bar_start + b + 0.12, "off", 46, 0))
                else:
                    drum_events.append((bar_start + b, "on", 42, hat_vel))
                    drum_events.append((bar_start + b + 0.05, "off", 42, 0))
            # 副歌每 4 小节加一个过门
            if is_chorus and (bar - last_chorus_bar) % 4 == 0:
                for k, offset in enumerate((3.25, 3.5, 3.75)):
                    drum_events.append((bar_start + offset, "on", 38, 60 + k * 12))
                    drum_events.append((bar_start + offset + 0.06, "off", 38, 0))
        mid.tracks.append(build_track(program=None, channel=9, events=drum_events))

        end_track = mido.MidiTrack()
        end_track.append(mido.MetaMessage("end_of_track", time=beat_to_tick(total_beats)))
        mid.tracks.append(end_track)

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        mid.save(output_path)
        return output_path

    @staticmethod
    def midi_to_audio(midi_path: str, output_path: str, soundfont: str = "") -> str:
        """MIDI 转音频：FluidSynth+Soundfont → pretty_midi 分轨合成 → numpy 波形回退。"""
        sf_path = soundfont or get_soundfont_path()
        try:
            return MidiSynthesizer._synth_with_fluidsynth(midi_path, output_path, sf_path)
        except Exception as e:
            logger.warning("FluidSynth 不可用（%s），回退 pretty_midi 合成", e)
        try:
            return MidiSynthesizer._synth_with_pretty_midi(midi_path, output_path)
        except Exception as e:
            logger.warning("pretty_midi 合成失败（%s），回退 numpy 波形", e)
        return MidiSynthesizer._synth_with_numpy(midi_path, output_path)

    @staticmethod
    def _synth_with_fluidsynth(midi_path: str, output_path: str, soundfont: str) -> str:
        import pretty_midi

        if not os.path.exists(soundfont):
            raise FileNotFoundError(f"Soundfont not found: {soundfont}")
        midi = pretty_midi.PrettyMIDI(midi_path)
        audio = midi.fluidsynth(fs=SR, sf2_path=soundfont)
        if audio.size == 0:
            raise ValueError("fluidsynth produced empty audio")
        audio = np.asarray(audio, dtype=np.float64)
        if audio.ndim == 1:
            audio = to_stereo(audio, 0.0)
        wav_path = os.path.splitext(output_path)[0] + ".wav"
        save_wav(audio, wav_path, SR)
        return wav_path

    @staticmethod
    def _render_drum_note(note: int, velocity: int) -> np.ndarray:
        """用 numpy 合成单个鼓音色（pretty_midi 自带 synth 会跳过鼓轨）。"""
        vel = velocity / 127.0
        if note == 36:  # kick：正弦扫频
            dur = 0.18
            t = np.arange(int(dur * SR)) / SR
            freq = 120 * np.exp(-t * 28) + 45
            wave_ = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 16)
            return wave_ * vel * 1.0
        if note in (38, 40):  # snare：噪声 + 低频体
            dur = 0.16
            t = np.arange(int(dur * SR)) / SR
            rng = np.random.default_rng(7 + note)
            noise = rng.standard_normal(len(t)) * np.exp(-t * 36)
            body = np.sin(2 * np.pi * 185 * t) * np.exp(-t * 30)
            return (noise * 0.55 + body * 0.45) * vel * 0.6
        if note in (42, 44, 46):  # hat：高通噪声
            dur = 0.06 if note != 46 else 0.16
            t = np.arange(int(dur * SR)) / SR
            rng = np.random.default_rng(11 + note)
            noise = rng.standard_normal(len(t))
            noise = np.diff(noise, prepend=0.0)
            return noise * np.exp(-t * (70 if note != 46 else 20)) * vel * 0.32
        return np.zeros(int(0.02 * SR))

    @staticmethod
    def _render_drums_track(inst) -> np.ndarray:
        """把 pretty_midi 鼓轨音符渲染成立体声 numpy 信号。"""
        if not inst.notes:
            return np.zeros((0, 2))
        end_time = max(n.end for n in inst.notes) + 0.5
        buf = np.zeros(int(end_time * SR) + SR // 10)
        for note in inst.notes:
            hit = MidiSynthesizer._render_drum_note(note.pitch, note.velocity)
            start = int(note.start * SR)
            end = min(len(buf), start + len(hit))
            if start < len(buf) and end > start:
                buf[start:end] += hit[: end - start]
        return to_stereo(buf, 0.0)

    @staticmethod
    def _synth_with_pretty_midi(midi_path: str, output_path: str) -> str:
        import pretty_midi

        pm = pretty_midi.PrettyMIDI(midi_path)
        tracks: List[np.ndarray] = []
        pans = {"lead": 0.0, "pad": -0.35, "bass": 0.0, "drums": 0.0}
        gains = {"lead": 0.42, "pad": 0.22, "bass": 0.30, "drums": 0.55}

        for inst in pm.instruments:
            if inst.is_drum or not inst.notes:
                if inst.is_drum:
                    raw = MidiSynthesizer._render_drums_track(inst)
                    if raw.size:
                        tracks.append(MidiSynthesizer._normalize_track(raw, gains["drums"], to_stereo(raw, pans["drums"])))
                continue
            prog = inst.program
            if prog == 33:
                role, pan, gain = "bass", 0.0, gains["bass"]
            elif prog == 89:
                role, pan, gain = "pad", pans["pad"], gains["pad"]
            else:
                role, pan, gain = "lead", pans["lead"], gains["lead"]
            mono = inst.synthesize(fs=SR)
            if mono.size == 0 or not np.any(mono):
                continue
            stereo = to_stereo(mono, pan)
            tracks.append(MidiSynthesizer._normalize_track(stereo, gain, stereo))

        if not tracks:
            raise ValueError("pretty_midi produced empty audio")
        length = max(t.shape[0] for t in tracks)
        mix = np.zeros((length, 2))
        for t in tracks:
            mix[: t.shape[0]] += t
        mix = AudioMixer.master(mix)
        wav_path = os.path.splitext(output_path)[0] + ".wav"
        save_wav(mix, wav_path, SR)
        return wav_path

    @staticmethod
    def _normalize_track(stereo: np.ndarray, gain: float, fallback: np.ndarray) -> np.ndarray:
        stereo = np.asarray(stereo, dtype=np.float64)
        if stereo.size == 0:
            return fallback
        peak = float(np.max(np.abs(stereo)))
        if peak <= 1e-9:
            return stereo
        return stereo / peak * gain

    @staticmethod
    def _synth_with_numpy(midi_path: str, output_path: str) -> str:
        """纯 numpy 合成（主旋律/和弦/贝斯多谐波 + 鼓组），总能工作。"""
        import mido

        mid = mido.MidiFile(midi_path)
        events = []
        tempo = 500000
        for track in mid.tracks:
            t = 0.0
            for msg in track:
                t += mido.tick2second(msg.time, mid.ticks_per_beat, tempo)
                if msg.type == "set_tempo":
                    tempo = msg.tempo
                elif msg.type == "note_on" and msg.velocity > 0:
                    events.append((t, "on", msg.note, msg.velocity, msg.channel))
                elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                    events.append((t, "off", msg.note, 0, msg.channel))
        events.sort(key=lambda e: e[0])
        total_time = max((e[0] for e in events), default=1.0) + 0.5
        buf = np.zeros(int(total_time * SR) + SR // 10, dtype=np.float64)
        active: Dict[int, Tuple[int, int, int]] = {}
        for t, kind, note, vel, channel in events:
            idx = int(t * SR)
            if kind == "on":
                active[note] = (idx, vel, channel)
            elif note in active:
                start, velocity, ch = active.pop(note)
                if ch == 9:
                    hit = MidiSynthesizer._render_drum_note(note, velocity) * 2.0
                    end = min(len(buf), start + len(hit))
                    if start < len(buf) and end > start:
                        buf[start:end] += hit[: end - start]
                else:
                    _render_tone_into(buf, start, idx - start, 440.0 * 2 ** ((note - 69) / 12), velocity / 127.0 * 0.28, harmonics=6)
        peak = np.max(np.abs(buf)) if buf.size else 0.0
        if peak > 0:
            buf = buf / peak * 0.85
        wav_path = os.path.splitext(output_path)[0] + ".wav"
        save_wav(to_stereo(buf, 0.0), wav_path, SR)
        return wav_path


def _render_tone_into(buffer: np.ndarray, start: int, length: int, freq: float, amp: float, harmonics: int = 5) -> None:
    """把一个带 ADSR 的谐波音渲染进 buffer。"""
    if length <= 0 or start < 0 or start >= len(buffer):
        return
    length = min(length, len(buffer) - start)
    t = np.arange(length) / SR
    wave_ = np.zeros(length)
    for h in range(1, harmonics + 1):
        if h * freq > SR / 2 - 100:
            break
        wave_ += (1.0 / h ** 1.3) * np.sin(2 * np.pi * h * freq * t)
    attack = min(int(0.02 * SR), length // 4)
    release = min(int(0.08 * SR), length // 3)
    env = np.ones(length)
    if attack > 0:
        env[:attack] = np.linspace(0, 1, attack)
    if release > 0:
        env[-release:] = np.linspace(1, 0, release)
    buffer[start:start + length] += wave_ * env * amp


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


# ==================== 混音与母带 ====================


class AudioMixer:
    """伴奏 + 人声混音（44.1kHz 立体声），对齐时间轴，软限幅 + 响度归一。"""

    @staticmethod
    def _load(path: str, sr: int = SR) -> np.ndarray:
        """加载任意音频为 (N, 2) 立体声 float64。"""
        if path.endswith(".wav"):
            audio, file_sr = load_wav_stereo(path)
            return resample_linear(audio, file_sr, sr)
        from pydub import AudioSegment

        seg = AudioSegment.from_file(path)
        arr = np.array(seg.get_array_of_samples(), dtype=np.float64) / 32768.0
        if seg.channels == 1:
            arr = np.repeat(arr.reshape(-1, 1), 2, axis=1)
        elif seg.channels == 2:
            arr = arr.reshape(-1, 2)
        else:
            mono = arr.reshape(-1, seg.channels).mean(axis=1, keepdims=True)
            arr = np.repeat(mono, 2, axis=1)
        return resample_linear(arr, seg.frame_rate, sr)

    @staticmethod
    def mix(
        instrumental_path: str,
        vocal_paths: List[str],
        output_path: str,
        instrumental_volume: float = 0.6,
        vocal_volume: float = 0.85,
        sr: int = SR,
    ) -> str:
        inst = AudioMixer._load(instrumental_path, sr)
        vocals = [AudioMixer._load(p, sr) for p in vocal_paths if p and os.path.exists(p)]
        vocal = vocals[0] if vocals else np.zeros((0, 2))

        length = max(len(inst), len(vocal))
        out = np.zeros((length, 2))
        out[: len(inst)] += inst * instrumental_volume
        if len(vocal):
            # 人声略靠中间偏前，保持清晰
            out[: len(vocal)] += vocal * vocal_volume

        # 首尾淡入淡出
        fade_in = min(int(0.05 * sr), length)
        fade_out = min(int(0.4 * sr), length)
        if fade_in > 0:
            out[:fade_in] *= np.linspace(0, 1, fade_in)[:, None]
        if fade_out > 0:
            out[-fade_out:] *= np.linspace(1, 0, fade_out)[:, None]

        out = AudioMixer.master(out)
        wav_path = os.path.splitext(output_path)[0] + ".wav"
        save_wav(out, wav_path, sr)
        return wav_path

    @staticmethod
    def master(audio: np.ndarray, target_rms: float = 0.14) -> np.ndarray:
        """响度归一 + 软限幅（支持立体声）。"""
        audio = np.asarray(audio, dtype=np.float64)
        if audio.size == 0:
            return audio
        peak0 = float(np.max(np.abs(audio)))
        if peak0 <= 1e-9:
            return audio
        audio = np.tanh(audio / peak0 * 1.6) / 1.6
        rms = float(np.sqrt(np.mean(audio ** 2)))
        if rms > 1e-9:
            gain = min(target_rms / rms, 0.98 / max(float(np.max(np.abs(audio))), 1e-9))
            audio = audio * gain
        return np.clip(audio, -0.99, 0.99)

    @staticmethod
    def vocal_only(vocal_paths: List[str], output_path: str, vocal_volume: float = 0.85, sr: int = SR) -> str:
        vocals = [AudioMixer._load(p, sr) for p in vocal_paths if p and os.path.exists(p)]
        if not vocals:
            raise ValueError("没有有效的人声音频")
        audio = vocals[0] * vocal_volume
        audio = AudioMixer.master(audio)
        wav_path = os.path.splitext(output_path)[0] + ".wav"
        save_wav(audio, wav_path, sr)
        return wav_path

    @staticmethod
    def export_mp3(wav_path: str, bitrate: str = "192k", retries: int = 2) -> Optional[str]:
        """用 ffmpeg 导出 MP3（loudnorm）。失败自动重试，仍失败返回 None。"""
        import shutil
        import subprocess
        import time

        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return None
        try:
            from backend.config import get_settings

            cfg_path = get_settings().ffmpeg_path
            if cfg_path and os.path.exists(cfg_path):
                ffmpeg = cfg_path
        except Exception:
            pass
        mp3_path = os.path.splitext(wav_path)[0] + ".mp3"
        last_error: Optional[Exception] = None
        for attempt in range(retries + 1):
            try:
                subprocess.run(
                    [ffmpeg, "-y", "-i", wav_path, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-b:a", bitrate, mp3_path],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=60,
                )
                if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 0:
                    return mp3_path
            except Exception as e:
                last_error = e
                if attempt < retries:
                    time.sleep(0.4 * (attempt + 1))
        logger.warning("ffmpeg mp3 export failed after %s attempts: %s", retries + 1, last_error)
        return None


# ==================== Soundfont / 清理 ====================


def ensure_soundfont() -> str:
    """确保 soundfont 可用；不存在则尝试下载；失败返回空字符串。"""
    import urllib.request

    sf_path = get_soundfont_path()
    if os.path.exists(sf_path):
        try:
            with open(sf_path, "rb") as f:
                if f.read(4) == b"RIFF":
                    return sf_path
            os.remove(sf_path)
        except OSError:
            return ""
    tmp_path = sf_path + ".download"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(sf_path)), exist_ok=True)
        with urllib.request.urlopen(SOUNDFONT_URL, timeout=15) as resp, open(tmp_path, "wb") as out:
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        with open(tmp_path, "rb") as f:
            valid = f.read(4) == b"RIFF"
        if not valid:
            logger.warning("Soundfont 下载文件无效（站点可能返回了 HTML 页面），已丢弃")
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            return ""
        os.replace(tmp_path, sf_path)
        return sf_path
    except Exception as e:
        logger.warning("Soundfont 下载失败（使用内置合成器回退）: %s", e)
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            if os.path.exists(sf_path):
                os.remove(sf_path)
        except OSError:
            pass
        return ""


def cleanup_temp_files(paths: List[str]) -> None:
    import shutil

    for p in paths:
        try:
            if not p or not os.path.exists(p):
                continue
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                os.remove(p)
        except OSError:
            pass


def prune_output_dir(directory: str, retention_hours: float = 24.0, max_files: int = 200) -> int:
    """清理过期的生成音频，最多保留 max_files 个。返回删除数量。"""
    import time

    if not os.path.isdir(directory):
        return 0
    now = time.time()
    entries = []
    for name in os.listdir(directory):
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        entries.append((mtime, path))
    entries.sort()
    removed = 0
    cutoff = now - retention_hours * 3600
    for mtime, path in entries:
        if mtime < cutoff:
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass
    entries = [(m, p) for m, p in entries if os.path.exists(p)]
    while len(entries) > max_files:
        _, path = entries.pop(0)
        try:
            os.remove(path)
            removed += 1
        except OSError:
            pass
    return removed
