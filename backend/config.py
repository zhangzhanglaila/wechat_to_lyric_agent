"""
Unified application settings.

Reads from environment variables / `.env` via pydantic-settings so that
all modules share one source of truth (no more hard-coded paths drift).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM ---
    openai_api_key: Optional[str] = None
    openai_api_base: str = "https://api.deepseek.com/v1"
    model_name: str = "deepseek-chat"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2

    # --- Generation ---
    fast_path_timeout_seconds: float = 60.0
    advanced_path_timeout_seconds: float = 240.0
    sing_timeout_seconds: float = 180.0

    # --- Audio / Sing ---
    sing_output_dir: str = "output/sing"
    soundfont_path: str = "assets/soundfonts/TimGM6mb.sf2"
    default_tts_voice: str = "zh-CN-XiaoxiaoNeural"
    ffmpeg_path: Optional[str] = None
    # Optional external music provider (e.g. "minimax", "mureka"); empty = local engine
    music_provider: str = "local"
    music_api_key: Optional[str] = None
    music_api_base: Optional[str] = None

    # --- Misc ---
    demo_mode: bool = False  # force demo responses without calling LLM
    output_retention_hours: int = 24
    max_output_files: int = 200

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def sing_output_path(self) -> Path:
        p = Path(self.sing_output_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def soundfont_path_resolved(self) -> Path:
        p = Path(self.soundfont_path)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def llm_configured(self) -> bool:
        key = (self.openai_api_key or "").strip()
        return bool(key) and "your-api-key" not in key


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
