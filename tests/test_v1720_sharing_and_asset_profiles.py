# -*- coding: utf-8 -*-
"""v17.2 资产预测契约、分享发布与本地权限回归测试。"""
from __future__ import annotations

import io
import json
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from stock_researcher.asset_profiles import apply_asset_guardrails, profile_to_dict
from stock_researcher.research_analysis import ResearchAnalyzer
from stock_researcher.research_case_forecasting import CaseBasedForecastEngine
from stock_researcher.research_contracts import (
    EvidenceLedger, ForecastDistribution, FundSnapshot, FuturesContract,
    FuturesCurve, PriceSeries,
)
from stock_researcher.research_sharing import (
    ShareConflictError, ShareNotFoundError, SharePermissionError,
    ShareStore, ShareValidationError, normalize_share_payload, share_to_markdown,
)


def make_prices(n=180, seed=7):
    rng = random.Random(seed)
    values = [100.0]
    for _ in range(n - 1):
        values.append(values[-1] * (1 + rng.gauss(0.0004, 0.01)))
    return values


def make_dates(n):
    start = date(2025, 1, 1)
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def sample_payload():
    return {
        "symbol": "600519",
        "name": "测试公司",
        "asset_type": "stock",
        "market": "cn",
        "as_of": "2026-12-29T15:00:00+08:00",
        "data_cutoff": "2026-12-29T15:00:00+08:00",
        "price": 123.4,
        "change_pct": 1.2,
        "direction": "bullish",
        "score": 25.0,
        "confidence": 0.62,
        "executive_summary": "测试摘要：趋势与动量偏强。",
        "risks": ["波动风险"],
        "forecasts": [{
            "horizon": "1M",
            "horizon_days": 21,
            "time_range": "自2026-12-29起未来21个交易日",
            "as_of": "2026-12-29T15:00:00+08:00",
            "direction": "bullish",
            "abstain": False,
            "probability_up": 0.58,
            "probability_down": 0.27,
            "probability_flat": 0.15,
            "median_return_pct": 2.1,
            "mean_return_pct": 2.3,
            "quantiles": {"p05": -5.0, "p25": -1.0, "p50": 2.1, "p75": 4.0, "p95": 8.0},
            "interval_level": 0.90,
            "confidence": 0.62,
            "sample_size": 80,
            "effective_sample_size": 35.5,
            "method": "case_knn_purged_v16",
            "quality": "derived",
        }],
    }


