# Roadmap

目标是让项目从“可运行原型”变成“路人看完 README 就愿意试、试完愿意 star 的中文 AI 音乐工具”。

## 已完成（v2 重构）

- [x] 仓库结构规范化：`cli/ tests/ examples/ docs/`，清理误提交的二进制与临时文件
- [x] 聊天记录解析：纯文本 / 微信导出样式 / WeFlow API / ChatLab（借鉴 WeFlow 的字段与显示名回退链）
- [x] 歌词生成重写：聊天素材抽取 + 结构化 JSON prompt + few-shot + 规则校验 + 定向重写
- [x] 高级模式：多候选 + LLM 评审（替代原规则打分器）
- [x] 歌曲生成重写：确定性动机旋律 + 多轨编曲 + 本地共振峰歌声合成 + 混音母带 + MP3 导出
- [x] 前端重做：聊天素材卡片、结构化歌词、唱歌模式/语速/音量、取消/重试、下载
- [x] 工程化：统一配置、openai SDK 异步客户端、pytest（40+ 用例）、ruff、GitHub Actions、Docker Compose
- [x] 无 API Key 的 Demo 模式 + 示例成品音频
- [x] 旧版引擎归档到 `agent_os/legacy`

## 下一步

### P1 质量
- [ ] 接入可插拔外部音乐生成 provider（Suno 兼容 / MiniMax / Mureka / ACE-Step 本地服务）
- [ ] 旋律生成考虑歌词声调（四声走向）与节奏型（切分、附点）
- [ ] 更多风格预设与更高质量的 few-shot（按风格各一份）
- [ ] 歌词押韵改用更完整的十三辙 / 中华新韵表

### P2 体验
- [ ] 生成历史（localStorage + 后端列表）
- [ ] 分享卡片（歌词海报图 + 二维码）
- [ ] 上传微信导出文件自动识别格式
- [ ] 英语 / 粤语歌词支持

### P3 社区
- [ ] Release v2.0.0 与 demo 样例集
- [ ] 技术文章（聊天 → 歌词 → 歌曲管线、SSE 流式实践）
- [ ] 仓库 topics 与中文社区分享
