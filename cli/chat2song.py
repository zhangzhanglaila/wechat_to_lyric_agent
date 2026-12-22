"""
WeChat2Song CLI - 命令行生成歌词 / 诗歌 / 歌曲

使用与 Web 后端相同的 v2 链路（聊天素材抽取 → 结构化 JSON prompt → 规则校验 → 定向重写
→ 可选唱歌合成），不再依赖旧版 legacy 引擎：

    # 生成歌词（Demo 模式无需 API Key）
    python -m cli.chat2song --input examples/example_chat.txt --mode lyrics --style douyin_sad

    # 写文件 + 生成歌曲 mp3
    python -m cli.chat2song --input examples/example_chat.txt --style pop \
        --out lyrics.txt --sing --sing-mode full

    # 局部改写第 3 段（下标从 0 开始）
    python -m cli.chat2song --input examples/example_chat.txt --rewrite 2 --preset more_poetic

    # 高级模式：多候选 + LLM 评审
    python -m cli.chat2song --input chat.json --advanced --candidates 3
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.config import get_settings  # noqa: E402
from backend.schemas.generate import GenerateRequest, SectionRewriteRequest  # noqa: E402
from backend.schemas.sing import SingRequest  # noqa: E402
from backend.services.generator import stream_generate_async  # noqa: E402
from backend.services.section_rewriter import rewrite_section_service  # noqa: E402
from backend.services.singer import stream_sing_async  # noqa: E402


async def run_generate(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    raw_text = _read_input(args.input)
    req = GenerateRequest(
        text=raw_text,
        mode=args.mode,
        style=args.style,
        expression=args.expression,
        lyric_density=args.lyric_density,
        intensity=args.intensity,
        advanced_mode=args.advanced,
        candidates=args.candidates,
    )
    final: Optional[Dict[str, Any]] = None
    async for evt in stream_generate_async(req):
        step = evt.get("step")
        if step == "token":
            continue
        if args.verbose or step in ("parse", "emotion", "rewrite", "rank", "error", "final"):
            msg = evt.get("msg", "")
            if msg:
                print(f"[{step}] {msg}", file=sys.stderr)
        if step == "error":
            raise SystemExit(f"生成失败：{evt.get('msg', '未知错误')}（{evt.get('data', {}).get('code', '')}）")
        if step == "final":
            final = evt.get("data")
    return final


async def run_rewrite(args: argparse.Namespace, final: Dict[str, Any]) -> Dict[str, Any]:
    lyric = {
        "title": final.get("title", ""),
        "style": final.get("style_key") or args.style or "",
        "bpm": final.get("bpm", 0),
        "emotion": final.get("emotion", ""),
        "story": final.get("story", {}),
        "sections": final.get("sections", []),
    }
    req = SectionRewriteRequest(
        lyric=lyric,
        section_index=args.rewrite,
        preset=args.preset,
        instruction=args.instruction or "",
        style=final.get("style_key") or args.style,
        mode=args.mode,
        chat_summary=final.get("chat_summary"),
    )
    result = await rewrite_section_service(req)
    # 保持与 GenerateResponse 相同的字段，方便后续 --sing
    return {**final, **result}


async def run_sing(args: argparse.Namespace, final: Dict[str, Any]) -> Optional[str]:
    lyrics = final.get("lyric_marked") or final.get("optimized_text") or ""
    req = SingRequest(
        lyrics=lyrics,
        style=final.get("style_key") or args.style or "heartbreak",
        mode=args.sing_mode,
    )
    audio_path = None
    async for evt in stream_sing_async(req):
        step = evt.get("step")
        if step in ("provider", "error", "final") or args.verbose:
            msg = evt.get("msg", "")
            if msg:
                print(f"[sing:{step}] {msg}", file=sys.stderr)
        if step == "error":
            raise SystemExit(f"唱歌失败：{evt.get('msg', '未知错误')}")
        if step == "final":
            audio_path = evt.get("data", {}).get("audio_path")
    return audio_path


def print_result(final: Dict[str, Any], explain: bool) -> None:
    meta = f"《{final.get('title', '')}》 | {final.get('style', '')} | BPM {final.get('bpm', 0)} | 情绪 {final.get('emotion', '')}"
    if final.get("path") == "demo":
        meta += " | Demo 模式"
    print("=" * 56)
    print(meta)
    print("=" * 56)
    print(final.get("lyric_marked") or final.get("optimized_text") or "")
    print("-" * 56)
    print(f"Hook: {final.get('hook', '')}")
    print(f"质量分: {final.get('optimized_score', 0):.2f}  {final.get('optimized_score_details', {})}")
    if explain:
        summary = final.get("chat_summary") or {}
        if summary:
            print(f"聊天素材: {summary.get('message_count', 0)} 条 / 说话人 {[p.get('name') for p in summary.get('participants', [])]}")
            print(f"关系推测: {summary.get('relationship') or '—'}   情绪: {summary.get('emotion')}")
            print(f"高频词: {'、'.join(summary.get('keywords', []))}")
        story = final.get("story") or {}
        if story:
            print("故事线: " + " / ".join(f"{k}={v}" for k, v in story.items()))
        if final.get("issues"):
            print("遗留问题: " + "；".join(final["issues"]))
        if final.get("lrc"):
            print("LRC:\n" + final["lrc"])


def _read_input(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat2song",
        description="WeChat2Song CLI - 聊天记录 / 主题 → 中文歌词 / 诗歌 / 歌曲",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--input", "-i", required=True, help="输入文件（聊天文本 / WeFlow / ChatLab JSON，- 表示 stdin）")
    parser.add_argument("--mode", default="lyrics", choices=["lyrics", "poem"], help="lyrics 歌词 / poem 诗歌")
    parser.add_argument("--style", default=None, help="风格 key（douyin_sad / rap / pop / folk / modern ...）")
    parser.add_argument("--expression", default=None, choices=["direct", "metaphor", "self_mock"])
    parser.add_argument("--lyric-density", default=None, choices=["short", "medium", "long"])
    parser.add_argument("--intensity", type=float, default=None, help="情绪强度 0.0~1.0")
    parser.add_argument("--advanced", action="store_true", help="高级模式：多候选 + LLM 评审")
    parser.add_argument("--candidates", type=int, default=2, help="高级模式候选数（1~3）")
    parser.add_argument("--rewrite", type=int, default=None, metavar="IDX", help="改写第 IDX 段（从 0 开始）")
    parser.add_argument("--preset", default=None, help="改写预设：shorter/longer/more_colloquial/more_poetic/rhyme/change_hook")
    parser.add_argument("--instruction", default="", help="自定义改写要求")
    parser.add_argument("--sing", action="store_true", help="同时生成歌曲")
    parser.add_argument("--sing-mode", default="full", choices=["full", "instrumental", "vocal_only", "speech"])
    parser.add_argument("--out", default=None, help="保存歌词文件的路径（.json 保存结构化结果）")
    parser.add_argument("--json", action="store_true", help="将最终结构化结果以 JSON 输出到 stdout")
    parser.add_argument("--no-explain", action="store_true", help="不打印聊天素材 / 故事线 / LRC")
    parser.add_argument("--verbose", "-v", action="store_true")
    return parser


async def _main(args: argparse.Namespace) -> None:
    final = await run_generate(args)
    if not final:
        raise SystemExit("未生成任何结果")
    if args.rewrite is not None:
        final = await run_rewrite(args, final)
    audio_path = None
    if args.sing:
        audio_path = await run_sing(args, final)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            if args.out.endswith(".json"):
                json.dump(final, f, ensure_ascii=False, indent=2)
            else:
                f.write(final.get("lyric_marked") or final.get("optimized_text") or "")
        print(f"已保存歌词：{args.out}", file=sys.stderr)
    if args.json:
        print(json.dumps(final, ensure_ascii=False, indent=2))
    else:
        print_result(final, explain=not args.no_explain)
    if audio_path:
        print(f"歌曲已生成：{audio_path}")
    else:
        settings = get_settings()
        if args.sing:
            print("未生成音频文件", file=sys.stderr)


def _force_utf8_stdio() -> None:
    """Windows 管道/重定向下默认可能是 GBK，这里统一成 UTF-8 避免 JSON 输出乱码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def main() -> None:
    _force_utf8_stdio()
    args = build_parser().parse_args()
    try:
        asyncio.run(_main(args))
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