class TestUnifiedForecastContract(unittest.TestCase):
    def test_case_forecast_has_time_range_and_confidence_explanation(self):
        prices = make_prices(220)
        forecast = CaseBasedForecastEngine().forecast_horizon(
            prices, "1M", 21, dates=make_dates(len(prices)),
            symbol="600519", asset_type="stock",
        )
        self.assertEqual(forecast.asset_type, "stock")
        self.assertTrue(forecast.as_of.startswith("2025-"))
        self.assertIn("21 个交易日", forecast.time_range)
        self.assertEqual(forecast.interval_level, 0.90)
        self.assertIn("置信度", forecast.confidence_explanation)
        self.assertIn("不等于上涨概率", forecast.confidence_explanation)
        self.assertIn("不构成", forecast.disclaimer)

    def test_abstaining_forecast_hides_distribution_but_keeps_metadata(self):
        forecast = ForecastDistribution(
            "1M", 21, abstain=True, quality="insufficient", confidence=0.2,
            warnings=["样本不足"],
        )
        forecast = apply_asset_guardrails(forecast, "stock")
        payload = forecast.to_dict()
        self.assertIsNone(payload["probability_up"])
        self.assertIsNone(payload["median_return_pct"])
        self.assertEqual(payload["quantiles"], {})
        self.assertIn("21 个交易日", payload["time_range"])
        self.assertIn("弃权", payload["confidence_explanation"])

    def test_fund_otc_guardrail_caps_confidence_and_flags_nav_timing(self):
        forecast = ForecastDistribution("1M", 21, confidence=0.9, sample_size=100)
        snapshot = FundSnapshot("110022", fund_type="otc", official_nav=1.2,
                                nav_date="2026-12-29", quality="actual")
        forecast = apply_asset_guardrails(forecast, "fund", fund_snapshot=snapshot)
        self.assertLessEqual(forecast.confidence, 0.75)
        self.assertTrue(any("披露值" in warning for warning in forecast.warnings))
        self.assertEqual(profile_to_dict("etf")["asset_type"], "fund")

    def test_futures_expiry_guardrail_abstains(self):
        forecast = ForecastDistribution(
            "1M", 21, direction="bullish", confidence=0.8,
            probability_up=0.65, probability_down=0.25, probability_flat=0.10,
            median_return_pct=3.0, quantiles={"p05": -4.0, "p95": 8.0},
            sample_size=100,
        )
        curve = FuturesCurve("RB", contracts=[FuturesContract(
            "RB2601", product="RB", price=3000, days_to_expiry=10,
            is_main=True, quality="actual",
        )])
        forecast = apply_asset_guardrails(forecast, "futures", futures_curve=curve)
        self.assertTrue(forecast.abstain)
        self.assertEqual(forecast.quality, "insufficient")
        self.assertEqual(forecast.quantiles, {})
        self.assertTrue(any("单合约预测弃权" in warning for warning in forecast.warnings))

    def test_fund_analysis_uses_optional_metadata_and_minimum_history(self):
        prices = make_prices(160)
        series = PriceSeries("110022", asset_type="fund", closes=prices,
                             source="unit", quality="actual")
        snapshot = FundSnapshot(
            "110022", official_nav=prices[-1], nav_date="2026-12-29",
            fund_type="otc", expense_ratio=0.8, manager_tenure_years=5.0,
            top10_holding_pct=35.0, fund_size_yi=80.0, source="unit",
            quality="actual",
        )
        bundle = ResearchAnalyzer(EvidenceLedger()).fund(snapshot, series)
        names = {factor.name for factor in bundle.factors}
        self.assertTrue({"基金绩效", "费率成本", "经理稳定性", "持仓集中度"} <= names)
        short = PriceSeries("110022", asset_type="fund", closes=prices[:10], source="unit")
        short_bundle = ResearchAnalyzer(EvidenceLedger()).fund(snapshot, short)
        self.assertEqual(short_bundle.quality, "insufficient")
        self.assertFalse(any(factor.name == "基金绩效" for factor in short_bundle.factors))


class TestShareNormalization(unittest.TestCase):
    def test_normalizes_report_and_required_display_fields(self):
        content = normalize_share_payload(sample_payload())
        self.assertEqual(content["content_types"], ["market_data", "analysis", "forecast"])
        self.assertEqual(content["asset"]["symbol"], "600519")
        self.assertEqual(content["market_data"]["price"], 123.4)
        self.assertIn("置信度", content["forecasts"][0]["confidence_explanation"])
        self.assertTrue(content["disclaimer"])

    def test_rejects_invalid_probability_sum(self):
        payload = sample_payload()
        payload["forecasts"][0]["probability_up"] = 0.9
        with self.assertRaises(ShareValidationError):
            normalize_share_payload(payload)

    def test_rejects_non_finite_numbers(self):
        payload = sample_payload()
        payload["price"] = float("nan")
        with self.assertRaises(ShareValidationError):
            normalize_share_payload(payload)

    def test_markdown_contains_forecast_scope_and_disclaimer(self):
        content = normalize_share_payload(sample_payload())
        text = share_to_markdown({**content, "status": "published", "visibility": "private",
                                  "version": 1, "updated_at": "2026-12-30"})
        self.assertIn("时间范围", text)
        self.assertIn("置信度说明", text)
        self.assertIn("免责声明", text)


