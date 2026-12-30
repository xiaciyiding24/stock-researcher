# -*- coding: utf-8 -*-
"""v16 案例预测、数据完整性、跟踪与行为协同的离线回归测试。"""
from __future__ import annotations

import io
import json
import random
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from stock_researcher.evolution_prediction_tracker import PredictionTracker
from stock_researcher.research_case_forecasting import (
    CaseBasedForecastEngine, CaseLibrary, HistoricalCase,
)
from stock_researcher.research_analysis import build_scenarios
from stock_researcher.research_contracts import ForecastDistribution, MarketQuote, PriceSeries
from stock_researcher import research_data
from stock_researcher.research_data import (
    CollectedData, LiveDataProvider, assess_freshness, merge_price_series,
    normalize_quote_data, validate_quote,
)
from stock_researcher.research_hub import ResearchHub
from stock_researcher.research_batch import BatchRow, _summarize
from stock_researcher.advisor_user_profile import UserBehaviorTracker


def make_prices(n=240, seed=11, drift=0.0004, vol=0.011):
    rng = random.Random(seed)
    values = [100.0]
    for _ in range(n - 1):
        values.append(values[-1] * (1 + rng.gauss(drift, vol)))
    return values


def make_dates(n, start=date(2025, 1, 1)):
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def make_data(n=220):
    prices = make_prices(n)
    dates = make_dates(n)
    series = PriceSeries("600519", dates=dates, closes=prices, opens=prices,
                         highs=[x * 1.01 for x in prices], lows=[x * 0.99 for x in prices],
                         volumes=[1000 + i for i in range(n)], source="unit", quality="actual")
    quote = MarketQuote("600519", name="测试公司", price=prices[-1], prev_close=prices[-2],
                        timestamp=dates[-1] + "T15:00:00+08:00", source="unit",
                        quality="actual", freshness="closing")
    return CollectedData(symbol="600519", asset_type="stock", market="cn",
                         quote=quote, history=series, sources=["unit"])


class TestCaseForecasting(unittest.TestCase):
    def test_distribution_validation_and_playbook(self):
        prices = make_prices(260)
        forecasts = CaseBasedForecastEngine().forecast_multi(
            prices, dates=make_dates(len(prices)), symbol="600519",
            horizons=[("1d", 1), ("1M", 21)], volumes=[1000] * len(prices),
        )
        for forecast in forecasts:
            self.assertAlmostEqual(
                forecast.probability_up + forecast.probability_down + forecast.probability_flat,
                1.0, places=3,
            )
            quantiles = [forecast.quantiles[f"p{q:02d}"] for q in (5, 25, 50, 75, 95)]
            self.assertEqual(quantiles, sorted(quantiles))
            self.assertGreater(forecast.sample_size, 0)
            self.assertTrue(forecast.analogs)
            self.assertEqual(forecast.validation["method"], "expanding_window_purged_embargo")
            self.assertIn("interval_coverage", forecast.validation)
            self.assertIn("magnitude_mae_pct", forecast.validation)
            self.assertTrue(forecast.playbook)

    def test_future_external_cases_are_excluded(self):
        current = make_prices(200)
        future = make_prices(200, seed=99)
        library = CaseLibrary([HistoricalCase(
            "future", "FUTURE", make_dates(200, date(2030, 1, 1)), future,
            asset_type="stock", regime="bull",
        )])
        engine = CaseBasedForecastEngine(case_library=library)
        rows = engine._training_cases(
            current, make_dates(200), True, 5, 199, "600519", "stock", [],
            point_in_time=False, validation_date=datetime(2025, 7, 20),
        )
        self.assertTrue(rows)
        self.assertTrue(all(row.case_id == "current_history" for row in rows))

    def test_validation_targets_are_purged_before_origin(self):
        prices = make_prices(240)
        engine = CaseBasedForecastEngine()
        seen = []
        real = engine._predict_training

        def wrapped(train, current, symbol, regime, origin_index, origin_date, days, daily_vol):
            if origin_date is not None and origin_index < len(prices) - 1:
                seen.append((origin_date, max(row.target_date for row in train if row.target_date)))
            return real(train, current, symbol, regime, origin_index, origin_date, days, daily_vol)

        engine._predict_training = wrapped
        engine.forecast_horizon(prices, "1M", 21, dates=make_dates(len(prices)), symbol="600519")
        self.assertTrue(seen)
        for origin, latest_target in seen:
            self.assertLessEqual(latest_target, origin - timedelta(days=engine.embargo))

    def test_nonpositive_prices_abstain_without_time_compression(self):
        forecast = CaseBasedForecastEngine().forecast_horizon(
            [100.0] * 100 + [0.0] + [101.0] * 100, "1d", 1,
        )
        self.assertTrue(forecast.abstain)
        self.assertEqual(forecast.quality, "insufficient")
        self.assertTrue(any("非正" in warning for warning in forecast.warnings))

    def test_abstain_does_not_create_placeholder_scenarios(self):
        forecast = ForecastDistribution("1M", 21, abstain=True, quality="insufficient")
        self.assertEqual(build_scenarios([forecast], current_price=100), [])

    def test_case_library_json_round_trip(self):
        library = CaseLibrary([HistoricalCase(
            "c1", "AAA", make_dates(100), make_prices(100), asset_type="stock", regime="bull",
        )])
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "cases.json"
            library.save(str(path))
            loaded = CaseLibrary.load(str(path))
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded.all()[0].regime, "bull")


