# -*- coding: utf-8 -*-
"""v16.0 数据完整性回归：交叉验证、HTTP 缓存与装饰器缓存。"""
import copy
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

from stock_researcher import data_cache
from stock_researcher import data_multi_source as dms


class _StubAdapter:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.available = True
        self.calls = 0

    def query(self, market, category, **params):
        self.calls += 1
        if self.error:
            raise self.error
        return copy.deepcopy(self.result)


class _Response:
    def __init__(self, body, headers=None):
        self.body = body
        self.headers = headers or {}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestValidationIntegrity(unittest.TestCase):
    def setUp(self):
        self.router = dms.MultiSourceRouter()

    def test_unavailable_shell_is_not_a_success_sample(self):
        self.router._adapters = {
            dms.DataSource.SINA: _StubAdapter({"available": False, "price": 999}),
            dms.DataSource.XUEQIU: _StubAdapter({"price": "100.5"}),
        }
        routing = {("cn", dms.DataCategory.REALTIME_QUOTE):
                   [dms.DataSource.SINA, dms.DataSource.XUEQIU]}
        with patch.object(dms, "SOURCE_ROUTING", routing):
            result = self.router.query_with_validation(
                "cn", dms.DataCategory.REALTIME_QUOTE, code="600519")
        self.assertTrue(result.success)
        self.assertFalse(result.validated)
        self.assertEqual(result.source_count, 1)
        self.assertEqual(result.source_observations[0]["unavailable"], True)
        self.assertEqual(result.source_observations[1]["candidate_value"], "100.5")
        self.assertEqual(result.data["_sample_count"], 1)
        health = self.router.get_health_status()
        self.assertEqual(health["sina"]["soft_failure_count"], 1)
        self.assertEqual(health["sina"]["unavailable_count"], 1)

    def test_cross_validate_records_medians_conflicts_and_sources(self):
        results = [
            ("a", {"price": "100", "name": "A"}),
            ("b", {"current": "102", "name": "B"}),
            ("c", {"last": "300", "name": "C"}),
        ]
        validated, confidence, merged = self.router.cross_validate(results)
        self.assertFalse(validated)
        self.assertEqual(merged["_field_medians"]["price"], 102.0)
        self.assertEqual(merged["_sample_count"], 3)
        self.assertEqual(merged["price"], 102.0)
        self.assertEqual(len(merged["_sources"]), 3)
        self.assertEqual(len(merged["_candidate_values"]), 3)
        self.assertTrue(any("deviation" in item for item in merged["_conflicts"]))
        self.assertLessEqual(confidence, dms.SINGLE_SOURCE_CONFIDENCE)

    def test_single_source_never_validated(self):
        validated, confidence, merged = self.router.cross_validate(
            [("only", {"price": 10})])
        self.assertFalse(validated)
        self.assertLessEqual(confidence, dms.SINGLE_SOURCE_CONFIDENCE)
        self.assertEqual(merged["_source_count"], 1)

    def test_ohlc_series_is_not_merged_or_mutated(self):
        series = [{"day": "2026-01-01", "open": 1, "high": 2, "low": 1, "close": 2}]
        original = copy.deepcopy(series)
        validated, _, merged = self.router.cross_validate(
            [("a", series), ("b", copy.deepcopy(series))], field="close")
        self.assertFalse(validated)
        self.assertEqual(merged, series)
        self.assertEqual(series, original)

    def test_ohlc_mapping_keeps_primary_snapshot_atomic(self):
        primary = {"open": 1, "high": 3, "low": 1, "close": 2}
        merged = self.router.cross_validate(
            [("a", primary), ("b", {"open": 9, "high": 10, "low": 8, "close": 9})],
            field="close")[2]
        self.assertEqual({k: merged[k] for k in primary}, primary)
        self.assertEqual(merged["_field_medians"]["close"], 5.5)

    def test_safe_number_rejects_non_finite_and_booleans(self):
        self.assertEqual(dms._safe_number("1,234.5"), 1234.5)
        self.assertIsNone(dms._safe_number("NaN"))
        self.assertIsNone(dms._safe_number(float("inf")))
        self.assertIsNone(dms._safe_number(True))
        self.assertIsNone(dms._safe_number("5%"))

    def test_health_distinguishes_soft_and_hard_failures(self):
        tracker = dms.SourceHealthTracker()
        source = dms.DataSource.SINA
        tracker.record_failure(source, 10, "empty", soft=True, reason="no_data")
        tracker.record_failure(source, 20, "offline")
        tracker.record_success(source, 30)
        status = tracker.status()[source.value]
        self.assertEqual(status["no_data_count"], 1)
        self.assertEqual(status["soft_failure_count"], 1)
        self.assertEqual(status["hard_failure_count"], 1)
        self.assertEqual(status["success_rate"], round(1 / 3, 3))
        self.assertEqual(status["total_latency_ms"], 60.0)
        self.assertEqual(status["latency_samples"], 3)
        self.assertEqual(status["recent_errors"], ["empty", "offline"])

    def test_fast_query_still_returns_first_source_without_validation(self):
        self.router._adapters = {
            dms.DataSource.SINA: _StubAdapter({"price": 10}),
            dms.DataSource.XUEQIU: _StubAdapter({"price": 10}),
        }
        routing = {("cn", dms.DataCategory.REALTIME_QUOTE):
                   [dms.DataSource.SINA, dms.DataSource.XUEQIU]}
        with patch.object(dms, "SOURCE_ROUTING", routing):
            result = self.router.query("cn", dms.DataCategory.REALTIME_QUOTE)
        self.assertEqual(result.source, "sina")
        self.assertFalse(result.validated)
        self.assertEqual(result.source_observations, [])
        self.assertEqual(self.router._adapters[dms.DataSource.XUEQIU].calls, 0)


