# -*- coding: utf-8 -*-
"""纯文本上传安全回归：项目根目录不得含二进制配图。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import clean


def test_source_tree_contains_no_binary_files():
    files = list(clean._root_upload_files())
    assert files
    binary_reasons = {"二进制扩展名", "二进制文件头", "含 NUL 字节", "非 UTF-8 编码"}
    bad = [(clean._rel(p.relative_to(ROOT)), clean._is_text_file(p)[1])
           for p in files if clean._is_text_file(p)[1] in binary_reasons]
    assert bad == []


def test_binary_scan_includes_dist_directory(tmp_path, monkeypatch):
    fake_root = tmp_path / "skill"
    (fake_root / "dist").mkdir(parents=True)
    (fake_root / "dist" / "old.zip").write_bytes(b"PK\x03\x04fake")
    monkeypatch.setattr(clean, "SKILL_DIR", fake_root)
    found = clean._scan_binary()
    assert [p.name for p in found] == ["old.zip"]


def test_root_upload_scan_includes_dist_and_disallowed_names(tmp_path, monkeypatch):
    fake_root = tmp_path / "skill"
    (fake_root / "dist").mkdir(parents=True)
    (fake_root / "dist" / "old.zip").write_bytes(b"PK\x03\x04fake")
    (fake_root / ".gitignore").write_text("*.pyc\n", encoding="utf-8")
    (fake_root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (fake_root / "SKILL.md").write_text("# skill\n", encoding="utf-8")
    monkeypatch.setattr(clean, "SKILL_DIR", fake_root)
    report = clean.source_upload_issues()
    bad_paths = {rel for rel, _reason in report["bad_types"]}
    assert {"dist/old.zip", ".gitignore", "LICENSE"} <= bad_paths


def test_binary_asset_scan_is_empty():
    assert clean._scan_binary() == []


def test_skill_package_excludes_assets_directory():
    assert "assets" in clean.SKILL_ONLY_EXCLUDE
    members = dict(clean._package_members(clean.SKILL_ONLY_EXCLUDE))
    assert not any(rel.startswith("assets/") for rel in members)


def test_readme_has_no_binary_image_references():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for token in ("cover.png", "overview-en.png", "overview-zh.png", "assets/"):
        assert token not in text


def test_root_precheck_flags_vcs_and_runtime_dirs(tmp_path, monkeypatch):
    """平台上传根目录时会连 .git/ 一起扫描，而 _root_upload_files() 刻意忽略它，
    于是预检曾只报 .gitignore/LICENSE，平台却按 .git/COMMIT_EDITMSG 直接拒收。
    """
    fake_root = tmp_path / "skill"
    (fake_root / ".git").mkdir(parents=True)
    (fake_root / ".git" / "COMMIT_EDITMSG").write_text("msg\n", encoding="utf-8")
    (fake_root / ".git" / "index").write_bytes(b"\x00\x01binary")
    (fake_root / "SKILL.md").write_text("# skill\n", encoding="utf-8")
    monkeypatch.setattr(clean, "SKILL_DIR", fake_root)

    report = clean.source_upload_issues()
    blocked = {name: (count, sample) for name, count, sample in report["blocked_dirs"]}
    assert ".git" in blocked
    count, sample = blocked[".git"]
    assert count == 2
    # 示例必须是平台真会拒收的那个；rglob 顺序不保证，所以只验性质不验具体是哪一个
    assert sample in {".git/COMMIT_EDITMSG", ".git/index"}
    assert not clean._is_text_file(fake_root.joinpath(*sample.split("/")))[0]
    assert any("VCS/运行时目录" in issue for issue in report["issues"])
    with pytest.raises(AssertionError, match="VCS/运行时目录"):
        clean.verify_source_upload()


def test_real_source_tree_reports_git_as_blocked():
    """本仓库带 .git，预检必须把它算作直传阻塞项。"""
    blocked = {name for name, _count, _sample in clean._platform_blocked_dirs()}
    if (ROOT / ".git").is_dir():
        assert ".git" in blocked


def test_upload_text_refuses_to_delete_source_tree(tmp_path, monkeypatch):
    """--out-dir 指到源码树父目录时，<out-dir>/<name> 就是源码树本身，
    prepare_text_upload 的 rmtree 必须拒绝，否则会连 .git 一起删掉整个项目。
    """
    fake_src = tmp_path / "stock-researcher"
    (fake_src / ".git").mkdir(parents=True)
    (fake_src / ".git" / "COMMIT_EDITMSG").write_text("msg\n", encoding="utf-8")
    (fake_src / "SKILL.md").write_text("# skill\n", encoding="utf-8")
    monkeypatch.setattr(clean, "SKILL_DIR", fake_src)

    with pytest.raises(AssertionError, match="源码树重合"):
        clean._reset_output_dir(fake_src)
    assert (fake_src / ".git" / "COMMIT_EDITMSG").exists()

    # 即便不与 SKILL_DIR 重合，含 .git 的目录也当作源码树拒删
    other = tmp_path / "elsewhere" / "stock-researcher"
    (other / ".git").mkdir(parents=True)
    with pytest.raises(AssertionError, match=r"\.git"):
        clean._reset_output_dir(other)
    assert other.exists()

    # 正常旧产物照删不误
    stale = tmp_path / "out" / "stock-researcher"
    stale.mkdir(parents=True)
    (stale / "SKILL.md").write_text("old\n", encoding="utf-8")
    clean._reset_output_dir(stale)
    assert not stale.exists()