class TestShareStorePermissions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ShareStore(Path(self.tmp.name) / "shares.json")

    def test_private_draft_publish_and_public_visibility(self):
        draft = self.store.create(sample_payload(), actor_id="owner", visibility="private")
        self.assertEqual(draft["status"], "draft")
        with self.assertRaises(ShareNotFoundError):
            self.store.get(draft["share_id"], actor_id="stranger")
        published = self.store.publish(draft["share_id"], actor_id="owner")
        self.assertEqual(published["status"], "published")
        with self.assertRaises(ShareNotFoundError):
            self.store.get(published["share_id"], actor_id="stranger")
        self.store.set_visibility(published["share_id"], "public", actor_id="owner")
        public = self.store.get(published["share_id"], actor_id="stranger")
        self.assertNotIn("acl", public)
        self.assertNotIn("revisions", public)

    def test_editor_update_viewer_read_and_owner_only_withdraw(self):
        record = self.store.create(sample_payload(), actor_id="owner")
        share_id = record["share_id"]
        self.store.publish(share_id, actor_id="owner")
        self.store.grant(share_id, "editor", "editor", actor_id="owner")
        self.store.grant(share_id, "viewer", "viewer", actor_id="owner")
        updated_payload = sample_payload()
        updated_payload["executive_summary"] = "更新后的摘要。"
        updated = self.store.update(share_id, updated_payload, actor_id="editor")
        self.assertGreater(updated["version"], record["version"])
        self.assertEqual(updated["summary"], "更新后的摘要。")
        viewer = self.store.get(share_id, actor_id="viewer")
        self.assertNotIn("acl", viewer)
        with self.assertRaises(SharePermissionError):
            self.store.withdraw(share_id, actor_id="editor")
        with self.assertRaises(SharePermissionError):
            self.store.grant(share_id, "other", "viewer", actor_id="editor")
        self.store.withdraw(share_id, actor_id="owner")
        with self.assertRaises(ShareNotFoundError):
            self.store.get(share_id, actor_id="viewer")

    def test_version_conflict_and_historical_version(self):
        record = self.store.create(sample_payload(), actor_id="owner")
        share_id = record["share_id"]
        self.store.publish(share_id, actor_id="owner")
        current = self.store.get(share_id, actor_id="owner")
        self.store.update(share_id, sample_payload(), actor_id="owner", expected_version=current["version"])
        with self.assertRaises(ShareConflictError):
            self.store.update(share_id, sample_payload(), actor_id="owner", expected_version=current["version"])
        historical = self.store.get(share_id, actor_id="owner", version=record["version"])
        self.assertEqual(historical["version"], record["version"])

    def test_unlisted_is_readable_but_not_listed(self):
        record = self.store.create(sample_payload(), actor_id="owner", visibility="unlisted")
        share_id = record["share_id"]
        self.store.publish(share_id, actor_id="owner")
        self.assertEqual(self.store.get(share_id, actor_id="stranger")["share_id"], share_id)
        self.assertEqual(self.store.list(actor_id="stranger"), [])

    def test_persistence_and_audit(self):
        record = self.store.create(sample_payload(), actor_id="owner")
        share_id = record["share_id"]
        self.store.publish(share_id, actor_id="owner")
        reloaded = ShareStore(self.store.path)
        self.assertEqual(reloaded.get(share_id, actor_id="owner")["status"], "published")
        events = reloaded.audit(share_id, actor_id="owner")
        self.assertEqual({event["action"] for event in events}, {"create", "publish"})


class TestShareEntrypointContracts(unittest.TestCase):
    def test_mcp_registers_share_tools_and_supports_2x(self):
        source = (ROOT / "mcp_server.py").read_text(encoding="utf-8")
        self.assertIn("MCPServer as FastMCP", source)
        self.assertIn("async def publish_research_share", source)
        self.assertIn("async def manage_research_share", source)
        self.assertIn("inspect.iscoroutinefunction(server.list_tools)", source)

    def test_top_level_exports_share_api(self):
        import stock_researcher
        self.assertTrue(hasattr(stock_researcher, "ShareStore"))
        self.assertTrue(hasattr(stock_researcher, "apply_asset_guardrails"))


class TestShareCli(unittest.TestCase):
    def test_cli_publish_get_and_permission_exit_codes(self):
        from research_hub_cli import main
        with tempfile.TemporaryDirectory() as td:
            report = Path(td) / "report.json"
            report.write_text(json.dumps(sample_payload(), ensure_ascii=False), encoding="utf-8")
            store = Path(td) / "shares.json"
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["share", "publish", "--report", str(report),
                             "--store", str(store), "--actor", "owner"])
            self.assertEqual(code, 0)
            share_id = json.loads(buf.getvalue())["share_id"]
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["share", "get", share_id, "--store", str(store),
                             "--actor", "stranger"])
            self.assertEqual(code, 3)
            self.assertEqual(json.loads(buf.getvalue())["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
