# Changelog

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
