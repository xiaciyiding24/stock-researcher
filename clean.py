# -*- coding: utf-8 -*-
"""clean.py — 交付前清理 + 技能包出包脚本。

上传系统拒绝二进制文件（.pyc/.pdf/.png 等），Skill 包仅支持两级目录结构
（根目录/二级目录/文件，二级目录内不得再有子目录）、解压后总大小 ≤ 3MB。

用法：
  python clean.py --dry-run        # 只列出问题项（推荐先跑）
  python clean.py --verify-source  # 校验项目根目录是否可直接作为上传集
  python clean.py --zip            # 出技能包 zip（源码树只读，产物与暂存都在包外）
  python clean.py --upload-text    # 把技能包 zip 展开成纯文本上传目录（禁用 zip 时使用）
  python clean.py --bundle         # 把技能包 zip 转成单个纯文本 base64 清单文件
  python clean.py --verify-upload DIR  # 按平台规则校验待上传目录/单文件
  python clean.py --full           # 删二进制/__pycache__/.pytest_cache/运行时缓存目录
                                   # + 三级及以上嵌套目录兜底删除
  python clean.py --binary         # 只删已知二进制文件

注意：
  - 清理后不要再执行任何 import 项目代码的命令（会重新生成 .pyc）；
    必要验证请加 PYTHONDONTWRITEBYTECODE=1
  - 测试请走 runtests.py（自带 PYTHONDONTWRITEBYTECODE=1）
  - --zip/--upload-text/--bundle 绝不对源码树做任何删除
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict

SKILL_DIR = Path(__file__).resolve().parent

# 上传限制：解压后总大小 ≤ 3MB
SIZE_LIMIT = 3 * 1024 * 1024
# 上传限制：文件数必须「低于 200」个（即 ≤ 199），且禁止任何二进制文件（含 .zip 容器自身）；
# 平台按待上传目录/文件集计数，tests/ 与构建脚本若一并上传也算在内。
FILE_COUNT_LIMIT = 199

# 运行时缓存目录（整目录删除，运行时自动重建）
RUNTIME_DIRS = [
    ".cache",
    "data",
    # Agent 钩子的会话存档（baseline 快照/审计事件），不是技能内容；
    # 曾把源目录计数从 196 顶到 213 被平台拒收，出包与 --full 都该清掉。
    ".mimosa",
]

# 源码树里必须留着、只是不出包的目录：data/evolution/predictions.jsonl 是概率校准
# 的真实命中历史，清库等于把预测自评能力删掉，所以 --full 也不许动它。
KEEP_IN_SOURCE_TREE = ("data",)
# 仅 GitHub 仓库展示用的封面/预览图目录：不进技能包，也不属于上传候选。
REPO_ASSET_DIRS = ("assets",)

# 已知二进制扩展名
BINARY_EXTS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".zip", ".docx", ".xlsx",
    ".pptx", ".exe", ".bin", ".onnx", ".pyc", ".pyo", ".pyd", ".7z", ".rar",
}

# 允许上传的纯文本扩展名（无扩展名文件一律不放行，平台会按文件名拒收）
TEXT_EXTS = {".py", ".md", ".json", ".txt", ".yml", ".yaml",
             ".ini", ".cfg", ".csv", ".toml", ".sh"}
# 平台按文件名拒收：.gitignore 在 pathlib 里后缀为空，能绕过扩展名白名单；
# LICENSE 无扩展名，同样报「不允许的文件类型」。源码树保留，交付/上传集里剔除。
DISALLOWED_NAMES = {".gitignore", "license"}  # 与 name.lower() 比较，须全小写
# 二进制文件头特征：即使扩展名伪装成 .py/.txt 也拦下
BINARY_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"%PDF-",
                 b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a",
                 b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe")


def _is_text_file(path: Path) -> tuple:
    """判定是否为平台可接收的纯文本文件，返回 (是否通过, 原因)。"""
    if path.name.lower() in DISALLOWED_NAMES:
        return False, "不允许的文件类型"
    if path.suffix.lower() in BINARY_EXTS:
        return False, "二进制扩展名"
    if path.suffix.lower() not in TEXT_EXTS:
        return False, "非白名单文本扩展名"
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return False, f"读取失败: {exc}"
    return _is_text_bytes(raw)


def _is_text_bytes(raw: bytes) -> tuple:
    """按内容判定纯文本：合法 UTF-8 + 无 NUL + 无二进制魔数。"""
    if not raw:
        return True, "空文本"
    if raw.startswith(BINARY_MAGICS):
        return False, "二进制文件头"
    if b"\x00" in raw:
        return False, "含 NUL 字节"
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return False, "非 UTF-8 编码"
    return True, "UTF-8 文本"

# 出包产物落点（包外目录，避免和源码树混在一起）
ZIP_OUT_DIR = Path(r"D:\claude 开发\专家包")

# ── v13.0 上架剔除清单 ───────────────────────────────────────────────────────
# 评审点名的三类动作里，前两类靠"整个模块不进包"来根治：语音的 PowerShell 兜底、
# 外部 MCP 桥按环境变量 fork 任意命令。源码树保留（开发者显式开开关才生效），
# 交付包连代码都不带，扫包工具也就无从标红。
SECURITY_EXCLUDE = (
    "stock_researcher/voice_interface.py",      # SAPI TTS/STT 起 PowerShell
    "stock_researcher/mcp_external_bridge.py",  # 按环境变量启动任意命令
    "run_voice.py",                             # 语音交互入口
    # 只覆盖上述模块的测试文件：模块不在包里，用例必然失败
    "tests/test_v1100_external_mcp.py",
    "tests/test_v1300_security_switches.py",
)

# 技能包（SkillHub 上传路径）额外剔除：开发/构建脚本 + 专家包专属件
SKILL_ONLY_EXCLUDE = (
    "tests", "runtests.py", "clean.py", ".git", "dist",
    "build_expert_package.py", ".codebuddy-plugin", "agents", "assets",
)

# 交付包内不允许出现的进程/shell 动作（构建闸门按"去掉注释与字符串后的代码流"判定）
RISKY_PATTERNS = (
    (r"subprocess\.", "起子进程"),
    (r"Popen\(", "起子进程"),
    (r"os\.system\(", "调用系统 shell"),
    (r"os\.popen\(", "调用系统 shell"),
    (r"powershell", "调用系统 shell"),
)
# 全局 opener 改写只允许出现在显式开关函数所在的那个文件里
OPENER_ALLOWED_FILES = {"stock_researcher/data_proxy_guard.py"}


def _rel(p) -> str:
    return str(p).replace("\\", "/")


def _excluded(rel_path: str, extra_exclude=()) -> bool:
    """相对路径是否剔出交付包（运行时目录 + 安全清单 + 该包型专属清单）。"""
    rel = _rel(rel_path)
    head = rel.split("/")[0]
    if head in RUNTIME_DIRS or head == "EMPTY":
        return True
    for prefix in SECURITY_EXCLUDE + tuple(extra_exclude):
        pref = _rel(prefix)
        if rel == pref or rel.startswith(pref + "/"):
            return True
    return False


def _package_members(extra_exclude=()):
    """返回 [(rel_path, Path)]，即交付包的真实成员（不含任何二进制）。"""
    out = []
    for f in sorted(SKILL_DIR.rglob("*")):
        if not f.is_file():
            continue
        rel = _rel(f.relative_to(SKILL_DIR))
        if _excluded(rel, extra_exclude):
            continue
        if f.name.lower() in DISALLOWED_NAMES:
            continue
        if f.suffix.lower() in BINARY_EXTS or rel.endswith((".pyc", ".pyo")):
            continue
        out.append((rel, f))
    return out



def _scan_binary() -> list:
    # dist/ 也必须扫描：平台上传项目根目录时不会忽略旧 zip。
    ignored = {".git", ".cache", ".pytest_cache", "__pycache__", ".mimosa", "data", *REPO_ASSET_DIRS}
    return [f for f in SKILL_DIR.rglob("*")
            if f.is_file() and f.suffix.lower() in BINARY_EXTS
            and not any(part in ignored for part in f.relative_to(SKILL_DIR).parts)]


def _scan_pycache() -> list:
    return [d for d in SKILL_DIR.rglob("__pycache__") if d.is_dir()]


def _scan_pytest_cache() -> list:
    return [d for d in SKILL_DIR.rglob(".pytest_cache") if d.is_dir()]


def _scan_deep_dirs() -> list:
    """三级及以上嵌套目录（相对路径 parts >= 2），上传校验只允许两级结构。

    注意：二级目录（如 stock_researcher/、tests/）内的任何子目录都违规；
    白名单外的新增运行时目录也会被兜底抓到。
    """
    hits = []
    for d in SKILL_DIR.rglob("*"):
        if not d.is_dir():
            continue
        rel = d.relative_to(SKILL_DIR)
        if rel.parts and rel.parts[0] in {".git", ".cache", ".pytest_cache", "__pycache__", ".mimosa", "dist"}:
            continue  # VCS/缓存绝不参与兜底删除
        if rel.parts and rel.parts[0] in KEEP_IN_SOURCE_TREE:
            continue  # 保留目录（如 data/evolution 校准历史）不参与兜底删除
        if len(rel.parts) >= 2:
            hits.append(d)
    hits.sort(key=lambda p: len(p.relative_to(SKILL_DIR).parts), reverse=True)
    top, seen = [], []
    for d in hits:
        if not any(d.is_relative_to(s) for s in seen):
            top.append(d)
            seen.append(d)
    return top


def _source_files():
    """上传候选源文件：排除 VCS、字节码与运行时目录，保留 tests/ 和构建脚本。"""
    ignored = {".git", ".cache", ".pytest_cache", "__pycache__", ".mimosa", "data", "dist"}
    for f in SKILL_DIR.rglob("*"):
        if not f.is_file() or any(part in ignored for part in f.relative_to(SKILL_DIR).parts):
            continue
        if f.suffix in (".pyc", ".pyo") or f.name.lower() in DISALLOWED_NAMES:
            continue
        yield f


def _root_upload_files():
    """平台实际上传项目根目录时的候选：连 dist/、data/、无扩展名文件也计入。"""
    ignored = {".git", ".cache", ".pytest_cache", "__pycache__", ".mimosa", *REPO_ASSET_DIRS}
    for path in SKILL_DIR.rglob("*"):
        if not path.is_file():
            continue
        if any(part in ignored for part in path.relative_to(SKILL_DIR).parts):
            continue
        yield path


# 平台上传项目根目录时会把 VCS/运行时目录一并扫描，而 _root_upload_files() 刻意
# 忽略它们（否则 .git/index 这类二进制会让源码树永远过不了自检）。副作用是自检
# 只报得出 .gitignore/LICENSE 几个问题，平台却按 .git/COMMIT_EDITMSG 这种无扩展名
# 文件直接拒收。这里把它们单独点出来，别让同一处坑踩两次。
PLATFORM_SCANNED_IGNORED = (".git", ".cache", ".pytest_cache", "__pycache__", ".mimosa")


def _platform_blocked_dirs() -> list:
    """[(目录名, 文件数, 平台会拒收的示例相对路径)]。"""
    out = []
    for name in PLATFORM_SCANNED_IGNORED:
        total = 0
        first = ""
        bad = ""
        for d in SKILL_DIR.rglob(name):
            if not d.is_dir():
                continue
            for p in d.rglob("*"):
                if not p.is_file():
                    continue
                total += 1
                rel = _rel(p.relative_to(SKILL_DIR))
                if not first:
                    first = rel
                if not bad and not _is_text_file(p)[0]:
                    bad = rel
        if total:
            out.append((name, total, bad or first))
    return out


def _package_size() -> int:
    return sum(f.stat().st_size for f in _source_files())


def _skill_meta():
    """从 SKILL.md frontmatter 读 name/version（出包命名与顶层目录名）。"""
    src = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    fm = src.split("---", 2)[1] if src.startswith("---") else ""

    def pick(key, default=""):
        m = re.search(rf"^{key}:\s*[\"']?([^\"'\s]+)", fm, re.M)
        return m.group(1) if m else default

    return pick("name", SKILL_DIR.name), pick("version", "0.0.0")


def _skill_frontmatter_bytes() -> int:
    src = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    if not src.startswith("---"):
        return 0
    return len(src.split("---", 2)[1].encode("utf-8"))


def _source_file_count() -> int:
    """平台按上传候选计数：tests/、构建脚本算，VCS/运行时/字节码不算。"""
    return sum(1 for _ in _source_files())


def source_upload_issues() -> Dict[str, Any]:
    """收集项目根目录作为上传集时的问题，不修改任何文件。"""
    files = list(_root_upload_files())
    bad_types = []
    for path in files:
        ok, why = _is_text_file(path)
        if not ok:
            bad_types.append((_rel(path.relative_to(SKILL_DIR)), why))
    deep = [_rel(path.relative_to(SKILL_DIR)) for path in files
            if len(path.relative_to(SKILL_DIR).parts) > 2]
    total = sum(path.stat().st_size for path in files)
    blocked = _platform_blocked_dirs()
    issues = []
    if bad_types:
        issues.append(f"{len(bad_types)} 个非纯文本文件")
    if deep:
        issues.append(f"{len(deep)} 个文件超过两级目录")
    if blocked:
        issues.append(f"{sum(n for _, n, _ in blocked)} 个文件位于平台会扫描的 VCS/运行时目录")
    if len(files) > FILE_COUNT_LIMIT:
        issues.append(f"文件数 {len(files)} 超过 {FILE_COUNT_LIMIT}")
    if total > SIZE_LIMIT:
        issues.append(f"总大小 {total} B 超过 {SIZE_LIMIT} B")
    return {
        "files": files,
        "file_count": len(files),
        "total_bytes": total,
        "bad_types": bad_types,
        "deep": deep,
        "blocked_dirs": blocked,
        "issues": issues,
    }


def verify_source_upload() -> list:
    """按平台规则校验项目根目录；失败时明确提示改用 --upload-text。"""
    report = source_upload_issues()
    assert not report["bad_types"], (
        f"根目录含不受支持的文件类型：{report['bad_types'][:10]}；"
        "请删除二进制文件或运行 python clean.py --zip 后执行 --upload-text")
    assert not report["blocked_dirs"], (
        f"根目录含平台会一并扫描的 VCS/运行时目录：{report['blocked_dirs']}；"
        "直传必被拒（如 .git/COMMIT_EDITMSG 无扩展名），"
        "请运行 python clean.py --zip 后执行 --upload-text，上传纯文本产物目录")
    assert not report["deep"], f"根目录超过两级目录：{report['deep'][:10]}"
    assert report["file_count"] <= FILE_COUNT_LIMIT, (
        f"根目录 {report['file_count']} 个文件超过 {FILE_COUNT_LIMIT}；请使用 --upload-text")
    assert report["total_bytes"] <= SIZE_LIMIT, (
        f"根目录 {report['total_bytes']} B 超过 {SIZE_LIMIT} B；请使用 --upload-text")
    return [
        ("文件类型", f"{report['file_count']} 个全部 UTF-8 纯文本"),
        ("目录层级", "最深两级"),
        ("文件数", f"{report['file_count']} / {FILE_COUNT_LIMIT}"),
        ("体积", f"{report['total_bytes']} B / {SIZE_LIMIT} B"),
    ]


def dry_run():
    print("== 二进制文件 ==")
    for f in _scan_binary():
        print(f"  {f.relative_to(SKILL_DIR)} ({f.stat().st_size} B)")
    print("== __pycache__ 目录 ==")
    for d in _scan_pycache():
        print(f"  {d.relative_to(SKILL_DIR)}/")
    print("== .pytest_cache 目录 ==")
    for d in _scan_pytest_cache():
        print(f"  {d.relative_to(SKILL_DIR)}/")
    print("== 违规嵌套目录（三级及以上，上传会被拒）==")
    for d in _scan_deep_dirs():
        print(f"  {d.relative_to(SKILL_DIR)}/")
    size = _package_size()
    print(f"== 源码候选大小（含 tests/，不含 .git/运行时，仅参考） == {size} 字节")
    print("   若平台禁传二进制 zip，请运行 python clean.py --upload-text 展开为纯文本目录。")
    n_files = _source_file_count()
    print(f"== 上传候选源文件数（含 tests/，不含 .git/运行时) == {n_files} 个 / 须低于 {FILE_COUNT_LIMIT + 1} "
          f"{'✅' if n_files <= FILE_COUNT_LIMIT else '⚠️ 超限！直接上传源目录会被拒收'}")
    print("== v13 上架剔除清单（源码树保留，交付包不含）==")
    for rel in SECURITY_EXCLUDE:
        exists = (SKILL_DIR / rel).exists()
        print(f"  {'存在→已剔除' if exists else '不存在'}  {rel}")
    pkg_members = _package_members(SKILL_ONLY_EXCLUDE)
    pkg_size = sum(p.stat().st_size for _, p in pkg_members)
    print(f"== 技能包（剔除后）大小 == {pkg_size} 字节 / 限制 {SIZE_LIMIT} "
          f"{'✅' if pkg_size <= SIZE_LIMIT else '⚠️ 超限！'}")
    print(f"== 技能包（剔除后）文件数 == {len(pkg_members)} 个 / 须低于 {FILE_COUNT_LIMIT + 1} "
          f"{'✅' if len(pkg_members) <= FILE_COUNT_LIMIT else '⚠️ 超限！'}")
    fm_bytes = _skill_frontmatter_bytes()
    print(f"== SKILL.md frontmatter == {fm_bytes} B "
          f"{'✅' if fm_bytes <= 6144 else '⚠️ 超 6KB，市场解析正文会失败'}")
    source = source_upload_issues()
    print("== 项目根目录上传预检 ==")
    if source["bad_types"]:
        print(f"  不受支持文件：{source['bad_types'][:10]}")
    if source["deep"]:
        print(f"  超两级目录：{source['deep'][:10]}")
    if source["blocked_dirs"]:
        print("  平台会一并扫描（上面的计数刻意忽略了它们，直传必被拒）：")
        for name, count, sample in source["blocked_dirs"]:
            print(f"    {name}/ 含 {count} 个文件，例如 {sample}")
    print(f"  文件数：{source['file_count']} / {FILE_COUNT_LIMIT}")
    print(f"  总体积：{source['total_bytes']} / {SIZE_LIMIT} B")
    if source["issues"]:
        print("  ⚠️ 根目录不能直接上传：" + "；".join(source["issues"]))
        print("  请运行 python clean.py --zip 生成技能包，再运行 --upload-text 上传纯文本目录。")
        return 1
    print("  ✅ 根目录可作为纯文本上传集")
    return 0



def full():
    n = 0
    for f in _scan_binary():
        try:
            f.unlink()
            n += 1
        except OSError:
            pass
    for d in _scan_pycache() + _scan_pytest_cache():
        try:
            shutil.rmtree(d, ignore_errors=True)
            n += 1
        except OSError:
            pass
    for rel in RUNTIME_DIRS:
        if rel in KEEP_IN_SOURCE_TREE:
            continue  # 删了就等于把概率校准的真实历史清库，只从交付包剔除
        d = SKILL_DIR / rel
        if d.exists() and d.is_dir():
            try:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
            except OSError:
                pass
    for d in _scan_deep_dirs():
        shutil.rmtree(d, ignore_errors=True)
        n += 1
    print(f"清理完成：{n} 项")
    print(f"（{', '.join(KEEP_IN_SOURCE_TREE)} 保留在源码树，仅不出包）")
    dry_run()


def binary_only():
    n = 0
    for f in _scan_binary():
        try:
            f.unlink()
            n += 1
        except OSError:
            pass
    print(f"删除二进制文件 {n} 个")


# ── 出包闸门 ─────────────────────────────────────────────────────────────────
def _gate_no_binary(members):
    hits = [rel for rel, p in members if p.suffix.lower() in BINARY_EXTS]
    assert not hits, f"交付包含二进制文件：{hits[:5]}"
    return f"{len(members)} 个文件全部文本"


def _gate_depth(members):
    deep = [rel for rel, _ in members if len(rel.split("/")) > 2]
    assert not deep, f"超过两级目录（上传会被拒）：{deep[:5]}"
    return "最深两级目录"


def _gate_size(members):
    total = sum(p.stat().st_size for _, p in members)
    assert total <= SIZE_LIMIT, f"解压后 {total} B 超过 {SIZE_LIMIT} B"
    return f"{total} B / {SIZE_LIMIT} B"


def _gate_file_count(members):
    assert len(members) <= FILE_COUNT_LIMIT, (
        f"技能包 {len(members)} 个文件超过平台上限 {FILE_COUNT_LIMIT}")
    return f"{len(members)} / {FILE_COUNT_LIMIT}"


def _gate_security(members):
    rels = {rel for rel, _ in members}
    leaked = [rel for rel in SECURITY_EXCLUDE if rel in rels]
    assert not leaked, f"v13 剔除清单里的文件仍在包里：{leaked}"
    absent = [rel for rel in SECURITY_EXCLUDE if (SKILL_DIR / rel).exists()]
    return f"包内 0 个，源码树 {len(absent)} 个照常保留"


def _code_only(text: str) -> str:
    """只保留代码 token（丢掉注释与字符串），防止说明文字误报或掩盖真调用。"""
    import io
    import tokenize
    kept = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type in (tokenize.COMMENT, tokenize.STRING):
                continue
            kept.append(tok.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return text  # 解析不了的 python 文件一律按原文扫，宁可误报
    return "".join(kept)


def _gate_risky_code(members):
    offenders = []
    for rel, p in members:
        if not rel.endswith(".py"):
            continue
        if rel.split("/")[0] == "tests":
            continue  # tests/ 是开发件，里面的 mock 用来证明"没有 fork"
        code = _code_only(p.read_text(encoding="utf-8", errors="ignore"))
        for pattern, why in RISKY_PATTERNS:
            if re.search(pattern, code, re.I):
                offenders.append(f"{rel}: {why} ({pattern})")
        if re.search(r"install_opener", code) and rel not in OPENER_ALLOWED_FILES:
            offenders.append(f"{rel}: 改写全局 urllib opener")
    assert not offenders, "交付包内含进程/shell 级动作：" + "; ".join(offenders[:5])
    return "无 fork/shell/全局 opener 改写（按代码 token 判定）"


_SMOKE_SCRIPT = r'''
import sys, zipfile, json
sys.dont_write_bytecode = True
import stock_researcher as sr
assert sr.parse_voice_command("预测茅台")["code"] == "600519", "口语解析不可用"
from stock_researcher import export_docx, research_hub, data_multi_source, report_ir
from stock_researcher import research_batch
assert research_batch.parse_symbols("600519,AAPL,600519") == ["600519", "AAPL"]
assert research_batch.meets_quality("actual", "derived")
doc = report_ir.ReportDocument(title="出包自检", sections=[
    report_ir.Section(title="结论", blocks=[
        report_ir.Heading(text="要点", level=2),
        report_ir.Paragraph(text="交付副本可渲染 Word")])])
blob = export_docx.render(doc, engine="stdlib")
with open(sys.argv[1], "wb") as f:
    f.write(blob)
with zipfile.ZipFile(sys.argv[1]) as z:
    names = z.namelist()
    assert "word/document.xml" in names and "word/styles.xml" in names, names
    xml = z.read("word/document.xml").decode("utf-8")
    assert "交付副本可渲染 Word" in xml, "正文没进 document.xml"
print(json.dumps({"ok": True, "docx_parts": len(names),
                  "version": sr.__version__}, ensure_ascii=False))
'''


def _gate_smoke(staging_top: Path) -> str:
    """在包外的暂存副本里真跑一遍：导入无副作用 + 口语解析 + Word 渲染。"""
    if os.environ.get("STOCK_RESEARCHER_SKIP_SMOKE") == "1":
        return "已跳过（STOCK_RESEARCHER_SKIP_SMOKE=1）"
    out = staging_top / "_smoke.docx"
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONIOENCODING": "utf-8"}
    cli = subprocess.run([sys.executable, str(staging_top / "scripts" / "stock_predict.py"),
                          "--test"], cwd=str(staging_top), env=env,
                         capture_output=True, text=True, timeout=300, encoding="utf-8",
                         errors="replace")
    assert cli.returncode == 0, f"副本内 CLI 自检失败：{cli.stdout[-400:]}{cli.stderr[-400:]}"
    smoke = subprocess.run([sys.executable, "-c", _SMOKE_SCRIPT, str(out)],
                           cwd=str(staging_top), env=env,
                           capture_output=True, text=True, timeout=300, encoding="utf-8",
                           errors="replace")
    assert smoke.returncode == 0, f"副本内导入/渲染冒烟失败：{smoke.stderr[-600:]}"
    out.unlink(missing_ok=True)
    return smoke.stdout.strip().splitlines()[-1]


# ── 纯文本上传转换（平台禁止二进制 .zip，且文件数须 < 200）─────────────────
def _default_skill_zip() -> Path:
    name, version = _skill_meta()
    filename = f"{name}-skill-{version}.zip"
    external = ZIP_OUT_DIR / filename
    if external.is_file():
        return external
    return SKILL_DIR / "dist" / filename


def _read_skill_zip(zip_in: Path = None) -> tuple:
    """读取技能包 zip 内全部文本成员，返回 [(相对路径, UTF-8 文本)]。"""
    zip_path = Path(zip_in).expanduser() if zip_in else _default_skill_zip()
    if not zip_path.is_file():
        raise FileNotFoundError(f"找不到技能包 zip：{zip_path}；请先运行 python clean.py --zip")
    name, _ = _skill_meta()
    prefix = name + "/"
    members = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = _rel(info.filename)
            if rel.startswith(prefix):
                rel = rel[len(prefix):]
            parts = rel.split("/")
            if any(p in {"__pycache__", ".pytest_cache", "__MACOSX", ".git"}
                   or p.endswith(".pyc") for p in parts):
                continue
            if parts[-1].lower() in DISALLOWED_NAMES:
                continue
            if len(parts) > 2:
                raise AssertionError(f"zip 内目录超过两级：{rel}")
            raw = zf.read(info)
            ok, why = _is_text_bytes(raw)
            assert ok, f"zip 内存在二进制成员 {rel}：{why}"
            members.append((rel, raw.decode("utf-8")))
    return zip_path, members


def verify_upload_dir(target: Path, name: str = None) -> list:
    """按上传平台公开规则校验待上传目录（或单个文本文件）。失败抛 AssertionError。"""
    target = Path(target).expanduser()
    assert target.exists(), f"待上传目标不存在：{target}"
    checks = []
    if target.is_file():
        ok, why = _is_text_file(target)
        assert ok, f"单文件 {target.name} 不是允许的纯文本：{why}"
        size = target.stat().st_size
        assert size <= SIZE_LIMIT, f"单文件 {size} B 超过 {SIZE_LIMIT} B"
        checks.append(("类型", f"纯文本（{why}）"))
        checks.append(("文件数", f"1 / < {FILE_COUNT_LIMIT + 1}"))
        checks.append(("体积", f"{size} B / {SIZE_LIMIT} B"))
        return checks

    files = sorted(p for p in target.rglob("*") if p.is_file())
    assert files, f"目录为空：{target}"
    assert len(files) <= FILE_COUNT_LIMIT, (
        f"文件数 {len(files)} 未低于 {FILE_COUNT_LIMIT + 1}（须 ≤ {FILE_COUNT_LIMIT}）")
    checks.append(("文件数", f"{len(files)} / < {FILE_COUNT_LIMIT + 1}"))

    total = sum(p.stat().st_size for p in files)
    assert total <= SIZE_LIMIT, f"总大小 {total} B 超过 {SIZE_LIMIT} B"
    checks.append(("解压/展开后体积", f"{total} B / {SIZE_LIMIT} B"))

    bad = [(str(p.relative_to(target)), _is_text_file(p)[1])
           for p in files if not _is_text_file(p)[0]]
    assert not bad, f"含非纯文本文件：{bad[:5]}"
    checks.append(("无二进制文件", f"{len(files)} 个全部 UTF-8 纯文本"))

    rels = {_rel(p.relative_to(target)) for p in files}
    if name is None:
        roots = {p.relative_to(target).parts[0] for p in files}
        if len(roots) == 1 and not any(len(p.relative_to(target).parts) == 1 for p in files):
            name = next(iter(roots))  # 单一顶层技能目录：按包内相对根计算层级
    base = target / name if name and (target / name).is_dir() else target
    deep = [str(p.relative_to(base)) for p in files
            if len(p.relative_to(base).parts) > 2]
    assert not deep, f"超过两级目录：{deep[:5]}"
    checks.append(("目录层级", "最深两级"))

    if name:
        roots = {rel.split("/")[0] for rel in rels}
        assert roots == {name}, f"顶层应仅含 {name}/，实际：{roots}"
        assert f"{name}/SKILL.md" in rels, "缺少 SKILL.md 入口"
        checks.append(("入口结构", f"{name}/SKILL.md"))
        leaked = [rel for rel in SECURITY_EXCLUDE if f"{name}/{rel}" in rels]
        assert not leaked, f"混入安全剔除清单：{leaked}"
        checks.append(("安全剔除", f"{len(SECURITY_EXCLUDE)} 项均不在上传集内"))
    elif name is None and (target / "SKILL.md").is_file():
        checks.append(("入口结构", "SKILL.md 位于所选目录根"))
    return checks


def _reset_output_dir(top: Path) -> None:
    """清空产物目录；绝不允许它与源码树重合。

    --out-dir 指到源码树的父目录时，<out-dir>/<name> 正好就是源码树本身，
    此时 rmtree 会连 .git 一起删掉整个项目。
    """
    if not top.exists():
        return
    assert top.resolve() != SKILL_DIR.resolve(), (
        f"产物目录 {top} 与源码树重合，拒绝执行；请换一个 --out-dir")
    assert not (top / ".git").is_dir(), (
        f"产物目录 {top} 内含 .git/，看起来是源码树而非旧产物，拒绝删除")
    shutil.rmtree(top)


def prepare_text_upload(out_dir: Path = None, zip_in: Path = None) -> Path:
    """把技能包 zip 展开为纯文本文件目录（不含 zip 容器），供禁用二进制时上传。"""
    name, version = _skill_meta()
    zip_path, members = _read_skill_zip(zip_in)
    dest_root = Path(out_dir).expanduser() if out_dir else ZIP_OUT_DIR / "upload-text"
    top = dest_root / name
    _reset_output_dir(top)
    top.mkdir(parents=True)
    for rel, text in members:
        dst = top / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8", newline="")
    checks = verify_upload_dir(dest_root, name=name)
    print(f"✅ 纯文本上传目录已产出：{dest_root}（来源 {zip_path.name}，{len(members)} 个文件）")
    for k, v in checks:
        print(f"   - {k}：{v}")
    return top


def make_text_bundle(out_file: Path = None, zip_in: Path = None) -> Path:
    """把技能包 zip 转成单个纯文本 JSON 清单（内联全部 UTF-8 源码，无二进制）。"""
    name, version = _skill_meta()
    _, members = _read_skill_zip(zip_in)
    bundle = {
        "format": "stock-researcher-text-bundle-v1",
        "name": name,
        "version": version,
        "encoding": "utf-8",
        "files": [{"path": rel, "content": text} for rel, text in members],
    }
    dest = Path(out_file).expanduser() if out_file else (
        ZIP_OUT_DIR / f"{name}-text-bundle-{version}.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8")
    checks = verify_upload_dir(dest)
    print(f"✅ 单文件纯文本清单已产出：{dest}（内含 {len(members)} 个文件，"
          f"{dest.stat().st_size // 1024}KB）")
    for k, v in checks:
        print(f"   - {k}：{v}")
    return dest


def restore_text_bundle(bundle_file: Path, out_dir: Path) -> Path:
    """把单文件纯文本 JSON 清单还原为可直接运行的技能目录。"""
    data = json.loads(Path(bundle_file).read_text(encoding="utf-8"))
    assert data.get("format") == "stock-researcher-text-bundle-v1", "清单格式不匹配"
    name = data.get("name") or _skill_meta()[0]
    top = Path(out_dir).expanduser() / name
    _reset_output_dir(top)
    for item in data["files"]:
        rel = _rel(item["path"])
        ok, why = _is_text_bytes(item["content"].encode("utf-8"))
        assert ok, f"清单内 {rel} 非纯文本：{why}"
        dst = top / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(item["content"], encoding="utf-8", newline="")
    checks = verify_upload_dir(Path(out_dir).expanduser(), name=name)
    print(f"✅ 已从纯文本清单还原：{top}（{len(data['files'])} 个文件）")
    for k, v in checks:
        print(f"   - {k}：{v}")
    return top


def build_skill_zip(out_dir: Path = ZIP_OUT_DIR) -> Path:
    """组装技能包 zip：源码树只读，暂存与产物都落在包外。"""
    members = _package_members(SKILL_ONLY_EXCLUDE)
    n_source = _source_file_count()
    if n_source > FILE_COUNT_LIMIT:
        print(f"⚠️ 源目录 {n_source} 个文件未低于 {FILE_COUNT_LIMIT + 1}："
              "若直接上传整目录会被拒，请改用 --upload-text 产物或先精简开发件")
    assert len(members) <= FILE_COUNT_LIMIT, (
        f"技能包 {len(members)} 个文件未低于 {FILE_COUNT_LIMIT + 1}")
    name, version = _skill_meta()
    checks = [
        ("包内文件全为文本", _gate_no_binary(members)),
        ("目录层级", _gate_depth(members)),
        ("解压后体积", _gate_size(members)),
        ("文件数", _gate_file_count(members)),
        ("v13 安全剔除", _gate_security(members)),
        ("包内无进程/shell 动作", _gate_risky_code(members)),
    ]
    staging = Path(tempfile.mkdtemp(prefix=f"{name}-skill-"))
    top = staging / name
    top.mkdir()
    for rel, src in members:
        dst = top / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    checks.append(("交付副本自跑（CLI 自检 + Word 渲染）", _gate_smoke(top)))

    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{name}-skill-{version}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, _ in members:
            zf.write(top / rel, f"{name}/{rel}")

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        assert len(names) <= FILE_COUNT_LIMIT, f"zip 内 {len(names)} 个文件超过 {FILE_COUNT_LIMIT}"
        assert not any(n.startswith(f"{name}/.git/") for n in names), "zip 不应包含 .git"
        assert f"{name}/SKILL.md" in names, "技能包必须以 <name>/SKILL.md 为入口"
        roots = {n.split("/")[0] for n in names}
        assert roots == {name}, f"顶层应只有一个目录，实际：{roots}"
        bad = [n for n in names
               if n.count("/") > 2 or n.endswith(".pyc") or "__pycache__" in n
               or Path(n).name.lower() in DISALLOWED_NAMES
               or Path(n).suffix.lower() in BINARY_EXTS]
        assert not bad, f"zip 内有越界条目：{bad[:5]}"
        for rel in SECURITY_EXCLUDE:
            assert f"{name}/{rel}" not in names, f"zip 里混进了 {rel}"
    shutil.rmtree(staging, ignore_errors=True)

    print(f"✅ 技能包已产出：{zip_path}（{zip_path.stat().st_size // 1024}KB，"
          f"{len(members)} 个文件）")
    for k, v in checks:
        print(f"   - {k}：{v}")
    return zip_path


def main() -> int:
    ap = argparse.ArgumentParser(description="交付前清理 + 技能包出包 + 纯文本上传转换与校验")
    ap.add_argument("--dry-run", action="store_true", help="只列出问题项")
    ap.add_argument("--verify-source", action="store_true", help="校验项目根目录是否可直接上传")
    ap.add_argument("--zip", action="store_true", help="出技能包 zip（不删源码树任何文件）")
    ap.add_argument("--upload-text", action="store_true", help="把 zip 展开为纯文本上传目录")
    ap.add_argument("--bundle", action="store_true", help="把 zip 转成单个纯文本 JSON 清单")
    ap.add_argument("--restore-bundle", metavar="FILE", help="把纯文本 JSON 清单还原为技能目录")
    ap.add_argument("--verify-upload", metavar="PATH", help="按平台规则校验待上传目录/单文件")
    ap.add_argument("--zip-in", metavar="ZIP", help="指定源 zip（默认 dist/<name>-skill-<version>.zip）")
    ap.add_argument("--out-dir", help=f"产物目录（默认包外：{ZIP_OUT_DIR}）")
    ap.add_argument("--full", action="store_true", help="全量清理（推荐）")
    ap.add_argument("--binary", action="store_true", help="只删二进制文件")
    args = ap.parse_args()
    if args.dry_run:
        return dry_run()
    if args.verify_source:
        try:
            checks = verify_source_upload()
        except AssertionError as exc:
            print(f"❌ 项目根目录不能直接上传：{exc}")
            return 1
        print("✅ 项目根目录上传校验通过")
        for k, v in checks:
            print(f"   - {k}：{v}")
        return 0
    if args.zip:
        build_skill_zip(Path(args.out_dir).expanduser() if args.out_dir else ZIP_OUT_DIR)
    elif args.upload_text:
        prepare_text_upload(Path(args.out_dir) if args.out_dir else None,
                            Path(args.zip_in) if args.zip_in else None)
    elif args.bundle:
        out_file = (Path(args.out_dir) if args.out_dir else None)
        make_text_bundle(out_file if out_file and out_file.suffix == ".json" else None,
                         Path(args.zip_in) if args.zip_in else None)
    elif args.restore_bundle:
        restore_text_bundle(Path(args.restore_bundle),
                            Path(args.out_dir) if args.out_dir else ZIP_OUT_DIR / "restored")
    elif args.verify_upload:
        checks = verify_upload_dir(Path(args.verify_upload))
        print(f"✅ 校验通过：{args.verify_upload}")
        for k, v in checks:
            print(f"   - {k}：{v}")
    elif args.binary:
        binary_only()
    else:
        full()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