class TestHttpCacheIntegrity(unittest.TestCase):
    def test_304_returns_cached_text_and_json_without_mutation(self):
        client = dms._HttpClient()
        text_url = "https://example.invalid/text"
        json_url = "https://example.invalid/json"
        responses = [
            _Response(b"hello", {"ETag": '"v1"'}),
            urllib.error.HTTPError(text_url, 304, "Not Modified", {}, None),
            _Response(b'{"items":[1]}', {"ETag": '"v1"'}),
            urllib.error.HTTPError(json_url, 304, "Not Modified", {}, None),
        ]
        with patch("urllib.request.urlopen", side_effect=responses):
            self.assertEqual(client.get(text_url), (b"hello", False))
            self.assertEqual(client.get(text_url), (b"hello", True))
            first, _ = client.get_json(json_url)
            first["items"].append(2)
            second, hit = client.get_json(json_url)
            self.assertTrue(hit)
            self.assertEqual(second, {"items": [1]})
        stats = client.stats()
        self.assertEqual(stats["hits"], 2)
        self.assertEqual(stats["entries"], 2)

    def test_lru_and_byte_limit(self):
        client = dms._HttpClient(max_cache_entries=2, max_cache_bytes=100)
        bodies = [b"a" * 10, b"b" * 10, b"a" * 10, b"c" * 10]
        with patch("urllib.request.urlopen", side_effect=[_Response(b) for b in bodies]):
            client.get("https://example.invalid/a")
            client.get("https://example.invalid/b")
            client.get("https://example.invalid/a")  # a becomes MRU
            client.get("https://example.invalid/c")
            self.assertIn("https://example.invalid/a", client._cache)
            self.assertNotIn("https://example.invalid/b", client._cache)
        tiny = dms._HttpClient(max_cache_bytes=5)
        with patch("urllib.request.urlopen", return_value=_Response(b"123456")):
            tiny.get("https://example.invalid/large")
        self.assertEqual(tiny.stats()["entries"], 0)
        self.assertEqual(tiny.stats()["bytes"], 0)

    def test_stats_and_clear(self):
        client = dms._HttpClient()
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            self.assertEqual(client.get("https://example.invalid/x"), (None, False))
        self.assertEqual(client.stats()["errors"], 1)
        client.clear()
        self.assertEqual(client.stats()["entries"], 0)


class TestDecoratorCacheIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.patches = [
            patch.object(data_cache, "_DISK_CACHE_DIR", self.directory),
            patch.object(data_cache, "_MEM_CACHE", {}),
            patch.object(data_cache, "_KNOWN_KEYS", set()),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_mutable_values_are_isolated(self):
        calls = []

        @data_cache.cached(ttl=60)
        def sample(x):
            calls.append(x)
            return {"items": [x]}

        first = sample(1)
        first["items"].append(99)
        self.assertEqual(sample(1), {"items": [1]})
        self.assertEqual(len(calls), 1)

    def test_atomic_replace_and_temp_cleanup(self):
        @data_cache.cached(ttl=60)
        def sample():
            return {"value": 1}

        sample()
        self.assertEqual(len(list(self.directory.glob("*.json"))), 1)
        self.assertEqual(list(self.directory.glob(".*.tmp")), [])
        with patch.object(data_cache.os, "replace", side_effect=OSError("boom")):
            @data_cache.cached(ttl=60)
            def failed():
                return {"value": 2}
            failed()
        self.assertEqual(list(self.directory.glob(".*.tmp")), [])

    def test_cache_clear_removes_disk_after_memory_eviction(self):
        @data_cache.cached(ttl=60)
        def sample(x):
            return {"value": x}

        with patch.object(data_cache, "_MEM_MAX_SIZE", 1):
            sample(1)
            sample(2)
        self.assertEqual(len(data_cache._MEM_CACHE), 1)
        sample.cache_clear()
        self.assertEqual(list(self.directory.glob("*.json")), [])
        self.assertEqual(data_cache._MEM_CACHE, {})

    def test_clear_all_removes_atomic_temp_files(self):
        (self.directory / "orphan.tmp").write_text("partial", encoding="utf-8")
        (self.directory / "stale.json").write_text("{}", encoding="utf-8")
        self.assertEqual(data_cache.clear_all_cache(), 1)
        self.assertEqual(list(self.directory.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
