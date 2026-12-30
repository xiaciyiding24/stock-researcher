# -*- coding: utf-8 -*-
"""v17.1 组合风险深化 + AI 降级质量 集成测试 (test_v1710_portfolio_ai.py)。

覆盖两条修复的对外契约：
- B9 组合风险深化：summary 加性四键 + markdown/IR 深化段 + 缺失诚实 unavailable。
- B10 AI 降级质量：规则降级产「方向判断/关键矛盾/数据缺口」三段结构化文本；
  格式失败→降级；无硬编码绝对路径依赖（env/相对配置）。

离线：桩 Hub + 无 Key / mock LLM，不触网。数学细节见 test_v1500_research_portfolio.py。
"""
import inspect
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stock_researcher.ai_analysis_engine import (
    AIAnalysisEngine, LLMConfig, load_llm_config,
)
from stock_researcher.research_portfolio import PortfolioResearcher


# ---------------------------------------------------------------------------
# 合成数据与桩
# ---------------------------------------------------------------------------
_A = [0.01, 0.02, 0.015, 0.03, 0.005, 0.02, 0.01, 0.025, 0.015, 0.02, 0.01, 0.03]
_B = [2 * x for x in _A]
_C = [-x for x in _A]


def _brief(code, returns=None, industry="", vol=None, volume_ratio=None,
           direction="bullish", score=50.0, quality="ok"):
    metrics = {}
    if returns is not None:
        metrics["returns"] = list(returns)
    if vol is not None:
        metrics["annual_vol20_pct"] = vol
    if volume_ratio is not None:
        metrics["volume_ratio_5_20"] = volume_ratio
    return {
        "name": code, "asset_type": "stock",
        "score": score, "direction": direction, "confidence": 0.8,
        "data_quality": {"status": quality, "score": 0.9},
        "asset_analysis": {"price": 100.0, "metrics": metrics,
                           "industry": industry, "specialized": {}},
        "evidence": [], "run_id": "stub",
    }


class _StubHub:
    def __init__(self, reports):
        self.reports = reports

    def analyze(self, code, **kwargs):
        return self.reports[code]


def _run(reports, holdings):
    return PortfolioResearcher(hub=_StubHub(reports), max_workers=1).run(holdings)


def _rich_ctx():
    return {
        "direction": "偏多",
        "score": 62,
        "factors": [
            {"name": "趋势", "score": 70, "rationale": "均线多头排列"},
            {"name": "估值", "score": 45, "rationale": "PE 高于行业中位"},
        ],
        "counterpoints": ["量能未有效放大", "板块轮动快，持续性存疑"],
        "data_quality": {"status": "partial", "score": 0.7,
                          "missing": ["北向资金", "龙虎榜"],
                          "warnings": ["财报滞后一期"]},
    }


_SEC1 = "【一、方向判断】"
_SEC2 = "【二、关键矛盾】"
_SEC3 = "【三、数据缺口】"


# ---------------------------------------------------------------------------
# B10：AI 规则降级的三段结构化内容
# ---------------------------------------------------------------------------
class TestAIFallbackStructure(unittest.TestCase):
    def setUp(self):
        self.engine = AIAnalysisEngine(LLMConfig(api_key=""))

    def _content(self, ctx):
        return self.engine.analyze("stock_analysis", ctx, use_cache=False).content

    def test_three_sections_present(self):
        content = self._content(_rich_ctx())
        for marker in (_SEC1, _SEC2, _SEC3):
            self.assertIn(marker, content)
        self.assertIn("规则引擎版", content)

    def test_direction_from_factors(self):
        content = self._content(_rich_ctx())
        self.assertIn("偏多", content)
        self.assertIn("因子拆解", content)
        self.assertIn("趋势", content)
        self.assertIn("估值", content)

    def test_counterpoints_rendered(self):
        content = self._content(_rich_ctx())
        self.assertIn("量能未有效放大", content)
        self.assertIn("板块轮动快", content)

    def test_quality_gaps_rendered(self):
        content = self._content(_rich_ctx())
        self.assertIn("北向资金", content)
        self.assertIn("财报滞后一期", content)

    def test_bare_context_all_unavailable(self):
        content = self._content({})
        for marker in (_SEC1, _SEC2, _SEC3):
            self.assertIn(marker, content)
        # 三段都诚实 unavailable，绝不填造占位概率。
        self.assertGreaterEqual(content.count("unavailable"), 3)
        self.assertNotIn("50%", content)
        self.assertNotIn("45%", content)

    def test_not_kv_dump(self):
        content = self._content(_rich_ctx())
        # 旧版「键值堆砌」段落已被结构化三段取代。
        self.assertNotIn("【关键数据汇总】", content)

    def test_disclaimer_present(self):
        content = self._content(_rich_ctx())
        self.assertIn("免责声明", content)
        self.assertIn("不构成投资建议", content)


