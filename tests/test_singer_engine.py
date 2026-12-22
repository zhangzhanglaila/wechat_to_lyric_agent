import os
import wave

import numpy as np
import pytest

from agent_os.audio_engine import (
    AudioMixer,
    MidiSynthesizer,
    VocalGenerator,
    load_wav_mono,
    prune_output_dir,
    save_wav,
    synth_syllable,
)
from agent_os.melody_generator import (
    MusicStyle,
    generate_melody,
    midi_to_pitch,
    parse_lyrics_sections,
    pitch_to_midi,
)


LYRICS = """【开场】
咖啡店 靠窗的座位
你穿着白裙 低下头笑
【主歌】
你说我紧张得 话都说不清
我只好把喜欢 藏进那杯拿铁
【副歌】
樱花开了 你没来
白裙子 还停在脑海
说好的 永远都在
怎么就散成尘埃
【主歌】
相册翻到 那一页樱花
我们说好 要一起看日出
【副歌】
樱花开了 你没来
白裙子 还停在脑海
说好的 永远都在
怎么就散成尘埃
【结尾】
下次樱花 开的时候
就当我 替你去了吧
"""


def test_parse_lyrics_sections_markers():
    sections = parse_lyrics_sections(LYRICS)
    assert [s["type"] for s in sections] == ["intro", "verse", "chorus", "verse", "chorus", "outro"]
    assert sections[2]["lines"][0] == "樱花开了 你没来"


def test_parse_lyrics_sections_from_json():
    payload = '{"sections": [{"type": "verse", "lines": ["第一行歌词", "第二行歌词"]}]}'
    sections = parse_lyrics_sections(payload)
    assert sections == [{"type": "verse", "lines": ["第一行歌词", "第二行歌词"]}]


def test_melody_is_deterministic_and_has_prelude():
    style = MusicStyle(name="抖音伤感", bpm=92, key="A_minor")
    m1 = generate_melody(LYRICS, style)
    m2 = generate_melody(LYRICS, style)
    assert [n.pitch for n in m1.notes] == [n.pitch for n in m2.notes]
    assert [n.start_beat for n in m1.notes] == [n.start_beat for n in m2.notes]
    first_note = next(n for n in m1.notes if not n.is_rest)
    assert first_note.start_beat >= m1.prelude_beats - 0.01
    assert m1.total_beats > m1.prelude_beats + m1.outro_beats


def test_every_lyric_char_gets_a_note():
    style = MusicStyle(name="测试", bpm=90, key="C_major")
    melody = generate_melody(LYRICS, style)
    lyric_chars = [n.lyric for n in melody.notes if not n.is_rest]
    expected = []
    for sec in parse_lyrics_sections(LYRICS):
        for line in sec["lines"]:
            expected.extend([c for c in line if not c.isspace()])
    assert lyric_chars == expected


def test_repeated_chorus_has_identical_melody():
    melody = generate_melody(LYRICS, MusicStyle(name="抖音伤感", bpm=92, key="A_minor"))
    choruses = [s for s in melody.sections if s["type"] == "chorus"]
    assert len(choruses) == 2
    seqs = []
    for sec in choruses:
        seqs.append([
            (round(n.start_beat - sec["start_beat"], 2), n.pitch, n.duration)
            for n in melody.notes
            if n.section == "chorus" and sec["start_beat"] <= n.start_beat < sec["end_beat"]
        ])
    assert seqs[0] == seqs[1] and len(seqs[0]) > 0


def test_pitch_conversion_roundtrip():
    for p in ["C4", "A3", "F#4", "E5", "B3"]:
        assert midi_to_pitch(pitch_to_midi(p)) == p
    assert pitch_to_midi("Bb3") == pitch_to_midi("A#3") == 58


def test_synth_syllable_pitch_matches_target():
    for ch, midi in [("花", 72), ("你", 67), ("来", 64)]:
        audio = synth_syllable(ch, midi, 0.6)
        assert np.max(np.abs(audio)) > 0.05
        seg = audio[len(audio) // 4: len(audio) // 4 + int(0.2 * 24000)]
        seg = seg - seg.mean()
        corr = np.correlate(seg, seg, mode="full")[len(seg) - 1:]
        lo, hi = int(24000 / 700), int(24000 / 80)
        lag = int(np.argmax(corr[lo:hi])) + lo
        est = 24000 / lag
        target = 440.0 * 2 ** ((midi - 69) / 12)
        assert abs(est - target) / target < 0.06


def test_midi_and_render(tmp_path):
    melody = generate_melody(LYRICS, MusicStyle(name="抖音伤感", bpm=92, key="A_minor"))
    midi_path = str(tmp_path / "song.mid")
    MidiSynthesizer.melody_to_midi(melody, midi_path)
    assert os.path.getsize(midi_path) > 100
    import mido

    mid = mido.MidiFile(midi_path)
    # 5 轨：tempo / lead / pad / bass / drums (+ end track)
    assert len(mid.tracks) >= 5
    wav_path = MidiSynthesizer.midi_to_audio(midi_path, str(tmp_path / "inst.wav"))
    audio, sr = load_wav_mono(wav_path)
    assert sr == 24000
    assert len(audio) / sr == pytest.approx(melody.duration_seconds, rel=0.15, abs=2.0)
    assert np.max(np.abs(audio)) > 0.05


@pytest.mark.asyncio
async def test_formant_vocal_aligns_with_melody(tmp_path):
    melody = generate_melody(LYRICS, MusicStyle(name="抖音伤感", bpm=92, key="A_minor"))
    vocal = await VocalGenerator.generate_synth_singing(
        melody, LYRICS, "sadness", "douyin_sad", output_dir=str(tmp_path)
    )
    audio, sr = load_wav_mono(vocal)
    assert len(audio) / sr >= melody.duration_seconds - 1
    # 前奏期间应为静音
    first_note = next(n for n in melody.notes if n.lyric and not n.is_rest)
    pre_samples = int((first_note.start_beat * melody.beat_seconds - 0.1) * sr)
    assert pre_samples > 0
    assert float(np.max(np.abs(audio[:pre_samples]))) < 0.01
    # 第一个字开始处应有声音
    start = int(first_note.start_beat * melody.beat_seconds * sr)
    assert float(np.max(np.abs(audio[start:start + int(0.2 * sr)]))) > 0.05


def test_mix_and_master(tmp_path):
    sr = 24000
    inst = np.sin(2 * np.pi * 220 * np.arange(sr) / sr) * 0.5
    vocal = np.sin(2 * np.pi * 440 * np.arange(sr) / sr) * 0.5
    inst_path = save_wav(inst, str(tmp_path / "inst.wav"), sr)
    vocal_path = save_wav(vocal, str(tmp_path / "vocal.wav"), sr)
    out = AudioMixer.mix(inst_path, [vocal_path], str(tmp_path / "mixed.wav"), 0.5, 0.8)
    audio, out_sr = load_wav_mono(out)
    assert out_sr == sr and len(audio) == sr
    assert float(np.max(np.abs(audio))) <= 0.99
    assert float(np.sqrt(np.mean(audio ** 2))) > 0.05


def test_prune_output_dir(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    old = d / "old.wav"
    old.write_bytes(b"x")
    os.utime(old, (0, 0))
    for i in range(3):
        (d / f"new{i}.wav").write_bytes(b"x")
    removed = prune_output_dir(str(d), retention_hours=1, max_files=2)
    assert removed >= 1
    assert not old.exists()
    assert len(list(d.iterdir())) <= 2
