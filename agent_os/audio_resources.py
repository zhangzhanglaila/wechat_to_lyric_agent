"""
Audio resources: soundfont download / validation, temp file cleanup, output pruning.
"""
from __future__ import annotations

import logging
import os
from typing import List

from agent_os.audio_core import SOUNDFONT_URL, get_soundfont_path

logger = logging.getLogger(__name__)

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