class TestDataIntegrity(unittest.TestCase):
    def test_freshness_uses_observation_not_fetch_time(self):
        now = datetime(2026, 12, 23, 12, 0, tzinfo=timezone(timedelta(hours=8)))
        self.assertEqual(assess_freshness("2026-12-23T11:59:30+08:00", now=now), "realtime")
        self.assertEqual(assess_freshness("2026-12-20T11:59:30+08:00", now=now), "stale")
        self.assertEqual(assess_freshness("", now=now), "unknown")

    def test_missing_observation_time_is_not_fabricated(self):
        quote = normalize_quote_data({"price": 100}, "600519", source="unit")
        self.assertEqual(quote.timestamp, "")
        self.assertEqual(quote.freshness, "unknown")
        self.assertTrue(any("观测时间" in warning for warning in quote.warnings))

    def test_quote_validation_propagates_conflicts(self):
        quote = validate_quote(MarketQuote("600519", price=100, source="unit"),
                               source_confidence=0.7, source_count=2,
                               conflicts=["来源A=100 vs 来源B=103"])
        self.assertFalse(quote.validated)
        self.assertEqual(quote.source_count, 2)
        self.assertAlmostEqual(quote.source_confidence, 0.7)
        self.assertIn("来源A=100", quote.conflicts[0])
        self.assertIn("_data_integrity", quote.raw)

    def test_provider_preserves_source_observation_and_validation(self):
        observed = datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)

        class Router:
            def query_with_validation(self, market, category, **kwargs):
                return SimpleNamespace(
                    success=True, source="a,b", data={"price": 100, "timestamp": observed.isoformat()},
                    fetched_at=0.0, confidence=0.92, validated=True, source_count=2,
                    source_observations=[{"source": "a", "parsed_value": 100}], conflicts=[],
                )

        class NoNetwork:
            @staticmethod
            def quote(*args, **kwargs):
                raise AssertionError("离线模式不应触发网络行情回退")

        provider = LiveDataProvider(router=Router(), cache_ttl=0, use_network=False)
        with mock.patch.object(research_data.EastmoneyClient, "quote", side_effect=NoNetwork.quote):
            quote = provider.get_quote("600519")
        self.assertTrue(quote.validated)
        self.assertEqual(quote.source_count, 2)
        self.assertEqual(quote.timestamp, observed.isoformat())
        self.assertEqual(quote.freshness, "realtime")
        self.assertEqual(quote.source_observations[0]["source"], "a")

    def test_stale_observation_survives_failed_fallbacks(self):
        class Router:
            def query_with_validation(self, market, category, **kwargs):
                return SimpleNamespace(
                    success=True, source="a", data={"price": 100, "timestamp": "2020-01-02T15:00:00+08:00"},
                    fetched_at=0.0, confidence=0.9, validated=True, source_count=1,
                    source_observations=[], conflicts=[],
                )

        provider = LiveDataProvider(router=Router(), cache_ttl=0, use_network=True)
        with mock.patch.object(research_data.EastmoneyClient, "quote", return_value=None), \
                mock.patch.object(LiveDataProvider, "_marketdata_quote", return_value=None), \
                mock.patch.object(LiveDataProvider, "_yfinance_quote", return_value=None):
            quote = provider.get_quote("600519")
        self.assertIsNotNone(quote)
        self.assertEqual(quote.price, 100)
        self.assertEqual(quote.freshness, "stale")
        self.assertFalse(quote.reliable)

    def test_reliable_fallback_replaces_stale_observation(self):
        now = datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)

        class Router:
            def query_with_validation(self, market, category, **kwargs):
                return SimpleNamespace(
                    success=True, source="a", data={"price": 100, "timestamp": "2020-01-02T15:00:00+08:00"},
                    fetched_at=0.0, confidence=0.9, validated=False, source_count=1,
                    source_observations=[], conflicts=[],
                )

        fresh = MarketQuote("600519", price=101, timestamp=now.isoformat(), source="eastmoney",
                            freshness="realtime", quality="actual")
        provider = LiveDataProvider(router=Router(), cache_ttl=0, use_network=True)
        with mock.patch.object(research_data.EastmoneyClient, "quote", return_value=fresh):
            quote = provider.get_quote("600519")
        self.assertEqual(quote.price, 101)
        self.assertEqual(quote.source, "eastmoney")
        self.assertTrue(quote.reliable)

    def test_collect_returns_partial_data_after_total_budget(self):
        release = threading.Event()

        class SlowProvider(LiveDataProvider):
            def get_quote(self, *args, **kwargs):
                release.wait(2.0)
                return MarketQuote("600519", price=100, source="slow")

        provider = SlowProvider(use_network=True, cache_ttl=0, time_budget=0.05)
        started = datetime.now()
        try:
            data = provider.collect(
                "600519", include_news=False, include_flow=False, include_fundamentals=False,
                overrides={"history": PriceSeries("600519", closes=[100, 101], source="unit")},
            )
        finally:
            release.set()
        self.assertLess((datetime.now() - started).total_seconds(), 1.0)
        self.assertTrue(any("总预算" in error for error in data.errors))
        self.assertIsNotNone(data.history)

    def test_history_merge_reports_overlap_without_mixing_ohlc(self):
        dates = make_dates(30)
        primary = PriceSeries("X", dates=dates, closes=[100 + i for i in range(30)],
                              opens=[100 + i for i in range(30)], source="a", quality="actual")
        secondary = PriceSeries("X", dates=dates, closes=[100 + i for i in range(30)],
                                opens=[999 + i for i in range(30)], source="b", quality="actual")
        merged = merge_price_series(primary, secondary)
        self.assertTrue(merged.validated)
        self.assertEqual(merged.opens[0], 100)
        self.assertEqual(merged.source_count, 2)


