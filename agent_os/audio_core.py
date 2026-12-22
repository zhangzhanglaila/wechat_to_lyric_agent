"""
Audio core: shared paths/settings, sample rate constant, WAV IO and stereo/pan helpers.
"""
from __future__ import annotations

import logging
import math
import os
import wave
from typing import Tuple

import numpy as np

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
