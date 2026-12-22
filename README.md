<p align="center">
  <b>WeChat2Song</b><br/>
  微信聊天记录 → 中文歌词 → 可播放歌曲
</p>

<p align="center">
  把一段微信聊天粘贴进来，生成有细节、有画面、能唱的中文歌词，<br/>
  再一键合成一首带旋律、编曲和歌声的歌曲 demo。
</p>

<p align="center">
  <a href="#快速开始"><img src="https://img.shields.io/badge/Quick%20Start-Docker%20%7C%20local-00A1D6" alt="Quick Start"></a>
  <a href="../../actions/workflows/ci.yml"><img src="../../actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Vue-3-42B883?logo=vue.js&logoColor=white" alt="Vue">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License">
</p>

> **没有 API Key 也能跑**：未配置 `OPENAI_API_KEY` 时自动进入 Demo 模式，返回内置样例，完整走过「解析 → 歌词 → 编曲 → 歌声 → 混音」全流程。

## 效果示例

输入（`examples/example_chat.txt` 节选）：

```text
小明：亲爱的，新年快乐！
小红：新年快乐呀～今年是我们在一起的第三年了
小红：记得我们第一次见面是在咖啡店
小明：你当时穿了一条白裙子
小明：下周我们一起去看樱花吧
小红：拉钩上吊，一百年不许变
```

输出歌词（Demo 模式，`examples/demo_output/example_lyrics.txt`）：

```text
【开场】
把「礼物」写了又删
你穿着白裙 低下头笑
【主歌】
小明说我紧张得 话都说不清
我只好把喜欢 藏在心里面
我也是，爱你哟
你说这是 我们说好的永远
【副歌】
说好的 永远都在
白裙子 还停在脑海
礼物 还留在口袋
怎么就 散成尘埃
...
```

更多脱敏样例（聊天原文 → Demo 歌词）在 `examples/`：
`example_breakup.txt`（失恋）、`example_confession.txt`（告白）、`example_graduation.txt`（毕业）、`example_group.txt`（群聊搞笑），对应歌词见 `examples/demo_output/`。

可试听成品：[`examples/demo_output/example_song.mp3`](examples/demo_output/example_song.mp3)（约 1 分 46 秒，92 BPM，A 小调，共振峰歌声 + 多轨编曲）。

> 音频是本地合成的“电子人声”demo 级别效果；歌词质量取决于你配置的 LLM（默认 DeepSeek）。

## 核心能力

### 1. 聊天记录理解（借鉴 [WeFlow](https://github.com/hicccc77/WeFlow)）

- 支持三种输入：纯文本 `昵称：内容`、微信导出样式（`昵称 2024-01-01 12:00:00` + 换行内容）、JSON
- 兼容 **WeFlow** 导出格式：TXT（`2024-01-01 12:00:00 '昵称'` + 换行内容）、Markdown（`## 时间 昵称`，自动去掉引用块 `> `）、详细 JSON（`senderUsername/accountName/groupNickname/isSend/createTime`，显示名回退链与 WeFlow 一致）、ArkMe JSON（`senders[] + senderID`）
- 兼容 **ChatLab** 导出格式（`members[] + messages[]` 及 JSONL 逐行变体）
- 抽取并展示：说话人占比、高频词（jieba 词性过滤）、原话金句、最后一条消息、时间跨度、情绪倾向（加权词典 + 否定词翻转 + 最长匹配）、关系推测（恋人/朋友/家人/同事/同学）
- 歌词 prompt 强制引用至少 2~3 个聊天素材，拒绝空泛抒情

### 2. 歌词生成

- 单次 LLM 调用输出**结构化 JSON**（标题 / 风格 / BPM / 情绪 / story 故事线 / 段落 / 行）
- Prompt 按风格选择 few-shot（抖音伤感 / 说唱 / 民谣 / 流行 / 诗歌各有专属示例），并写明硬性规则：副歌重复、押韵、每行字数、禁止套话意象
- **按风格自动选择押韵方式**：`even` 偶行押韵 / `all` 全押 / `aabb` / `abab` / `free`（现代诗），说唱额外考核**双押率**；韵母按**十三辙**分组判定（发花/言前/江阳/中东等）
- 生成后自动校验（押韵率、字数、副歌重复、素材引用、禁用套话），不通过则**定向重写一次**
- 流式 token 实时显示已写出的歌词行
- 输出含 LRC 时间轴，以及可解释的规则质量分（结构/句长/押韵/素材引用/Hook/去套话，说唱含双押）
- **按段落局部改写**：不满意某一段时，只重写这一段（更短 / 更长 / 更口语 / 更诗意 / 押韵 / 换 Hook / 自定义指令），副歌多处自动同步
- **高级模式**：并发多候选 + LLM 评审（hook / imagery / fit / craft）选出最优
- 诗歌模式：现代诗 / 古典诗 / 意象派 / 日记体

### 3. 歌词 → 歌曲

