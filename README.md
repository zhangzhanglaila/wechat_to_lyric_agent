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
咖啡店 靠窗的座位
你穿着白裙 低下头笑
【主歌】
小明说我紧张得 话都说不清
我只好把喜欢 藏进那杯拿铁
你说的每句 我都刻进时节
你说这是 我们说好的誓约
【预副歌】
可后来 消息停在了那天
【副歌】
樱花开了 你没来
白裙子 还停在脑海
说好的 永远都在
怎么就散成尘埃
...
```

可试听成品：[`examples/demo_output/example_song.mp3`](examples/demo_output/example_song.mp3)（约 1 分 46 秒，92 BPM，A 小调，共振峰歌声 + 多轨编曲）。

> 音频是本地合成的“电子人声”demo 级别效果；歌词质量取决于你配置的 LLM（默认 DeepSeek）。

## 核心能力

### 1. 聊天记录理解（借鉴 [WeFlow](https://github.com/hicccc77/WeFlow)）

- 支持三种输入：纯文本 `昵称：内容`、微信导出样式（`昵称 2024-01-01 12:00:00` + 换行内容）、JSON
- 兼容 **WeFlow HTTP API** 消息格式（`senderUsername/accountName/groupNickname/isSend/createTime`，显示名回退链与 WeFlow 一致）
- 兼容 **ChatLab** 导出格式（`members[] + messages[]`）
- 抽取并展示：说话人占比、高频词（jieba 词性过滤）、原话金句、最后一条消息、时间跨度、情绪倾向
- 歌词 prompt 强制引用至少 2~3 个聊天素材，拒绝空泛抒情

### 2. 歌词生成

- 单次 LLM 调用输出**结构化 JSON**（标题 / 风格 / BPM / 情绪 / 段落 / 行）
- Prompt 带 2 个高质量 few-shot，并写明硬性规则：副歌重复、偶数行押韵、每行字数、禁止套话意象
- 生成后自动校验（押韵率、字数、副歌重复、素材引用、禁用套话），不通过则**定向重写一次**
- 流式 token 实时显示已写出的歌词行
- 输出含 LRC 时间轴，以及可解释的规则质量分（结构/句长/押韵/素材引用/Hook/去套话）
- **高级模式**：并发多候选 + LLM 评审（hook / imagery / fit / craft）选出最优
- 诗歌模式：现代诗 / 古典诗 / 意象派 / 日记体

### 3. 歌词 → 歌曲

- **确定性旋律生成**：同一歌词 + 风格永远得到同一旋律；主歌/副歌/桥段各自复用动机，两次副歌旋律完全一致；正确调性和弦进行；前奏 / 过门 / 尾奏
- **多轨编曲**：主旋律 + 和弦铺底 + 贝斯 + 轻鼓点（MIDI → pretty_midi / FluidSynth 渲染）
- **共振峰歌声合成（本地、无需联网）**：按拼音韵母选 F1/F2/F3 共振峰，声母做爆破/擦音/鼻音处理，带滑音、颤音、气声；每个字严格落在旋律的音高与起拍上
- **混音母带**：人声与伴奏时间轴对齐、软限幅、响度归一，ffmpeg 导出 MP3（loudnorm）
- 模式：歌声+伴奏 / 纯伴奏 / 纯人声 / TTS 朗读对照（可选 edge-tts，失败自动回退本地合成）
- 可调 BPM、伴奏音量、人声音量；自动清理过期输出文件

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
| `DEMO_MODE` | `0` | 设为 `1` 强制 Demo 模式（即使配了 Key） |
| `SING_OUTPUT_DIR` | `output/sing` | 生成音频目录 |
| `FFMPEG_PATH` | 自动查找 | ffmpeg 可执行文件路径 |
| `SOUNDFONT_PATH` | `assets/soundfonts/TimGM6mb.sf2` | Soundfont 路径 |
| `OUTPUT_RETENTION_HOURS` | `24` | 生成音频保留小时数 |
| `MAX_OUTPUT_FILES` | `200` | 生成音频最大保留数量 |
| `LLM_TIMEOUT_SECONDS` / `LLM_MAX_RETRIES` | `60` / `2` | LLM 超时与重试 |

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/health` | 健康检查与当前模式 |
| `GET` | `/api/test_llm` | LLM 连通性测试 |
| `POST` | `/api/chat/parse` | 解析聊天记录并抽取素材 |
| `POST` | `/api/generate` | 同步生成歌词/诗歌 |
| `POST` | `/api/generate/stream` | **SSE 流式生成**（parse → prompt → token → [rewrite] → final） |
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
    chat_parser.py         # 聊天解析 + 素材提取（WeFlow / ChatLab 兼容）
    lyric_engine.py        # 结构化歌词 prompt / 校验 / 重写 / 评分 / LRC / LLM 评审
    llm_client.py          # openai SDK 异步客户端（超时/重试/错误分类）
    generator.py           # 歌词生成编排（SSE）
    singer.py              # 歌曲生成编排（SSE）
    demo_data.py           # Demo 模式样例

agent_os/
  melody_generator.py      # 确定性动机旋律生成
  audio_engine.py          # 多轨编曲 / 共振峰歌声合成 / 混音母带
  legacy/                  # 旧版实验性引擎（仅 CLI 使用）

frontend/                  # Vue 3 + Vite + Tailwind UI
cli/chat2lyric_agent.py    # 命令行歌词生成（使用 legacy 引擎）
tests/                     # pytest（聊天解析 / 歌词引擎 / 歌曲引擎）
examples/
  example_chat.txt         # 示例聊天记录
  demo_output/             # 示例歌词 + 生成音频
```

## 测试

```bash
python -m pytest tests -q
python -m ruff check backend agent_os/melody_generator.py agent_os/audio_engine.py tests
```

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
