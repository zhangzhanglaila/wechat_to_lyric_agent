from pydantic import BaseModel, Field
from typing import Any, Dict, List, Optional, Union


class GenerateRequest(BaseModel):
    """生成请求：text 可以是纯文本、聊天记录，或 WeFlow/ChatLab 导出的 JSON。"""
    text: Union[str, List[Dict[str, Any]], Dict[str, Any]] = Field(
        ..., description="输入文本（关键词或聊天记录）或聊天 JSON"
    )
    mode: str = Field(default="lyrics", description="生成模式: lyrics / poem")
    style: Optional[str] = Field(default=None, description="风格")
    intensity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    expression: Optional[str] = Field(default=None, description="表达方式: direct / metaphor / self_mock")
    lyric_density: Optional[str] = Field(default=None, description="句长: short / medium / long")
    poem_form: Optional[str] = Field(default=None, description="诗歌体裁: free / classical / imagist / diary")
    beam_width: int = Field(default=2, ge=1, le=4)
    candidates: int = Field(default=2, ge=1, le=3)
    max_refine_steps: int = Field(default=0, ge=0, le=5)
    advanced_mode: bool = Field(default=False, description="高级模式：多候选 + LLM 评审")
    explain: bool = Field(default=True)
    include_baseline: bool = Field(default=False, description="保留字段，暂未使用")
    weights: Optional[Dict[str, float]] = Field(default=None, description="保留字段")
    structure: Optional[List[Dict]] = Field(default=None, description="保留字段")

    model_config = {
        "json_schema_extra": {
            "example": {
                "text": "小明：新年快乐\n小红：记得我们第一次见面是在咖啡店",
                "mode": "lyrics",
                "style": "douyin_sad",
                "advanced_mode": False,
            }
        }
    }


class ChatParseRequest(BaseModel):
    """聊天解析请求。"""
    text: Union[str, List[Dict[str, Any]], Dict[str, Any]] = Field(..., description="聊天文本或 JSON")


class SectionRewriteRequest(BaseModel):
    """局部改写请求：只重写一首歌中的某一段。"""
    lyric: Dict[str, Any] = Field(..., description="当前结构化歌词（含 title/style/bpm/emotion/sections）")
    section_index: int = Field(..., ge=0, description="要重写的段落下标（从 0 开始）")
    instruction: str = Field(default="", description="自然语言改写要求")
    preset: Optional[str] = Field(
        default=None,
        description="预设改写动作: shorter / longer / more_colloquial / more_poetic / rhyme / change_hook / keep_meaning",
    )
    style: Optional[str] = Field(default=None, description="风格 key（不传则用歌词里的) ")
    mode: str = Field(default="lyrics", description="lyrics / poem")
    chat_summary: Optional[Dict[str, Any]] = Field(default=None, description="聊天素材摘要（保持贴合）")


class CandidateItem(BaseModel):
    index: int
    text: str
    score: float
    hook: str = ""


class ExplanationResponse(BaseModel):
    emotion_arc: str = ""
    style_decisions: Dict[str, Any] = Field(default_factory=dict)
    structure_type: str = ""
    hook_strategy: str = ""
    objective_weights: Optional[Dict[str, float]] = None
    optimization_steps: List[Dict[str, Any]] = Field(default_factory=list)
    final_refine_steps: int = 0
    judge_reason: str = ""


class GenerateResponse(BaseModel):
    """生成响应。"""
    request_id: str = ""
    mode: str
    path: str = "fast"
    title: str = ""
    style: str
    style_key: str = ""
    bpm: int = 0
    emotion: str
    lyric_text: str = ""
    lyric_marked: str = ""
    lrc: str = ""
    sections: List[Dict[str, Any]] = Field(default_factory=list)
    hook: str = ""
    baseline_text: str = ""
    baseline_hook: str = ""
    baseline_score: float = 0.0
    baseline_score_details: Dict[str, float] = Field(default_factory=dict)
    optimized_text: str = ""
    optimized_hook: str = ""
    optimized_score: float = 0.0
    optimized_score_details: Dict[str, float] = Field(default_factory=dict)
    delta: float = 0.0
    explanation: Optional[ExplanationResponse] = None
    candidates: List[CandidateItem] = Field(default_factory=list)
    chat_summary: Optional[Dict[str, Any]] = None