class TestMarketPerformanceSummary(unittest.TestCase):
    def test_batch_summary_combines_breadth_forecast_and_quality(self):
        rows = [
            BatchRow("A", score=40, direction="bullish", confidence=0.7,
                     quality_status="actual", probability_up_1m=0.65,
                     probability_down_1m=0.25, probability_flat_1m=0.10,
                     median_return_1m=3.0, skill_1m=0.2, stability_1m=0.8, abstain_1m=False),
            BatchRow("B", score=-20, direction="bearish", confidence=0.6,
                     quality_status="derived", probability_up_1m=0.30,
                     probability_down_1m=0.60, probability_flat_1m=0.10,
                     median_return_1m=-2.0, skill_1m=-0.1, stability_1m=0.4, abstain_1m=False),
        ]
        summary = _summarize(rows, "")
        self.assertEqual(summary["forecast_1m"]["valid_count"], 2)
        self.assertAlmostEqual(summary["forecast_1m"]["avg_probability_up"], 0.475)
        self.assertEqual(summary["directional_breadth_pct"], 0.5)
        self.assertTrue(summary["market_insights"])
        self.assertGreater(summary["score_dispersion"], 15)


class TestResearchCollaboration(unittest.TestCase):
    def test_hub_report_contains_validation_and_playbook(self):
        report = ResearchHub().analyze("600519", data=make_data())
        self.assertEqual(report.schema_version, "17.2")
        self.assertTrue(report.prediction_playbook)
        self.assertTrue(any(f.validation.get("evaluated", 0) for f in report.forecasts))
        self.assertIn("provenance", report.data_quality.to_dict())
        markdown = ResearchHub.to_markdown(report)
        self.assertIn("样本外验证", markdown)
        self.assertIn("条件化复核计划", markdown)

    def test_tracking_and_behavior_are_wired_without_network(self):
        with tempfile.TemporaryDirectory() as td:
            tracker = PredictionTracker(data_dir=td)
            behavior = UserBehaviorTracker(data_dir=td)
            hub = ResearchHub(tracker=tracker, behavior_analytics=behavior)
            report = hub.analyze("600519", data=make_data(), track=True, client_id="client-1")
            self.assertGreater(report.tracking.get("recorded", 0), 0)
            self.assertEqual(report.behavior_insights["event_counts"]["report"], 1)
            lines = (Path(td) / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), report.tracking["recorded"])
            for line in lines:
                row = json.loads(line)
                self.assertIsNotNone(row["baseline_price"])
                self.assertEqual(row["status"], "pending")

    def test_cases_cli_runs_offline(self):
        from research_hub_cli import main
        with tempfile.TemporaryDirectory() as td:
            prices = make_prices(180)
            library = CaseLibrary([HistoricalCase(
                "old", "OLD", make_dates(180), make_prices(180, seed=4),
                asset_type="stock", regime="bull",
            )])
            library_path = Path(td) / "cases.json"
            library.save(str(library_path))
            csv_path = Path(td) / "current.csv"
            csv_path.write_text(
                "date,close\n" + "\n".join(f"{d},{p}" for d, p in zip(make_dates(180), prices)),
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["cases", "--library", str(library_path), "--path", str(csv_path),
                             "--symbol", "600519", "--format", "json"])
            self.assertEqual(code, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["case_count"], 1)
            self.assertEqual(len(payload["forecasts"]), 5)


