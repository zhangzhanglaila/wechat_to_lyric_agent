# Changelog

## v2.1.0（2026-12）

### 歌词质量
- 情绪识别升级：加权词典 + 最长匹配 + 否定词翻转；新增关系推测（恋人/朋友/家人/同事/同学）
- 按风格选择押韵方式（even / all / aabb / abab / free），说唱增加双押考核
- 按风格专属 few-shot，结构化输出新增 `story`（关系 / 转折 / 结局）
- 新增 `/api/generate/rewrite-section` 局部改写：预设指令 + 自定义指令，副歌多处自动同步

### 旋律与音频
- 依字行腔：按普通话四声微调旋律走向
- 44.1kHz 立体声多轨：段落能量编排、分乐器声像、每段鼓点型、numpy 鼓组合成
- MP3 导出 loudnorm + 重试；soundfont 流式下载超时与 Windows 文件锁修复
- 可插拔外部音乐生成服务 `MUSIC_PROVIDER=http`，失败自动回退本地引擎

### 前端
- 结果卡片支持按段落改写
- 生成历史（localStorage，最多 20 条）与按错误码的中文引导
- 歌词分享卡片（Canvas 海报 PNG 下载 + 复制歌词）

### 工程与可观测性
- 请求级日志中间件：`X-Request-ID` 透传 + 结构化访问日志
- LLM 客户端重试 / 错误分类 / 流式中断单测
- `lyric_engine.py` 拆分为 styles / utils / validation / scoring / engine
- pytest-cov 接入 CI（核心代码覆盖率 ~81%，门禁 75%）


## v2.0.0（重构）

### 歌词生成
- 新增聊天解析与素材抽取（纯文本 / 微信导出 / WeFlow API / ChatLab 导出）
- 歌词生成改为结构化 JSON prompt（few-shot + 押韵/字数/副歌重复/素材引用/禁用套话）
- 生成后规则校验，不通过定向重写一次；输出 LRC 与可解释质量分
- Simple：单次流式；Advanced：多候选 + LLM 评审
- 未配置 API Key 时进入 Demo 模式

### 歌曲生成
- 确定性动机旋律（同段落复用、正确调性和弦、前奏/过门/尾奏）
- 多轨 MIDI 编曲（主旋律/和弦铺底/贝斯/鼓）
- 本地共振峰歌声合成（逐字对齐音高与起拍、滑音/颤音/气声）
- 混音母带（时间轴对齐、软限幅、响度归一、ffmpeg MP3）
- 支持 full / instrumental / vocal_only / speech 模式与 BPM/音量调节
- 输出目录过期清理

### 前端
- 重做界面：聊天素材卡片、结构化歌词、LRC/歌词复制、质量分维度、候选对比
- 唱歌设置（模式 / BPM / 音量）、取消与重试、下载
- 支持填入示例、导入 JSON/文本文件

### 工程
- 统一配置（pydantic-settings），openai SDK 异步客户端（超时/重试/错误分类）
- 旧版引擎归档到 `agent_os/legacy`
- pytest 40+ 用例、ruff、GitHub Actions CI、Docker / docker-compose
- 清理仓库根目录遗留的测试音频、日志、缓存与空目录
