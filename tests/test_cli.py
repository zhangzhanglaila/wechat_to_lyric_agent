import json

import pytest

from cli import chat2song


def test_cli_demo_generate_writes_text_and_json(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    from backend.config import reset_settings_cache

    reset_settings_cache()
    out = tmp_path / "lyrics.txt"
    chat2song.main.__globals__["sys"].argv = [
        "chat2song", "--input", "examples/example_chat.txt", "--mode", "lyrics", "--style", "douyin_sad",
        "--out", str(out), "--json", "--no-explain",
    ]
    chat2song.main()
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "【副歌】" in text
    data = json.loads(capsys.readouterr().out)
    assert data["path"] == "demo"
    assert data["title"] == "樱花与白裙"
    assert "礼物" in data["lyric_marked"] or "拉钩" in data["lyric_marked"]
    reset_settings_cache()


@pytest.mark.asyncio
async def test_cli_rewrite_section_demo(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    from backend.config import reset_settings_cache

    reset_settings_cache()
    import argparse

    args = argparse.Namespace(
        input="examples/example_chat.txt", mode="lyrics", style="douyin_sad", expression=None,
        lyric_density=None, intensity=None, advanced=False, candidates=2, verbose=False,
    )
    final = await chat2song.run_generate(args)
    assert final is not None
    rewrite_args = argparse.Namespace(
        rewrite=2, preset="change_hook", instruction="", mode="lyrics", style="douyin_sad",
    )
    rewritten = await chat2song.run_rewrite(rewrite_args, final)
    assert rewritten["demo"] is True
    assert rewritten["sections"][2]["lines"] != final["sections"][2]["lines"]
    # 副歌出现两处，改写一处时另一处同步
    if rewritten["sections"][2]["type"] == "chorus":
        assert rewritten["sections"][5]["lines"] == rewritten["sections"][2]["lines"]
    reset_settings_cache()