class TestAIFallbackTriggers(unittest.TestCase):
    def test_no_key_is_fallback(self):
        engine = AIAnalysisEngine(LLMConfig(api_key=""))
        res = engine.analyze("stock_analysis", _rich_ctx(), use_cache=False)
        self.assertTrue(res.success)
        self.assertTrue(res.is_fallback)

    def test_format_failure_falls_back(self):
        # 有 Key 但任务类型未知 → 格式化失败 → 仍走规则降级（不再返回空失败）。
        engine = AIAnalysisEngine(LLMConfig(api_key="sk-test"))
        res = engine.analyze("no_such_task_type", _rich_ctx(), use_cache=False)
        self.assertTrue(res.success)
        self.assertTrue(res.is_fallback)
        self.assertIn("提示词", res.error)
        for marker in (_SEC1, _SEC2, _SEC3):
            self.assertIn(marker, res.content)

    def test_llm_failure_falls_back_structured(self):
        # LLM 调用失败 → 降级，且降级内容是三段结构化文本。
        engine = AIAnalysisEngine(LLMConfig(api_key="sk-test"))
        with patch.object(engine, "_format_prompt", return_value="prompt"), \
             patch.object(engine.client, "chat",
                          return_value={"success": False, "content": "", "error": "timeout"}):
            res = engine.analyze("stock_analysis", _rich_ctx(), use_cache=False)
        self.assertTrue(res.success)
        self.assertTrue(res.is_fallback)
        for marker in (_SEC1, _SEC2, _SEC3):
            self.assertIn(marker, res.content)


class TestNoHardcodedPath(unittest.TestCase):
    def test_source_no_hardcoded_abs_path(self):
        src = inspect.getsource(load_llm_config)
        self.assertNotIn("claude 开发", src)
        self.assertNotIn("D:/", src)
        self.assertIn("STOCK_RESEARCHER_SETTINGS", src)
        self.assertIn("config/settings.json", src)

    def test_env_settings_path_honored(self):
        # env 指向的配置文件被读取（证明不依赖硬编码绝对路径）。
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "settings.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"llm": {"model": "v1710-probe-model", "provider": "deepseek"}}, f)
            env = {k: v for k, v in os.environ.items()
                   if k not in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "LLM_API_KEY",
                                "LLM_PROVIDER", "LLM_SETTINGS_PATH", "STOCK_RESEARCHER_SETTINGS")}
            env["STOCK_RESEARCHER_SETTINGS"] = path
            with patch.dict(os.environ, env, clear=True):
                config = load_llm_config()
        self.assertEqual(config.model, "v1710-probe-model")
        self.assertEqual(config.api_key, "")  # 文件不提供 Key → 诚实走规则


# ---------------------------------------------------------------------------
# B9：组合风险深化的对外契约（加性、诚实、可导出）
# ---------------------------------------------------------------------------
class TestPortfolioDeepRiskContract(unittest.TestCase):
    def _rich_result(self):
        reports = {
            "AAA": _brief("AAA", returns=_A, industry="白酒", vol=20.0, volume_ratio=0.3),
            "BBB": _brief("BBB", returns=_B, industry="白酒", vol=30.0),
            "CCC": _brief("CCC", returns=_C, industry="银行", vol=10.0),
        }
        return _run(reports, "AAA,BBB,CCC")

    def test_additive_summary_keys(self):
        s = self._rich_result().summary
        for key in ("return_correlation", "industry_concentration",
                    "risk_contribution", "liquidity"):
            self.assertIn(key, s)
        # 旧键保留（加性，不破坏既有契约）。
        for key in ("hhi", "top1_weight", "direction_mix", "risks", "gate_passed"):
            self.assertIn(key, s)

    def test_correlation_math_sanity(self):
        s = self._rich_result().summary
        rc = s["return_correlation"]
        self.assertTrue(rc["available"])
        self.assertAlmostEqual(rc["avg_offdiag"], -1.0 / 3.0, places=3)

    def test_markdown_deep_section(self):
        md = self._rich_result().to_markdown()
        self.assertIn("## 组合风险深化", md)

    def test_ir_deep_section(self):
        doc = self._rich_result().build_document()
        self.assertTrue(any(sec.title == "组合风险深化" for sec in doc.sections))

    def test_missing_honest_unavailable(self):
        res = _run({"AAA": _brief("AAA"), "BBB": _brief("BBB")}, "AAA,BBB")
        s = res.summary
        for key in ("return_correlation", "industry_concentration",
                    "risk_contribution", "liquidity"):
            self.assertFalse(s[key]["available"], key)
            self.assertTrue(s[key]["note"], key)

    def test_disclaimer_and_watermark(self):
        res = self._rich_result()
        self.assertTrue(res.disclaimer)
        self.assertIn("免责声明", res.to_markdown())


if __name__ == "__main__":
    unittest.main()