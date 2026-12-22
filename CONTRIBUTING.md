# 贡献指南

## 开发环境

```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
cd frontend && npm install && cd ..
```

## 提交前检查

```bash
python -m pytest tests -q
python -m ruff check backend agent_os/melody_generator.py agent_os/audio_engine.py tests
cd frontend && npm run build
```

## 可贡献的方向

- 新的风格 few-shot 示例（`backend/services/lyric_engine.py` 的 `FEWSHOT_*` 与 `STYLE_GUIDE`）
- 聊天导出格式适配（`backend/services/chat_parser.py`）
- 旋律 / 编曲 / 共鸣峰参数调优（`agent_os/`）
- 前端交互与分享卡片
- 文档与脱敏样例

## 约定

- 不要在提交中包含真实聊天记录、API Key、生成的音频或 `output/`
- 新功能请附带对应测试（`tests/`）
- 提交信息使用 `feat:` / `fix:` / `refactor:` / `docs:` / `chore:` 前缀
