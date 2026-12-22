# 架构说明

## 总览

```text
浏览器 (Vue 3)
   │  POST /api/generate/stream   (SSE)
   │  POST /api/sing/stream       (SSE)
   ▼
浏览器 (Vue 3)
   │  POST /api/generate/stream       (SSE)
   │  POST /api/generate/rewrite-section
   │  POST /api/sing/stream           (SSE)
   ▼
FastAPI (backend/main.py)  ── request_logging_middleware：X-Request-ID + JSON 访问日志
   ├── api/generate.py
   │     ├── services/generator.py
   │     │     ├── services/chat_parser.py      聊天记录 → ChatSummary(说话人/关键词/金句/情绪/关系)
   │     │     ├── services/lyric_engine.py     生成主流程（prompt → 校验 → 重写 → LLM 评审）
   │     │     │     ├── lyric_styles.py        风格 / 押韵模式 / few-shot
   │     │     │     ├── lyric_utils.py         JSON 提取 / 规范化 / 纯文本 / LRC / Hook
   │     │     │     ├── lyric_validation.py    押韵 / 结构 / 套话 / 素材覆盖校验
   │     │     │     └── lyric_scoring.py       规则质量分
   │     │     └── services/llm_client.py       openai SDK 异步客户端
   │     └── services/section_rewriter.py       按段落局部改写（副歌同步）
   ├── api/sing.py
   │     └── services/singer.py
   │           ├── services/music_providers.py  http 外部网关（失败自动回退）
   │           ├── agent_os/melody_generator.py 确定性动机旋律（含依字行腔）
   │           └── agent_os/audio_engine.py     兼容入口，re-export：
   │                 ├── audio_core.py          采样率 / 路径 / WAV IO / 声像
   │                 ├── audio_midi.py          多轨 MIDI 编曲与渲染
   │                 ├── audio_vocal.py         共振峰歌声 / edge-tts 朗读
   │                 ├── audio_mixer.py         立体声混音 / 母带 / MP3
   │                 └── audio_resources.py     soundfont / 清理 / 回收
   └── api/chat/parse
```

## 歌词生成链路（SSE 事件）

```text
parse(输入分类) → parse/emotion(聊天素材) → prompt → llm → token(流式已写出的行)
   → [rewrite 校验不通过时] → final
高级模式：generate → candidate × N → rank(LLM 评审) → final
无 API Key：prompt(demo) → token → final
```

局部改写（`/api/generate/rewrite-section`）：

```text
section_index + instruction/preset → build_section_rewrite_messages → llm
   → extract_rewritten_section → apply_section_rewrite（副歌多处同步）
   → validate_payload + evaluate_quality → 返回更新后的完整结果
```

结构化结果（`final.data`）：

```json
{
  "title": "樱花与白裙",
  "style": "抖音伤感",
  "bpm": 92,
  "emotion": "hope",
  "story": {"relationship": "恋人", "turning_point": "...", "ending": "..."},
  "sections": [{"type": "chorus", "lines": ["樱花开了 你没来", "..."]}],
  "hook": "樱花开了 你没来",
  "lyric_text": "纯文本歌词",
  "lyric_marked": "【副歌】\n...",
  "lrc": "[00:00.00] ...",
  "optimized_score": 1.0,
  "optimized_score_details": {"structure": 1.0, "line_length": 1.0, "rhyme": 1.0, "detail": 1.0, "hook": 1.0, "freshness": 1.0}
}
```

## 歌曲生成链路（SSE 事件）

```text
[provider 事件]（MUSIC_PROVIDER=http 且已配置时先尝试外部网关，失败自动回退）
parse → melody(确定性旋律，含段落起拍 + 四声走向)
      → midi(主旋律/和弦/贝斯/鼓，按段落能量 + 鼓点型)
      → synth(渲染伴奏：FluidSynth → pretty_midi 分乐器声像 → numpy 回退)
      → vocal(共振峰歌声，逐字对齐音符音高与起拍)
      → mix(立体声对齐时间轴 + 软限幅 + rms 归一 + ffmpeg MP3 loudnorm)
      → final(audio_url / mp3_url / duration / bpm / key / provider)
```

## 设计取舍

- **为什么默认用本地共振峰合成而不是 edge-tts**：edge-tts 是朗读，整行只有一个音高，且依赖微软在线服务（曾出现 403）；本地共振峰合成按每个字的旋律音高、起拍合成，离线、确定性、可测试。
- **为什么用规则校验而不是 LLM 打分（Simple 模式）**：规则可解释、零额外成本、可写单测；审美判断交给 Advanced 模式的 LLM 评审。
- **为什么输入不直接丢给 LLM**：聊天记录先做素材抽取，prompt 中明确要求引用具体人名/高频词/原话/最后一条，避免模型退回“雨夜烟头站台”套路。
- **为什么把 lyric_engine 拆成五个模块**：风格/示例、工具、校验、评分、流程的变更频率和依赖方向不同；拆开后校验与评分不再反向依赖主流程，单测可以只导入需要的层。
- **为什么外部音乐服务是“可插拔 + 自动回退”**：本地引擎保证离线可用和可测试，外部网关让有 Suno/MiniMax 等服务的用户一键提升音质；网关失败不影响主流程。
- **为什么 chat_parser 和 audio_engine 都保留旧文件作为 re-export 入口**：拆分后调用方和测试的 import 路径零改动，降低合并冲突；新代码可以直接从子模块导入，依赖方向更清晰。
- **为什么局部改写放在独立接口**：整首重写会丢掉满意的段落，只改一段成本低、可控；副歌是重复结构，改写时自动同步所有副歌。
