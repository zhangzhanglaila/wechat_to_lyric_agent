"""
MIDI arrangement synthesizer: melody + pad + bass + drums multi-track MIDI and rendering.
"""
from __future__ import annotations

import logging
import math
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

from agent_os.audio_core import SR, get_soundfont_path, save_wav, to_stereo
from agent_os.audio_mixer import AudioMixer
from agent_os.melody_generator import CHORD_PROGRESSIONS, MelodySpec, pitch_to_midi

logger = logging.getLogger(__name__)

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
