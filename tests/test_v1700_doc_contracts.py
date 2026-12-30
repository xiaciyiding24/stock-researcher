# -*- coding: utf-8 -*-
"""v17 文档契约：SKILL.md / agent 描述文件保持精简，且文档里的命令与实际 CLI 一致。"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_FRONTMATTER_LIMIT = 6144
DESCRIPTION_LIMIT = 2000


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _frontmatter() -> str:
    return _read("SKILL.md").split("---", 2)[1]


def test_skill_md_stays_concise():
    text = _read("SKILL.md")
    assert len(text.splitlines()) <= 200, f"SKILL.md {len(text.splitlines())} 行"
    assert len(text.encode("utf-8")) <= 16 * 1024, "SKILL.md 体积膨胀"


def test_frontmatter_and_description_budget():
    fm = _frontmatter()
    assert len(fm.encode("utf-8")) <= SKILL_FRONTMATTER_LIMIT
    lines = fm.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("description:"))
    block = []
    for ln in lines[start + 1:]:
        if ln and not ln.startswith((" ", "\t")):
            break
        block.append(ln)
    assert len("\n".join(block).encode("utf-8")) < DESCRIPTION_LIMIT


def test_skill_md_keeps_iron_laws_and_disclaimer():
    text = _read("SKILL.md")
    for key in ("数据不装", "预测不装", "评分≠盈利保证", "unavailable", "免责声明"):
        assert key in text, f"SKILL.md 缺少 {key}"
    assert "不构成任何形式的投资建议" in text


def test_skill_md_subcommands_match_cli():
    src = _read("scripts/research_hub_cli.py")
    subs = set(re.findall(r'sub\.add_parser\(\s*"([a-z]+)"', src))
    assert {"doctor", "live", "analyze", "cases", "file",
            "batch", "portfolio", "diff", "formats", "export"} <= subs
    text = _read("SKILL.md")
    missing = sorted(name for name in subs if f"`{name}`" not in text)
    assert not missing, f"SKILL.md 未列出子命令：{missing}"


def test_skill_md_flags_exist_in_cli():
    known = set()
    for rel in ("scripts/research_hub_cli.py", "scripts/stock_predict.py", "run_voice.py"):
        known |= set(re.findall(r'["\'](--[a-z0-9-]+)', _read(rel)))
    used = set(re.findall(r"(--[a-z][a-z0-9-]+)", _read("SKILL.md")))
    missing = sorted(used - known)
    assert not missing, f"SKILL.md 引用了不存在的参数：{missing}"


def test_agent_prompt_file_contract():
    text = _read("agents/stock-researcher.md")
    assert len(text.splitlines()) <= 120, f"agent 描述 {len(text.splitlines())} 行"
    assert "name: stock-researcher" in text
    assert "约束" in text
    assert "免责" in text or "投资建议" in text
    # 与 SKILL.md 同口径：不得教 Agent 输出确定性买卖指令
    assert "不构成任何投资建议" in text


def test_plugin_display_description_length():
    plugin = json.loads(_read(".codebuddy-plugin/plugin.json"))
    zh = plugin["displayDescription"]["zh"]
    assert 40 <= len(zh) <= 50, f"{len(zh)} 字"
