"""
Singer Service - 歌词 → 歌曲生成编排

链路（SSE 事件）：
  parse → melody → midi → synth → vocal → mix → final

- 旋律：确定性动机生成（同段落复用同一旋律）
- 伴奏：主旋律 + 和弦铺底 + 贝斯 + 轻鼓点（MIDI + pretty_midi/FluidSynth 渲染）
- 人声：共振峰歌声合成（按每个字的旋律音高与起拍对齐），可选 edge-tts 朗读模式
- 混音：时间轴对齐 + 软限幅 + 响度归一，并尝试导出 MP3
"""
from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import time
import uuid
from typing import Any, AsyncIterator, Dict, List, Optional

from backend.config import get_settings
from backend.services.music_providers import resolve_provider_name
from agent_os.audio_engine import (
    AudioMixer,
    MidiSynthesizer,
    VocalGenerator,
    ensure_soundfont,
    save_wav,
    prune_output_dir,
    cleanup_temp_files,
)
from agent_os.melody_generator import MusicStyle, generate_melody, parse_lyrics_sections

logger = logging.getLogger(__name__)

SING_TIMEOUT_SECONDS = float(os.getenv("SING_TIMEOUT_SECONDS", "180"))

# 风格 → 旋律/速度参数（key art key）
STYLE_MUSIC: Dict[str, Dict[str, Any]] = {
    "douyin_sad": {"name": "抖音伤感", "bpm": 92, "key": "A_minor", "lyric_density": "short", "melody_pattern": "jump"},
    "rap": {"name": "中文说唱", "bpm": 138, "key": "E_minor", "lyric_density": "short", "melody_pattern": "jump"},
    "emo_pop": {"name": "Emo流行", "bpm": 110, "key": "D_minor", "lyric_density": "short", "melody_pattern": "flat"},
    "pop": {"name": "流行", "bpm": 100, "key": "C_major", "lyric_density": "medium", "melody_pattern": "smooth"},
    "heartbreak": {"name": "失恋", "bpm": 78, "key": "A_minor", "lyric_density": "medium", "melody_pattern": "smooth"},
    "folk": {"name": "民谣", "bpm": 84, "key": "G_major", "lyric_density": "long", "melody_pattern": "smooth"},
    "jay_chou": {"name": "周杰伦式", "bpm": 86, "key": "C_major", "lyric_density": "medium", "melody_pattern": "jump"},
    "modern": {"name": "现代诗", "bpm": 80, "key": "F_major", "lyric_density": "medium", "melody_pattern": "smooth"},
    "classical": {"name": "古典诗", "bpm": 76, "key": "G_major", "lyric_density": "medium", "melody_pattern": "smooth"},
    "imagist": {"name": "意象派", "bpm": 80, "key": "D_minor", "lyric_density": "medium", "melody_pattern": "flat"},
    "diary": {"name": "日记体", "bpm": 88, "key": "C_major", "lyric_density": "long", "melody_pattern": "smooth"},
}


def _emit(step: str, msg: str, data: Any, elapsed: float) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"step": step, "msg": msg, "elapsed": round(elapsed, 2)}
    if data is not None:
        payload["data"] = data
    return payload


def resolve_music_style(style_key: str, tempo: int = 0) -> MusicStyle:
    preset = STYLE_MUSIC.get(style_key or "", STYLE_MUSIC["heartbreak"])
    bpm = tempo if tempo and tempo > 0 else preset["bpm"]
    return MusicStyle(
        name=preset["name"],
        key=preset["key"],
        bpm=max(40, min(200, int(bpm))),
        lyric_density=preset["lyric_density"],
        melody_pattern=preset["melody_pattern"],
    )


def _detect_emotion(lyrics: str) -> str:
    from backend.services.chat_parser import EMOTION_LEXICON

    text = (lyrics or "").lower()
    scores = {emo: sum(1 for w in words if w in text) for emo, words in EMOTION_LEXICON.items()}
    if max(scores.values(), default=0) == 0:
        return "nostalgic"
    return max(scores, key=scores.get)


