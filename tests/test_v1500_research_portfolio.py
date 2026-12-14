# -*- coding: utf-8 -*-
"""v15.0 闸门测试：组合级研究 + 数据诚实性修复。

离线：桩 Hub 注入，不触网。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stock_researcher.research_portfolio import (
    PortfolioResearcher, PortfolioResult, parse_holdings, holdings_from_file,
)
# MARKER_TESTS

class _StubHub:
    """Deterministic stub hub; failing codes raise to exercise error rows."""

    def analyze(self, code, **kwargs):
        if code == "BAD1":
            raise RuntimeError("network down")
        if code == "BAD2":
            raise ValueError("bad symbol")
