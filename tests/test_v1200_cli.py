# -*- coding: utf-8 -*-
"""v12.0 CLI 闸门测试（v15.0 重建版）。

说明：原文件在 v15 版本链升级过程中被误截断为 0 字节，未能恢复；本文件按
同一职责范围离线重建 —— 只测 CLI/MCP 的离线行为（doctor/版本链/子命令接线），
不触网、不起进程。诚实标注：这是重建版，不是原文件。
"""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from research_hub_cli import main  # noqa: E402

EXPECTED_VERSION = "17.0.0"


class TestDoctorOffline(unittest.TestCase):
    def test_doctor_offline_reports_ok_and_version(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["doctor", "--offline"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["version"], EXPECTED_VERSION)
        self.assertIn("schema_version", payload)


class TestCliWiring(unittest.TestCase):
    def test_portfolio_empty_symbols_returns_2(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["portfolio", "--symbols", ""])
        self.assertEqual(code, 2)

    def test_batch_empty_symbols_returns_2(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["batch", "--symbols", ""])
        self.assertEqual(code, 2)

    def test_diff_missing_files_returns_2(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["diff", "--old", "nope1.json", "--new", "nope2.json"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
