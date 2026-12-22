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

> 已完成的改进同步勾选；新增：按段落局部改写、请求级日志中间件、pytest-cov 覆盖率门禁。

### P1 质量
- [x] 接入可插拔外部音乐生成 provider（`MUSIC_PROVIDER=http` 网关协议 + 失败自动回退本地引擎）
- [x] 旋律生成考虑歌词声调（四声走向，依字行腔）；节奏型增强仍可继续打磨
- [x] 按风格各自的 few-shot（抖音伤感 / 说唱 / 民谣 / 流行 / 诗歌）
- [x] 歌词押韵改用更完整的十三辙表（13 组韵母归类，见 lyric_validation.RHYME_GROUPS）

### P2 体验
- [x] 生成历史（localStorage，最多 20 条，可恢复/删除/清空）；后端列表可在后续补充
- [x] 分享卡片（Canvas 歌词海报 PNG 下载 + 复制歌词）；二维码可在后续补充
- [x] 导入 JSON / 文本文件（自动识别纯文本 / 微信导出 / WeFlow / ChatLab 格式）
- [ ] 英语 / 粤语歌词支持

### P3 社区
- [ ] Release v2.0.0 与 demo 样例集
- [ ] 技术文章（聊天 → 歌词 → 歌曲管线、SSE 流式实践）
- [ ] 仓库 topics 与中文社区分享
