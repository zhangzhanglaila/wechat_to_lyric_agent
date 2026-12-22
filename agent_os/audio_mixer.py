"""
Mixing and mastering: align instrumental + vocals, soft clip, loudness normalization,
MP3 export via ffmpeg.
"""
from __future__ import annotations

import logging
import os
from typing import List, Optional

import numpy as np

from agent_os.audio_core import SR, load_wav_stereo, resample_linear, save_wav

logger = logging.getLogger(__name__)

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

        ffmpeg: Optional[str] = None
        try:
            from backend.config import get_settings

            cfg_path = get_settings().ffmpeg_path
            if cfg_path and os.path.exists(cfg_path):
                ffmpeg = cfg_path
        except Exception:
            pass
        if not ffmpeg:
            ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return None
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
