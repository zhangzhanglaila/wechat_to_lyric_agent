"""
Audio Engine v2 - MIDI 编曲 + 共振峰歌声合成 + 混音母带（兼容入口）

实现已按职责拆分：
- audio_core.py      : 配置路径、SR、WAV IO、立体声/声像/重采样工具
- audio_midi.py      : MidiSynthesizer（主旋律/铺底/贝斯/鼓多轨编曲与渲染）
- audio_vocal.py     : synth_syllable + VocalGenerator（共振峰歌声 / edge-tts 朗读）
- audio_mixer.py     : AudioMixer（混音、母带、MP3 导出）
- audio_resources.py : ensure_soundfont / cleanup_temp_files / prune_output_dir

本模块 re-export 全部公开与常用符号，原有 `from agent_os.audio_engine import ...`
无需修改。
"""
from __future__ import annotations

from agent_os.audio_core import (  # noqa: F401
    DEFAULT_SOUNDFONT_PATH,
    SING_OUTPUT_DIR,
    SOUNDFONT_URL,
    SR,
    STYLE_TTS_PARAMS,
    TTS_VOICE_MAP,
    _ensure_output_dir,
    _resolve_setting_path,
    get_sing_output_dir,
    get_soundfont_path,
    load_wav_mono,
    load_wav_stereo,
    resample_linear,
    save_wav,
    to_stereo,
)
from agent_os.audio_midi import MidiSynthesizer, _render_tone_into  # noqa: F401
from agent_os.audio_mixer import AudioMixer  # noqa: F401
from agent_os.audio_resources import cleanup_temp_files, ensure_soundfont, prune_output_dir  # noqa: F401
from agent_os.audio_vocal import (  # noqa: F401
    _AFFRICATES,
    _FRICATIVES,
    _LIQUIDS,
    _NASALS,
    _PLOSIVES,
    _VOWEL_FORMANTS,
    VocalGenerator,
    synth_syllable,
)

__all__ = [
    "SR", "SOUNDFONT_URL", "DEFAULT_SOUNDFONT_PATH", "SING_OUTPUT_DIR",
    "TTS_VOICE_MAP", "STYLE_TTS_PARAMS",
    "get_soundfont_path", "get_sing_output_dir",
    "save_wav", "load_wav_stereo", "load_wav_mono", "to_stereo", "resample_linear",
    "MidiSynthesizer", "VocalGenerator", "synth_syllable", "AudioMixer",
    "ensure_soundfont", "cleanup_temp_files", "prune_output_dir",
]