async def stream_sing_async(req) -> AsyncIterator[Dict[str, Any]]:
    """唱歌 SSE 异步生成器。"""
    request_id = uuid.uuid4().hex[:12]
    t0 = time.time()
    temp_files: List[str] = []
    settings = get_settings()
    output_dir = str(settings.sing_output_path)

    def emit(step: str, msg: str, data: Any = None) -> Dict[str, Any]:
        if isinstance(data, dict):
            data["request_id"] = request_id
        return _emit(step, msg, data, time.time() - t0)

    try:
        # ===== Step 1: 解析 =====
        yield emit("parse", "解析歌词与风格...")
        await asyncio.sleep(0)

        lyrics_raw = (req.lyrics or "").strip()
        if not lyrics_raw:
            yield emit("error", "歌词为空，请先生成或输入歌词。", {"code": "EMPTY_LYRICS"})
            return

        style_key = req.style or "heartbreak"
        mode_raw = getattr(req, "mode", "full") or "full"
        music_style = resolve_music_style(style_key, getattr(req, "tempo", 0) or 0)
        emotion = _detect_emotion(lyrics_raw)
        sections = parse_lyrics_sections(lyrics_raw)

        # ===== 可插拔音乐服务（配置 MUSIC_PROVIDER=http 时优先尝试，失败回退 local） =====
        provider_name = resolve_provider_name()
        used_provider = "local"
        if provider_name == "http":
            from backend.services.music_providers import MusicProviderError, get_http_provider

            provider = get_http_provider()
            if provider.configured() and mode_raw not in ("instrumental", "vocal_only"):
                yield emit("provider", "尝试外部音乐服务生成...", {"provider": "http"})
                try:
                    result = await provider.generate(
                        lyrics=lyrics_raw,
                        style=style_key,
                        mode=getattr(req, "mode", "full") or "full",
                        tempo=getattr(req, "tempo", 0) or 0,
                        output_dir=output_dir,
                        request_id=request_id,
                    )
                    yield emit("provider", "外部音乐服务生成完成", {
                        "provider": "http",
                        "filename": result["filename"],
                        "format": result.get("format", ""),
                    })
                    yield emit("final", "歌曲生成完成（外部音乐服务）", {
                        "audio_url": f"/api/sing/audio/{result['filename']}",
                        "audio_path": result["audio_path"],
                        "mp3_url": f"/api/sing/audio/{result['filename']}" if result.get("format") == "mp3" else "",
                        "filename": result["filename"],
                        "format": result.get("format", "mp3"),
                        "duration": round(float(result.get("duration") or 0), 1),
                        "melody_key": "",
                        "bpm": music_style.bpm,
                        "note_count": 0,
                        "vocal_segments": 1,
                        "vocal_mode": "external",
                        "mode": getattr(req, "mode", "full") or "full",
                        "style": music_style.name,
                        "emotion": emotion,
                        "provider": "http",
                        "request_id": request_id,
                    })
                    return
                except MusicProviderError as e:
                    logger.warning("external music provider failed: %s", e)
                    yield emit("provider", f"外部音乐服务不可用（{e}），回退本地引擎")

        yield emit(
            "parse",
            f"风格：{music_style.name}，情绪：{emotion}，BPM：{music_style.bpm}，段数：{len(sections)}",
            {
                "style": music_style.name,
                "style_key": style_key,
                "emotion": emotion,
                "bpm": music_style.bpm,
                "key": music_style.key,
                "section_count": len(sections),
            },
        )
        await asyncio.sleep(0)

        # ===== Step 2: 旋律 =====
        yield emit("melody", "生成旋律（确定性动机：主歌/副歌各自复用）...")
        text_for_melody = "\n".join(
            f"【{s['type']}】\n" + "\n".join(s["lines"]) for s in sections
        )
        melody = await asyncio.to_thread(generate_melody, text_for_melody, music_style, emotion)
        yield emit(
            "melody",
            f"旋律生成完成：{len([n for n in melody.notes if not n.is_rest])} 个音符，调性 {melody.key}，时长约 {melody.duration_seconds:.0f}s",
            {
                "key": melody.key,
                "bpm": melody.bpm,
                "note_count": len([n for n in melody.notes if not n.is_rest]),
                "duration": round(melody.duration_seconds, 1),
                "seed": melody.seed,
            },
        )
        await asyncio.sleep(0)

        mode = getattr(req, "mode", "full") or "full"  # full / instrumental / vocal_only / synth / speech
        if mode == "speech":
            mode = "speech_full"

        # ===== Step 3: MIDI =====
        midi_path = None
        if mode not in ("vocal_only",):
            yield emit("midi", "生成 MIDI 编曲（主旋律 + 和弦 + 贝斯 + 鼓）...")
            os.makedirs(output_dir, exist_ok=True)
            midi_path = os.path.join(output_dir, f"{request_id}.mid")
            temp_files.append(midi_path)
            await asyncio.to_thread(MidiSynthesizer.melody_to_midi, melody, midi_path)
            yield emit("midi", "MIDI 生成完成", {"path": os.path.basename(midi_path)})
            await asyncio.sleep(0)

        # ===== Step 4: 伴奏渲染 =====
        instrumental_path = None
        if mode not in ("vocal_only",):
            yield emit("synth", "渲染伴奏音频...")
            sf = await asyncio.to_thread(ensure_soundfont)
            inst_wav = os.path.join(output_dir, f"{request_id}_inst.wav")
            temp_files.append(inst_wav)
            instrumental_path = await asyncio.to_thread(
                MidiSynthesizer.midi_to_audio, midi_path, inst_wav, sf or ""
            )
            yield emit("synth", "伴奏渲染完成", {"path": os.path.basename(instrumental_path)})
            await asyncio.sleep(0)

        # ===== Step 5: 人声 =====
        vocal_path: Optional[str] = None
        vocal_mode = "formant"
        if mode not in ("instrumental",):
            vocal_dir = tempfile.mkdtemp(prefix=f"sing_{request_id}_")
            temp_files.append(vocal_dir)
            if mode in ("full", "vocal_only"):
                yield emit("vocal", "合成歌声（共振峰合成，逐字对齐旋律音高与节拍）...")
                vocal_path = await VocalGenerator.generate_synth_singing(
                    melody, text_for_melody, emotion, style_key, output_dir=vocal_dir
                )
                yield emit("vocal", "歌声合成完成", {"mode": "formant", "segments": 1})
            elif mode in ("synth", "synth_full"):
                # 历史兼容：旧版 synth 模式即“合成歌声 + 伴奏”
                yield emit("vocal", "合成歌声（synth 模式）...")
                vocal_path = await VocalGenerator.generate_synth_singing(
                    melody, text_for_melody, emotion, style_key, output_dir=vocal_dir
                )
                yield emit("vocal", "歌声合成完成", {"mode": "formant", "segments": 1})
            elif mode == "speech_full":
                yield emit("vocal", "生成 TTS 朗读（edge-tts 对照模式）...")
                try:
                    vocal_path = await VocalGenerator.generate_speech_lines(
                        text_for_melody, emotion, style_key,
                        voice_override=getattr(req, "voice", "") or "", output_dir=vocal_dir,
                    )
                    vocal_mode = "speech"
                    yield emit("vocal", "TTS 朗读生成完成", {"mode": "speech"})
                except Exception as e:
                    logger.warning("edge-tts failed (%s), falling back to formant synth", e)
                    yield emit("vocal", "TTS 不可用，自动回退到本地共振峰合成")
                    vocal_path = await VocalGenerator.generate_synth_singing(
                        melody, text_for_melody, emotion, style_key, output_dir=vocal_dir
                    )
                    yield emit("vocal", "歌声合成完成", {"mode": "formant"})
            await asyncio.sleep(0)

        # ===== Step 6: 混音 =====
        yield emit("mix", "混音与母带处理...")
        os.makedirs(output_dir, exist_ok=True)
        output_wav = os.path.join(output_dir, f"{request_id}.wav")
        inst_vol = float(getattr(req, "instrumental_volume", 0.6))
        vocal_vol = float(getattr(req, "vocal_volume", 0.85))

        if mode == "vocal_only":
            result_path = await asyncio.to_thread(
                AudioMixer.vocal_only, [vocal_path] if vocal_path else [], output_wav, vocal_vol
            )
        elif mode == "instrumental" or vocal_path is None:
            # 伴奏单独输出（重新母带）
            inst_audio = await asyncio.to_thread(AudioMixer._load, instrumental_path)

            mastered = AudioMixer.master(inst_audio)
            result_path = save_wav(mastered, output_wav)
        else:
            result_path = await asyncio.to_thread(
                AudioMixer.mix, instrumental_path, [vocal_path], output_wav, inst_vol, vocal_vol
            )

        mp3_path = await asyncio.to_thread(AudioMixer.export_mp3, result_path)
        result_filename = os.path.basename(mp3_path or result_path)
        yield emit("mix", "混音完成", {"path": result_filename})
        await asyncio.sleep(0)

        # 清理中间文件（保留最终输出与可选 mp3）
        cleanup_temp_files([p for p in temp_files if os.path.abspath(p) not in (os.path.abspath(result_path),)])

        # 定期清理过期产物
        try:
            await asyncio.to_thread(
                prune_output_dir, output_dir,
                settings.output_retention_hours, settings.max_output_files,
            )
        except Exception:
            pass

        # ===== Final =====
        yield emit(
            "final",
            "歌曲生成完成",
            {
                "audio_url": f"/api/sing/audio/{result_filename}",
                "audio_path": result_path,
                "mp3_url": f"/api/sing/audio/{os.path.basename(mp3_path)}" if mp3_path else "",
                "filename": result_filename,
                "format": "mp3" if mp3_path else "wav",
                "duration": round(melody.duration_seconds, 1),
                "melody_key": melody.key,
                "bpm": melody.bpm,
                "note_count": len([n for n in melody.notes if not n.is_rest]),
                "vocal_segments": 1 if vocal_path else 0,
                "vocal_mode": vocal_mode,
                "mode": mode,
                "style": music_style.name,
                "emotion": emotion,
                "provider": used_provider,
                "request_id": request_id,
            },
        )

    except asyncio.TimeoutError:
        yield emit("error", f"生成超时（{SING_TIMEOUT_SECONDS} 秒），请尝试更短的歌词。", {"code": "SING_TIMEOUT"})
    except ValueError as e:
        yield emit("error", str(e), {"code": "INVALID_LYRICS"})
    except Exception as e:
        logger.exception("sing failed: %s", e)
        yield emit("error", f"生成失败：{type(e).__name__}", {"code": "SING_ERROR"})