- **确定性旋律生成**：同一歌词 + 风格永远得到同一旋律；主歌/副歌/桥段各自复用动机，两次副歌旋律完全一致；正确调性和弦进行；前奏 / 过门 / 尾奏
- **依字行腔**：按普通话四声微调旋律走向（三/四声下行、一/二声上行），唱起来更顺
- **多轨编曲（44.1kHz 立体声）**：主旋律 + 和弦铺底（声像偏移）+ 贝斯 + 鼓组，按段落能量编排（前奏 0.55 → 副歌 1.0 → 尾奏 0.42），每段不同鼓点型；pretty_midi / FluidSynth 渲染，失败回退 numpy 合成
- **共振峰歌声合成（本地、无需联网）**：按拼音韵母选 F1/F2/F3 共振峰，声母做爆破/擦音/鼻音处理，带滑音、颤音、气声；每个字严格落在旋律的音高与起拍上
- **混音母带**：人声与伴奏时间轴对齐、软限幅、rms 归一，ffmpeg 导出 MP3（loudnorm，带重试）
- **可插拔外部音乐生成服务**：设置 `MUSIC_PROVIDER=http` 可转发到 Suno/MiniMax/Mureka/ACE-Step 兼容网关，失败自动回退本地引擎（前端会提示已回退）
- 模式：歌声+伴奏 / 纯伴奏 / 纯人声 / TTS 朗读对照（可选 edge-tts，失败自动回退本地合成）
- 可调 BPM、伴奏音量、人声音量；自动清理过期输出文件

### 4. 界面与体验

- 生成历史（localStorage，最多 20 条）一键恢复之前的歌词与参数，可单条删除或清空
- 歌词分享卡片：Canvas 绘制 960×1280 海报，可下载 PNG / 复制歌词
- 失败时按错误码给出中文引导（未配置 Key / Key 无效 / 限流 / 超时 / 唱歌超时等）
- 所有响应带 `X-Request-ID`，后端日志为结构化 JSON，便于排查一次生成的全链路

## 命令行使用

```bash
# Demo 模式直接体验（无需 API Key）：生成歌词
python -m cli.chat2song --input examples/example_chat.txt --mode lyrics --style douyin_sad

# 保存歌词并同时生成歌曲
python -m cli.chat2song --input examples/example_chat.txt --style pop --out lyrics.txt --sing

# 局部改写第 3 段（下标从 0 开始）
python -m cli.chat2song --input examples/example_chat.txt --rewrite 2 --preset more_poetic
```

`cli/chat2song.py` 与 Web 后端共用同一套聊天解析、歌词校验、局部改写与唱歌引擎。

## 快速开始

### 方式一：Docker Compose（推荐）

```bash
cp .env.example .env   # 可选：填入 OPENAI_API_KEY，不填则以 Demo 模式运行
docker compose up --build
```

打开 <http://localhost:8000>。

### 方式二：本地运行

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

cd frontend && npm install && npm run build && cd ..

# 可选：配置文件（不配置则 Demo 模式）
cp .env.example .env

python -m backend.main
```

打开 <http://localhost:8000>，接口文档在 <http://localhost:8000/docs>。

> 可选依赖：`ffmpeg`（导出 MP3）、`assets/soundfonts/TimGM6mb.sf2`（更真实的伴奏音色）。两者都缺失时会自动回退，不影响运行。

前端开发：

```bash
cd frontend
npm run dev   # http://localhost:5173，自动代理 /api 到 8000
```

## 配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `OPENAI_API_KEY` | 空 | LLM Key；为空自动进入 Demo 模式 |
| `OPENAI_API_BASE` | `https://api.deepseek.com/v1` | 任意 OpenAI 兼容接口 |
| `MODEL_NAME` | `deepseek-chat` | 模型名 |

可切换的模型服务（只需改 `OPENAI_API_BASE` + `MODEL_NAME` + 对应 Key）：

| 服务 | `OPENAI_API_BASE` | `MODEL_NAME` 示例 |
|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| SiliconFlow | `https://api.siliconflow.cn/v1` | `Qwen/Qwen2.5-7B-Instruct` |
| 本地 Ollama | `http://localhost:11434/v1` | `qwen2.5:7b` |
| `DEMO_MODE` | `0` | 设为 `1` 强制 Demo 模式（即使配了 Key） |
| `SING_OUTPUT_DIR` | `output/sing` | 生成音频目录 |
| `FFMPEG_PATH` | 自动查找 | ffmpeg 可执行文件路径 |
| `SOUNDFONT_PATH` | `assets/soundfonts/TimGM6mb.sf2` | Soundfont 路径 |
| `OUTPUT_RETENTION_HOURS` | `24` | 生成音频保留小时数 |
| `MAX_OUTPUT_FILES` | `200` | 生成音频最大保留数量 |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` | `60` / `2` | LLM 超时与重试 |
| `MUSIC_PROVIDER` | `local` | `local` 本地引擎；`http` 转发到外部音乐生成网关 |
| `MUSIC_API_BASE` | 空 | 外部网关地址（`POST /generate`，可选轮询 `GET /tasks/{id}`） |
| `MUSIC_API_KEY` | 空 | 外部网关鉴权 Key |

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/health` | 健康检查与当前模式 |
| `GET` | `/api/test_llm` | LLM 连通性测试 |
| `POST` | `/api/chat/parse` | 解析聊天记录并抽取素材 |
| `POST` | `/api/generate` | 同步生成歌词/诗歌 |
| `POST` | `/api/generate/stream` | **SSE 流式生成**（parse → prompt → token → [rewrite] → final） |
| `POST` | `/api/generate/rewrite-section` | 局部改写某一段（预设指令或自定义），副歌自动同步 |
| `POST` | `/api/sing` | 同步生成歌曲 |
| `POST` | `/api/sing/stream` | **SSE 流式生成歌曲**（parse → melody → midi → synth → vocal → mix → final） |
| `GET` | `/api/sing/audio/{filename}` | 下载生成的音频 |

