# -*- coding: utf-8 -*-
"""v15.0 闸门测试：组合级研究 + 数据诚实性修复。

v17.1 重建：组合风险深化（B9）——收益相关矩阵 / 行业集中度 HHI / 波动率加权
风险贡献 / 流动性标记，全部对手算合成值验证；缺失数据诚实 unavailable，绝不填造。

离线：桩 Hub 注入，不触网。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stock_researcher.research_portfolio import (
    PortfolioResearcher, PortfolioResult, parse_holdings, holdings_from_file,
    _pct_returns, _pearson, _risk_inputs_from_report, _deep_risk,
    PortfolioRow, _MIN_CORR_SAMPLES,
)


def _brief(code, returns=None, industry="", vol=None, volume_ratio=None,
           turnover=None, avg_volume=None, direction="bullish", score=50.0,
           quality="ok", closes=None):
    """Deterministic single-symbol brief dict in the shape _one consumes."""
    metrics = {}
    if returns is not None:
        metrics["returns"] = list(returns)
    if closes is not None:
        metrics["closes"] = list(closes)
    if vol is not None:
        metrics["annual_vol20_pct"] = vol
    if volume_ratio is not None:
        metrics["volume_ratio_5_20"] = volume_ratio
    if turnover is not None:
        metrics["turnover_pct"] = turnover
    if avg_volume is not None:
        metrics["avg_volume"] = avg_volume
    return {
        "name": code, "asset_type": "stock",
        "score": score, "direction": direction, "confidence": 0.8,
        "data_quality": {"status": quality, "score": 0.9},
        "asset_analysis": {"price": 100.0, "metrics": metrics,
                           "industry": industry, "specialized": {}},
        "evidence": [], "run_id": "stub",
    }


class _StubHub:
    """Deterministic stub hub; failing codes raise to exercise error rows."""

    def __init__(self, reports):
        self.reports = reports

    def analyze(self, code, **kwargs):
        if code == "BAD1":
            raise RuntimeError("network down")
        if code == "BAD2":
            raise ValueError("bad symbol")
        return self.reports[code]


def _run(reports, holdings, **kw):
    return PortfolioResearcher(hub=_StubHub(reports), max_workers=1).run(holdings, **kw)


# 合成序列：B = 2A（相关 +1），C = -A（相关 -1）。长度 12 ≥ _MIN_CORR_SAMPLES。
_A = [0.01, 0.02, 0.015, 0.03, 0.005, 0.02, 0.01, 0.025, 0.015, 0.02, 0.01, 0.03]
_B = [2 * x for x in _A]
_C = [-x for x in _A]


class TestCorrelationMath(unittest.TestCase):
    """纯 stdlib 相关/收益数学，对手算值验证。"""

    def test_pct_returns_basic(self):
        rets = _pct_returns([100, 110, 121])
        self.assertEqual(len(rets), 2)
        self.assertAlmostEqual(rets[0], 0.1, places=9)
        self.assertAlmostEqual(rets[1], 0.1, places=9)

    def test_pct_returns_insufficient(self):
        self.assertEqual(_pct_returns([100]), [])
        self.assertEqual(_pct_returns([]), [])
        # 非正价格被过滤，剩余不足 2 个→[]
        self.assertEqual(_pct_returns([0, -5, 100]), [])

    def test_pearson_perfect_positive(self):
        self.assertAlmostEqual(_pearson(_A, _B), 1.0, places=9)

    def test_pearson_perfect_negative(self):
        self.assertAlmostEqual(_pearson(_A, _C), -1.0, places=9)

    def test_pearson_hand_computed(self):
        # 手算：xs=1..10, ys 相邻交换。均值均 5.5；cov=77.5, vx=vy=82.5。
        xs = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        ys = [2, 1, 4, 3, 6, 5, 8, 7, 10, 9]
        self.assertAlmostEqual(_pearson(xs, ys), 77.5 / 82.5, places=9)

    def test_pearson_zero_variance_abstain(self):
        self.assertIsNone(_pearson([1.0] * 12, _A))

    def test_pearson_too_short_abstain(self):
        self.assertIsNone(_pearson([1.0], [2.0]))


class TestPortfolioCorrelation(unittest.TestCase):
    """经桩 Hub 全链路的相关矩阵。"""

    def test_matrix_avg_and_max_pair(self):
        reports = {"AAA": _brief("AAA", returns=_A),
                   "BBB": _brief("BBB", returns=_B),
                   "CCC": _brief("CCC", returns=_C)}
        res = _run(reports, "AAA,BBB,CCC")
        rc = res.summary["return_correlation"]
        self.assertTrue(rc["available"])
        self.assertEqual(rc["participants"], ["AAA", "BBB", "CCC"])
        # 非对角对 (AAA,BBB)=+1,(AAA,CCC)=-1,(BBB,CCC)=-1 → 均值 -1/3
        self.assertAlmostEqual(rc["avg_offdiag"], -1.0 / 3.0, places=4)
        self.assertAlmostEqual(rc["matrix"]["AAA"]["BBB"], 1.0, places=4)
        self.assertAlmostEqual(rc["matrix"]["AAA"]["CCC"], -1.0, places=4)
        self.assertAlmostEqual(rc["matrix"]["AAA"]["AAA"], 1.0, places=4)
        self.assertEqual(rc["max_pair"]["a"], "AAA")
        self.assertEqual(rc["max_pair"]["b"], "BBB")
        self.assertAlmostEqual(rc["max_pair"]["corr"], 1.0, places=4)

    def test_short_series_abstain(self):
        reports = {"AAA": _brief("AAA", returns=_A[:5]),
                   "BBB": _brief("BBB", returns=_B[:5])}
        res = _run(reports, "AAA,BBB")
        rc = res.summary["return_correlation"]
        self.assertFalse(rc["available"])
        self.assertIn("重叠样本不足", rc["note"])

    def test_missing_series_unavailable(self):
        reports = {"AAA": _brief("AAA"), "BBB": _brief("BBB")}
        res = _run(reports, "AAA,BBB")
        rc = res.summary["return_correlation"]
        self.assertFalse(rc["available"])
        self.assertIn("收益序列不足", rc["note"])

    def test_closes_derived_returns_correlation(self):
        # 由 closes 推导收益（按 _A 复利累乘）→ 与 B=2A 相关≈+1，验证 closes→returns 链路。
        closes = [100.0]
        for r in _A:
            closes.append(closes[-1] * (1 + r))
        reports = {"AAA": _brief("AAA", closes=closes),
                   "BBB": _brief("BBB", returns=_B)}
        res = _run(reports, "AAA,BBB")
        rc = res.summary["return_correlation"]
        self.assertTrue(rc["available"])
        self.assertAlmostEqual(rc["matrix"]["AAA"]["BBB"], 1.0, places=4)

    def test_closes_constant_return_abstain(self):
        # 翻倍 closes → 收益恒为 1.0 → 零方差 → 相关弃权（不填造占位相关系数）。
        closes = [100.0 * (2 ** i) for i in range(12)]
        reports = {"AAA": _brief("AAA", closes=closes),
                   "BBB": _brief("BBB", returns=_B)}
        res = _run(reports, "AAA,BBB")
        rc = res.summary["return_correlation"]
        self.assertFalse(rc["available"])


class TestIndustryHHI(unittest.TestCase):
    def test_industry_hhi_hand_computed(self):
        reports = {"AAA": _brief("AAA", industry="白酒"),
                   "BBB": _brief("BBB", industry="白酒"),
                   "CCC": _brief("CCC", industry="银行")}
        res = _run(reports, "AAA,BBB,CCC")
        ic = res.summary["industry_concentration"]
        self.assertTrue(ic["available"])
        # 等权：白酒 2/3、银行 1/3 → HHI=(2/3)^2+(1/3)^2=5/9
        self.assertAlmostEqual(ic["hhi"], 5.0 / 9.0, places=4)
        self.assertAlmostEqual(ic["industries"]["白酒"], 2.0 / 3.0, places=4)
        self.assertAlmostEqual(ic["industries"]["银行"], 1.0 / 3.0, places=4)
        self.assertEqual(ic["top_industry"]["name"], "白酒")
        self.assertEqual(ic["coverage"], [3, 3])

    def test_industry_missing_unavailable(self):
        reports = {"AAA": _brief("AAA"), "BBB": _brief("BBB")}
        res = _run(reports, "AAA,BBB")
        ic = res.summary["industry_concentration"]
        self.assertFalse(ic["available"])
        self.assertIn("unavailable", ic["note"])

    def test_industry_partial_coverage_renormalized(self):
        reports = {"AAA": _brief("AAA", industry="白酒"),
                   "BBB": _brief("BBB", industry="白酒"),
                   "CCC": _brief("CCC")}
        res = _run(reports, "AAA,BBB,CCC")
        ic = res.summary["industry_concentration"]
        self.assertTrue(ic["available"])
        self.assertEqual(ic["coverage"], [2, 3])
        self.assertEqual(ic["missing"], ["CCC"])
        # 仅白酒已知→归一后占 100%→HHI=1
        self.assertAlmostEqual(ic["hhi"], 1.0, places=4)


class TestRiskContribution(unittest.TestCase):
    def test_risk_contribution_hand_computed(self):
        reports = {"AAA": _brief("AAA", vol=20.0),
                   "BBB": _brief("BBB", vol=30.0),
                   "CCC": _brief("CCC", vol=10.0)}
        res = _run(reports, "AAA,BBB,CCC")
        rk = res.summary["risk_contribution"]
        self.assertTrue(rk["available"])
        self.assertEqual(rk["method"], "weight_x_annual_vol")
        # 等权×波动率 20/30/10 → 归一 1/3,1/2,1/6
        self.assertAlmostEqual(rk["shares"]["AAA"], 1.0 / 3.0, places=4)
        self.assertAlmostEqual(rk["shares"]["BBB"], 0.5, places=4)
        self.assertAlmostEqual(rk["shares"]["CCC"], 1.0 / 6.0, places=4)
        self.assertEqual(rk["top"]["code"], "BBB")
        self.assertAlmostEqual(rk["top"]["share"], 0.5, places=4)

    def test_risk_contribution_missing_unavailable(self):
        reports = {"AAA": _brief("AAA"), "BBB": _brief("BBB")}
        res = _run(reports, "AAA,BBB")
        rk = res.summary["risk_contribution"]
        self.assertFalse(rk["available"])
        self.assertIn("unavailable", rk["note"])


class TestLiquidity(unittest.TestCase):
    def test_volume_ratio_flag(self):
        reports = {"AAA": _brief("AAA", volume_ratio=0.3),
                   "BBB": _brief("BBB", volume_ratio=1.2)}
        res = _run(reports, "AAA,BBB")
        lq = res.summary["liquidity"]
        self.assertTrue(lq["available"])
        self.assertTrue(any("AAA" in f and "缩量" in f for f in lq["flags"]))
        self.assertFalse(any("BBB" in f for f in lq["flags"]))

    def test_turnover_flag(self):
        reports = {"AAA": _brief("AAA", turnover=0.2)}
        res = _run(reports, "AAA")
        lq = res.summary["liquidity"]
        self.assertTrue(lq["available"])
        self.assertTrue(any("换手偏低" in f for f in lq["flags"]))

    def test_liquidity_missing_unavailable(self):
        reports = {"AAA": _brief("AAA"), "BBB": _brief("BBB")}
        res = _run(reports, "AAA,BBB")
        lq = res.summary["liquidity"]
        self.assertFalse(lq["available"])
        self.assertIn("unavailable", lq["note"])


class TestMissingHonesty(unittest.TestCase):
    """铁律①：缺失数据一律 unavailable，绝不以 0/均值/硬编码顶替。"""

    def test_bare_brief_all_four_unavailable(self):
        reports = {"AAA": _brief("AAA"), "BBB": _brief("BBB"), "CCC": _brief("CCC")}
        res = _run(reports, "AAA,BBB,CCC")
        s = res.summary
        for key in ("return_correlation", "industry_concentration",
                    "risk_contribution", "liquidity"):
            self.assertFalse(s[key]["available"], key)
            self.assertTrue(s[key].get("note"), key)

    def test_risk_inputs_missing_stay_none(self):
        risk = _risk_inputs_from_report(_brief("AAA"))
        self.assertIsNone(risk["returns"])
        self.assertEqual(risk["industry"], "")
        self.assertIsNone(risk["volatility_pct"])
        self.assertIsNone(risk["volume_ratio"])
        self.assertIsNone(risk["turnover_pct"])
        self.assertIsNone(risk["avg_volume"])


class TestExistingRiskPreserved(unittest.TestCase):
    """保留原 HHI + 方向同质风险，并合并深化风险。"""

    def test_hhi_and_direction_homogeneity(self):
        reports = {"AAA": _brief("AAA", returns=_A, industry="白酒", vol=20.0),
                   "BBB": _brief("BBB", returns=_B, industry="白酒", vol=30.0),
                   "CCC": _brief("CCC", returns=_C, industry="银行", vol=10.0)}
        res = _run(reports, "AAA,BBB,CCC")
        s = res.summary
        self.assertAlmostEqual(s["hhi"], 1.0 / 3.0, places=4)
        self.assertTrue(any("全部成功持仓均为偏多方向" in r for r in s["risks"]))
        # 深化风险并入：高度相关对 / 行业集中度 / 风险贡献集中
        self.assertTrue(any("高度相关对" in r for r in s["risks"]))
        self.assertTrue(any("行业集中度偏高" in r for r in s["risks"]))
        self.assertTrue(any("风险贡献集中" in r for r in s["risks"]))

    def test_error_rows_not_fatal(self):
        reports = {"AAA": _brief("AAA")}
        res = _run(reports, "AAA,BAD1,BAD2")
        self.assertEqual(res.summary["ok"], 1)
        self.assertEqual(res.summary["failed"], 2)
        errs = {r.code: r.error for r in res.failed_rows}
        self.assertIn("network down", errs["BAD1"])
        self.assertIn("bad symbol", errs["BAD2"])

    def test_insufficient_excluded(self):
        reports = {"AAA": _brief("AAA"), "INS": _brief("INS", quality="insufficient")}
        res = _run(reports, "AAA,INS")
        self.assertEqual(res.summary["ok"], 1)
        self.assertEqual(res.summary["insufficient"], 1)
        self.assertFalse(res.gate_passed)


class TestOutputIntegration(unittest.TestCase):
    def _rich(self):
        reports = {"AAA": _brief("AAA", returns=_A, industry="白酒", vol=20.0, volume_ratio=0.3),
                   "BBB": _brief("BBB", returns=_B, industry="白酒", vol=30.0),
                   "CCC": _brief("CCC", returns=_C, industry="银行", vol=10.0)}
        return _run(reports, "AAA,BBB,CCC")

    def test_markdown_deep_section(self):
        md = self._rich().to_markdown()
        self.assertIn("## 组合风险深化（v17.1）", md)
        self.assertIn("收益相关", md)
        self.assertIn("行业集中度", md)
        self.assertIn("免责声明", md)

    def test_markdown_unavailable_notes(self):
        reports = {"AAA": _brief("AAA"), "BBB": _brief("BBB")}
        md = _run(reports, "AAA,BBB").to_markdown()
        self.assertIn("## 组合风险深化（v17.1）", md)
        self.assertIn("unavailable", md)

    def test_build_document_deep_section(self):
        doc = self._rich().build_document()
        titles = [sec.title for sec in doc.sections]
        self.assertIn("组合风险深化", titles)

    def test_to_dict_summary_keys_and_disclaimer(self):
        d = self._rich().to_dict()
        for key in ("return_correlation", "industry_concentration",
                    "risk_contribution", "liquidity"):
            self.assertIn(key, d["summary"])
        self.assertTrue(d["disclaimer"])
        # 逐行 JSON 不携带原始收益序列（派生相关在 summary）
        for row in d["rows"]:
            self.assertNotIn("returns", row)


class TestParseHoldings(unittest.TestCase):
    def test_parse_equal(self):
        hs = parse_holdings("AAA,BBB")
        self.assertEqual([h.code for h in hs], ["AAA", "BBB"])
        self.assertTrue(all(h.weight == 0 for h in hs))

    def test_parse_weights(self):
        hs = parse_holdings("AAA:0.6,BBB:0.4")
        self.assertAlmostEqual(hs[0].weight, 0.6)
        self.assertAlmostEqual(hs[1].weight, 0.4)

    def test_negative_weight_raises(self):
        with self.assertRaises(ValueError):
            parse_holdings("AAA:-0.1")

    def test_holdings_from_file(self):
        fh = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
        try:
            fh.write("code,weight\nAAA,0.5\nBBB,0.5\n")
            fh.close()
            hs = holdings_from_file(fh.name)
            self.assertEqual([h.code for h in hs], ["AAA", "BBB"])
        finally:
            os.unlink(fh.name)


if __name__ == "__main__":
    unittest.main()