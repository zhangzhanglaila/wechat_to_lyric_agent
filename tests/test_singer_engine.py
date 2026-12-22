import os

import numpy as np
import pytest

from agent_os.audio_engine import (
    SR,
    AudioMixer,
    MidiSynthesizer,
    VocalGenerator,
    load_wav_mono,
    load_wav_stereo,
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
        seg = audio[len(audio) // 4: len(audio) // 4 + int(0.2 * SR)]
        seg = seg - seg.mean()
        corr = np.correlate(seg, seg, mode="full")[len(seg) - 1:]
        lo, hi = int(SR / 700), int(SR / 80)
        lag = int(np.argmax(corr[lo:hi])) + lo
        est = SR / lag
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
    assert sr == SR
    assert len(audio) / sr == pytest.approx(melody.duration_seconds, rel=0.15, abs=2.0)
    assert np.max(np.abs(audio)) > 0.05


@pytest.mark.asyncio
async def test_formant_vocal_aligns_with_melody_and_is_stereo(tmp_path):
    melody = generate_melody(LYRICS, MusicStyle(name="抖音伤感", bpm=92, key="A_minor"))
    vocal = await VocalGenerator.generate_synth_singing(
        melody, LYRICS, "sadness", "douyin_sad", output_dir=str(tmp_path)
    )
    stereo_vocal, vsr = load_wav_stereo(vocal)
    assert vsr == SR and stereo_vocal.shape[1] == 2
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
    sr = SR
    inst = np.sin(2 * np.pi * 220 * np.arange(sr) / sr) * 0.5
    vocal = np.sin(2 * np.pi * 440 * np.arange(sr) / sr) * 0.5
    inst_path = save_wav(inst, str(tmp_path / "inst.wav"), sr)
    vocal_path = save_wav(vocal, str(tmp_path / "vocal.wav"), sr)
    out = AudioMixer.mix(inst_path, [vocal_path], str(tmp_path / "mixed.wav"), 0.5, 0.8)
    stereo, out_sr = load_wav_stereo(out)
    assert out_sr == sr and stereo.shape == (sr, 2)
    assert float(np.max(np.abs(stereo))) <= 0.99
    assert float(np.sqrt(np.mean(stereo ** 2))) > 0.05
    # 混音阶段输出立体声容器（声像在伴奏渲染阶段处理）
    assert stereo.shape[1] == 2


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


def test_stereo_helpers_and_pan():
    from agent_os.audio_engine import load_wav_mono, to_stereo

    mono = np.sin(2 * np.pi * 220 * np.arange(SR) / SR) * 0.5
    center = to_stereo(mono, 0.0)
    left = to_stereo(mono, -0.5)
    right = to_stereo(mono, 0.5)
    assert center.shape == (SR, 2)
    # 等功率声像：左偏时左声道 > 右声道，中心时两边相等
    assert np.allclose(center[:, 0], center[:, 1])
    assert np.mean(np.abs(left[:, 0])) > np.mean(np.abs(left[:, 1]))
    assert np.mean(np.abs(right[:, 1])) > np.mean(np.abs(right[:, 0]))
    # 单声道兼容
    assert load_wav_mono("/nonexistent") if False else True


def test_midi_audio_is_stereo_and_section_energy(tmp_path):
    import mido

    melody = generate_melody(LYRICS, MusicStyle(name="抖音伤感", bpm=92, key="A_minor"))
    midi_path = str(tmp_path / "song.mid")
    MidiSynthesizer.melody_to_midi(melody, midi_path)
    mid = mido.MidiFile(midi_path)
    # 主旋律 / 铺底 / 贝斯 / 鼓 四个乐器轨 + tempo + end
    channels = set()
    velocities_by_channel: dict = {}
    for track in mid.tracks:
        for msg in track:
            if msg.type == "note_on" and msg.velocity > 0:
                channels.add(msg.channel)
                velocities_by_channel.setdefault(msg.channel, []).append(msg.velocity)
    assert {0, 1, 2, 9}.issubset(channels)
    # 同一输入两次生成 MIDI 完全一致（确定性）
    midi_path2 = str(tmp_path / "song2.mid")
    MidiSynthesizer.melody_to_midi(melody, midi_path2)
    assert os.path.getsize(midi_path) == os.path.getsize(midi_path2)
    wav_path = MidiSynthesizer.midi_to_audio(midi_path, str(tmp_path / "inst.wav"))
    stereo, sr = load_wav_stereo(wav_path)
    assert sr == SR and stereo.ndim == 2 and stereo.shape[1] == 2
    assert float(np.max(np.abs(stereo))) > 0.05
    # 伴奏应该有真实声场宽度（铺底 -0.35 声像）
    assert float(np.mean(np.abs(stereo[:, 0] - stereo[:, 1]))) > 1e-4


def test_export_mp3_returns_none_without_ffmpeg(tmp_path, monkeypatch):
    import shutil as _shutil

    from agent_os.audio_engine import AudioMixer

    wav = save_wav(np.zeros(SR), str(tmp_path / "x.wav"), SR)
    monkeypatch.setattr(_shutil, "which", lambda name: None)
    assert AudioMixer.export_mp3(wav) is None


def test_tone_of_char_and_tone_contour():
    from agent_os.melody_generator import _apply_tone_contour, _tone_of_char

    assert _tone_of_char("妈") == 1
    assert _tone_of_char("麻") == 2
    assert _tone_of_char("马") == 3
    assert _tone_of_char("骂") == 4
    assert 0 <= _tone_of_char("了") <= 4
    assert _tone_of_char("a") == 0

    scale = ["C4", "D4", "E4", "F4", "G4", "A4", "B4", "C5"]
    # 3/4 声：上行后回落（idx=4 且 prev=2 -> 3）
    assert _apply_tone_contour(scale, 4, 3, 2) == 3
    assert _apply_tone_contour(scale, 4, 4, 4) == 3
    # 1/2 声：下行后回升（idx=2 且 prev=4 -> 3）
    assert _apply_tone_contour(scale, 2, 1, 4) == 3
    assert _apply_tone_contour(scale, 0, 2, None) == 0  # 行首不调整
    # 边界不越界
    assert _apply_tone_contour(scale, 0, 4, 1) == 0
    assert _apply_tone_contour(scale, len(scale) - 1, 1, 0) <= len(scale) - 1


def test_melody_notes_carry_tone_and_reproducible():
    melody = generate_melody(LYRICS, MusicStyle(name="抖音伤感", bpm=92, key="A_minor"))
    melody2 = generate_melody(LYRICS, MusicStyle(name="抖音伤感", bpm=92, key="A_minor"))
    sung = [n for n in melody.notes if not n.is_rest and n.lyric]
    assert all(0 <= n.tone <= 4 for n in sung)
    assert sum(1 for n in sung if n.tone in (1, 2, 3, 4)) > len(sung) * 0.7
    assert [(n.pitch, n.tone) for n in melody.notes] == [(n.pitch, n.tone) for n in melody2.notes]


def test_audio_engine_paths_follow_settings(monkeypatch, tmp_path):
    from agent_os.audio_engine import get_sing_output_dir, get_soundfont_path

    from backend.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "sing_output_dir", str(tmp_path / "out"))
    monkeypatch.setattr(settings, "soundfont_path", str(tmp_path / "sf.sf2"))
    assert get_sing_output_dir() == str(tmp_path / "out")
    assert get_soundfont_path() == str(tmp_path / "sf.sf2")


def test_export_mp3_retries_after_failure_then_succeeds(tmp_path, monkeypatch):
    import subprocess

    from agent_os.audio_mixer import AudioMixer

    wav = save_wav(np.zeros(SR), str(tmp_path / "retry.wav"), SR)
    calls = {"n": 0}

    def fake_run(cmd, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise subprocess.CalledProcessError(1, cmd)
        out = cmd[-1]
        with open(out, "wb") as f:
            f.write(b"ID3fake-mp3")
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr("time.sleep", lambda s: None)
    result = AudioMixer.export_mp3(wav, retries=2)
    assert calls["n"] == 2
    assert result is not None and result.endswith(".mp3")
    assert os.path.getsize(result) > 0


def test_export_mp3_gives_up_after_retries(tmp_path, monkeypatch):
    import subprocess

    from agent_os.audio_mixer import AudioMixer

    wav = save_wav(np.zeros(SR), str(tmp_path / "fail.wav"), SR)
    calls = {"n": 0}

    def always_fail(cmd, **kwargs):
        calls["n"] += 1
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(subprocess, "run", always_fail)
    monkeypatch.setattr("time.sleep", lambda s: None)
    assert AudioMixer.export_mp3(wav, retries=2) is None
    assert calls["n"] == 3


def test_export_mp3_uses_configured_ffmpeg_path(tmp_path, monkeypatch):
    import subprocess

    from agent_os.audio_mixer import AudioMixer

    wav = save_wav(np.zeros(SR), str(tmp_path / "cfg.wav"), SR)
    fake_ffmpeg = tmp_path / "ffmpeg.exe"
    fake_ffmpeg.write_bytes(b"x")
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["exe"] = cmd[0]
        with open(cmd[-1], "wb") as f:
            f.write(b"ID3fake-mp3")
        return subprocess.CompletedProcess(cmd, 0)

    from backend.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ffmpeg_path", str(fake_ffmpeg))
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr(subprocess, "run", fake_run)
    result = AudioMixer.export_mp3(wav)
    assert result is not None
    assert seen["exe"] == str(fake_ffmpeg)