示例：

```bash
curl -N -X POST http://localhost:8000/api/generate/stream \
  -H "Content-Type: application/json" \
  -d '{"text":"小明：下周一起去看樱花吧\n小红：拉钩上吊，一百年不许变","mode":"lyrics","style":"douyin_sad"}'

curl -N -X POST http://localhost:8000/api/sing/stream \
  -H "Content-Type: application/json" \
  -d '{"lyrics":"樱花开了 你没来\n白裙子 还停在脑海","style":"douyin_sad","mode":"full"}'
```

## 项目结构

```text
backend/
  main.py                  # FastAPI 入口（lifespan 清理、/api/health、全局异常）
  config.py                # pydantic-settings 统一配置
  api/generate.py          # 歌词 / 聊天解析 / LLM 测试接口
  api/sing.py              # 唱歌与音频下载接口
  schemas/                 # 请求 / 响应模型
  services/
    chat_parser.py         # 兼容入口（re-export chat_* 模块）
    chat_models.py         # ChatMessage / ChatSummary
    chat_parse.py          # 纯文本 / 微信导出 / JSON / WeFlow / ChatLab 解析
    chat_emotion.py        # 加权情绪识别与关系推测
    chat_summary.py        # 关键词 / 金句 / 时间跨度 / 故事线索
    lyric_styles.py        # 风格 / 押韵模式 / few-shot 示例
    lyric_utils.py         # JSON 提取、规范化、纯文本 / LRC / Hook
    lyric_validation.py    # 押韵、结构、套话、素材覆盖校验
    lyric_scoring.py       # 透明规则质量评分
    lyric_engine.py        # 歌词 prompt 构建 / 生成主流程 / LLM 评审 / 局部改写
    section_rewriter.py    # 按段落局部改写服务
    llm_client.py          # openai SDK 异步客户端（超时/重试/错误分类）
    generator.py           # 歌词生成编排（SSE）
    music_providers.py     # 可插拔外部音乐生成服务（http 网关 + 自动回退）
    singer.py              # 歌曲生成编排（SSE）
    demo_data.py           # Demo 模式样例

agent_os/
  melody_generator.py      # 确定性动机旋律生成（依字行腔）
  audio_engine.py          # 兼容入口（re-export 下列模块）
  audio_core.py            # 采样率 / 路径配置 / WAV IO / 声像与重采样
  audio_midi.py            # 多轨 MIDI 编曲与渲染（FluidSynth / pretty_midi / numpy）
  audio_vocal.py           # 共振峰歌声合成与 edge-tts 朗读
  audio_mixer.py           # 混音 / 母带 / ffmpeg MP3 导出
  audio_resources.py       # soundfont 下载校验 / 临时文件清理 / 输出目录回收
  legacy/                  # 旧版实验性引擎（仅旧 CLI 兼容使用）

frontend/                  # Vue 3 + Vite + Tailwind UI
cli/chat2song.py           # 命令行歌词/改写/歌曲生成（与 Web 后端同一条 v2 链路）
cli/chat2lyric_agent.py    # 旧版命令行入口（legacy 引擎，保留兼容）
tests/                     # pytest（聊天解析 / 歌词引擎 / 歌曲引擎）
examples/
  example_chat.txt         # 示例聊天记录
  demo_output/             # 示例歌词 + 生成音频
```

## 测试

```bash
python -m pytest tests -q --cov --cov-report=term   # 约 90 项用例，核心代码覆盖率 ~81%
python -m ruff check backend agent_os tests --exclude agent_os/legacy
```

CI 同时跑后端 lint + 覆盖率门禁（≥75%）与前端 `npm run build`。

## 隐私说明

本项目适合本地运行。聊天记录只在你本机服务和你配置的模型 API 之间流转；处理真实聊天记录前请先脱敏姓名、电话、地址、账号和私密内容。

## 已知限制

- 歌声是本地共振峰合成的电子人声，**不是**真唱或商用级歌声模型；歌词质量取决于所用模型。
- 伴奏默认使用 pretty_midi 内置合成；安装 FluidSynth + Soundfont 后音色更好。
- 微信数据库直读不在本项目范围内；请使用 WeFlow / ChatLab 等工具导出后再导入 JSON 或文本。

## Roadmap

详见 [ROADMAP.md](ROADMAP.md)。

## License

MIT License. See [LICENSE](LICENSE).