class TestRegimeConditioningV171(unittest.TestCase):
    """v17.1：体制条件化激活、点时自动检测、展宽覆盖诚实。"""

    def _bull_series(self, n=260):
        random.seed(7)
        p = [100.0]
        for _ in range(n - 1):
            p.append(p[-1] * (1 + 0.0015 + random.gauss(0, 0.012)))
        return p

    def test_regime_conditioning_changes_output(self):
        from stock_researcher.research_case_forecasting import CaseBasedForecastEngine
        eng = CaseBasedForecastEngine()
        p = self._bull_series()
        bull = eng.forecast_horizon(p, "5d", 5, symbol="T", regime="bull")
        bear = eng.forecast_horizon(p, "5d", 5, symbol="T", regime="bear")
        self.assertNotAlmostEqual(bull.probability_up, bear.probability_up, places=3)

    def test_auto_detect_regime(self):
        from stock_researcher.research_case_forecasting import CaseBasedForecastEngine, _normalize_regime
        eng = CaseBasedForecastEngine()
        f = eng.forecast_horizon(self._bull_series(), "5d", 5, symbol="T", regime="unknown")
        self.assertEqual(f.regime, "bull")
        self.assertEqual(_normalize_regime("牛市"), "bull")
        self.assertEqual(_normalize_regime("bearish"), "bear")

    def test_validation_reports_raw_coverage(self):
        from stock_researcher.research_case_forecasting import CaseBasedForecastEngine
        eng = CaseBasedForecastEngine()
        f = eng.forecast_horizon(self._bull_series(), "5d", 5, symbol="T")
        self.assertIn("interval_coverage_raw", f.validation)
        self.assertIn("interval_coverage", f.validation)


if __name__ == "__main__":
    unittest.main()
