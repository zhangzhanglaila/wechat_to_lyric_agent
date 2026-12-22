from pydantic import BaseModel, Field
from typing import Optional


class SingRequest(BaseModel):
    """唱歌请求"""
    lyrics: str = Field(..., description="歌词文本（纯文本或含【段落】标记）")
    style: str = Field(default="heartbreak", description="风格 key")
    voice: str = Field(default="", description="TTS 声音（仅 speech 模式使用）")
    tempo: int = Field(default=0, ge=0, le=200, description="BPM（0=使用风格默认值）")
    mode: str = Field(
        default="full",
        description="模式: full(歌声+伴奏) / instrumental(纯伴奏) / vocal_only(纯人声) / speech(edge-tts 朗读对照，失败自动回退)",
    )
    instrumental_volume: float = Field(default=0.6, ge=0.0, le=1.0, description="伴奏音量")
    vocal_volume: float = Field(default=0.85, ge=0.0, le=1.0, description="人声音量")

    model_config = {
        "json_schema_extra": {
            "example": {
                "lyrics": "樱花开了 你没来\n白裙子 还停在脑海",
                "style": "douyin_sad",
                "mode": "full",
                "instrumental_volume": 0.6,
                "vocal_volume": 0.85,
            }
        }
    }
