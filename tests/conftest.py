"""pytest conftest — 屏蔽重型三方库，确保零依赖测试可运行。

v7.1 强化：
  - 第一时间禁用 Python 字节码生成（设置 sys.dont_write_bytecode = True）
  - 通过 PYTHONDONTWRITEBYTECODE=1 让 pytest 内部 import 链也不写 .pyc
  - 防止 tests/__pycache__/conftest.cpython-311-pytest-*.pyc 反写到磁盘
"""
import sys
import types
import os
import socket
from pathlib import Path

import pytest

# 阻止字节码生成（conftest.py 被 import 时，Python 已先编译，但通过环境变量可抑制）
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


# === v9.6 交付守卫：启动时清理历史 __pycache__ 残留（交付包禁二进制）===
import shutil
for _pc in ROOT.rglob("__pycache__"):
    try:
        shutil.rmtree(_pc)
    except OSError:
        pass


# === 屏蔽重型三方库（确保零依赖测试不引入 pip 包）===
class HeavyLibBlocker:
    BLOCKED = (
        "numpy", "pandas", "sklearn", "scipy", "arch", "statsmodels",
        "lightgbm", "matplotlib", "empyrical", "openpyxl", "docx",
        "requests", "ollama", "mootdx", "mcp", "langchain", "langgraph",
        "akshare",  # v8.0: akshare 内部依赖 pandas，测试环境需离线确定性
    )

    def find_module(self, name, path=None):
        for b in self.BLOCKED:
            if name == b or name.startswith(b + ".") or name.startswith(b + "_"):
                return self
        return None

    def find_spec(self, fullname, path=None, target=None):
        # Python 3.12+ 已移除了 find_module 导入协议；只实现旧钩子会让屏蔽失效。
        for b in self.BLOCKED:
            if fullname == b or fullname.startswith(b + ".") or fullname.startswith(b + "_"):
                raise ImportError("blocked " + fullname)
        return None

    def load_module(self, name):
        raise ImportError("blocked " + name)


sys.meta_path.insert(0, HeavyLibBlocker())


# === stub crawl_utils 防止 fund_analyzer/market 因 requests 被屏蔽而导入失败 ===
_crawl_stub = types.ModuleType("crawl_utils")
_crawl_stub.safe_request = lambda *a, **k: None
_crawl_stub.fetch_json = lambda *a, **k: None
_crawl_stub.today_str = lambda fmt="%Y-%m-%d": "2026-07-26"
_crawl_stub.read_json = lambda p, d=None: d
_crawl_stub.write_json = lambda p, d, indent=2: True
_crawl_stub.detect_encoding = lambda r, d="utf-8": d
sys.modules["crawl_utils"] = _crawl_stub


# === 离线确定性：测试不依赖真实外网 ===
# 测试套件里大量用例走“联网失败即降级”的路径；若真实拨号，每次超时 + 重试 +
# 全局限流会让一个用例卡 20~30 秒，且结果随网络环境波动。这里在测试期把真实
# 连接快速失败，并让东方财富客户端单次失败即降级（只改测试期进程，不改交付代码）。


def _offline_create_connection(*args, **kwargs):
    raise OSError("tests run offline: live network disabled")




@pytest.fixture(autouse=True)
def _offline_network(monkeypatch):
    """阻断真实外网连接，让联网降级路径立即可达且结果确定。"""
    monkeypatch.setattr(socket, "create_connection", _offline_create_connection)
    # 部分测试会重载/弹出 stock_researcher.* 子模块（如 test_v80 的清理夹具），
    # 因此每个用例都重新收紧一次客户端重试与限流，而不是只在 conftest 导入时改一次。
    #
    # 已知失效（刻意保留）：test_v71_analysis 在「收集期」就把
    # stock_researcher.data_global_market 换成只含 analyze_gold_factors 的桩模块，
    # 所以下面两个分支都拿不到 EastMoneyClient，这段收紧实际是 no-op。
    # 曾试着在 conftest 里提前导入真实模块来修好它：收紧确实生效了，但套件反而
    # 从 31.9s 变成 36.2s（test_v90_suite::test_detect_cycle_stage +4.4s），
    # 因为提前导入改变了全套件的模块解析顺序。修它之前请先量一遍。
    mod = sys.modules.get("stock_researcher.data_global_market")
    if mod is not None and hasattr(mod, "EastMoneyClient"):
        monkeypatch.setattr(mod.EastMoneyClient, "RETRIES", 1)
        monkeypatch.setattr(mod.EastMoneyClient, "MIN_INTERVAL", 0.0)
    else:
        try:
            from stock_researcher.data_global_market import EastMoneyClient as _Client
        except Exception:
            _Client = None
        if _Client is not None:
            monkeypatch.setattr(_Client, "RETRIES", 1)
            monkeypatch.setattr(_Client, "MIN_INTERVAL", 0.0)
    yield


def pytest_configure(config):
    """pytest 启动时再次确认字节码关闭。"""
    sys.dont_write_bytecode = True
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"


def pytest_load_initial_conftests(early_config, parser, args):
    """在加载其他 conftest 之前强制设置。"""
    sys.dont_write_bytecode = True
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
