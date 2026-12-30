# -*- coding: utf-8 -*-
"""v17.0 实测修复回归测试（离线、纯标准库，不触网）。

覆盖实测发现的铁律与可用性问题：
1. 弃权预测 to_dict 不再输出 0.5 占位概率/分位数；空序列警告不误报非正价格。
2. 离线数据不足不再把 data_cutoff 写成抓取时间、不再显示 +0.0 中性方向评分。
3. batch/portfolio 数据不足行不再计入 ok 与胜率聚合，gate_passed 与退出码一致。
4. parse_holdings 正确解析 hk:00700，拒绝部分权重；--file CSV 不再 NameError。
5. DatasetLoader.to_price_series 部分 --mapping 不丢失日期字段。
6. --format both 不带 --out 时 stdout 是单个可 json.loads 的信封。
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import research_hub_cli  # noqa: E402
import stock_predict  # noqa: E402
from stock_researcher.research_batch import BatchResearcher  # noqa: E402
from stock_researcher.research_contracts import (  # noqa: E402
    ForecastDistribution, ResearchReport, report_to_markdown,
)
from stock_researcher.research_data import DatasetLoader  # noqa: E402
from stock_researcher.research_portfolio import (  # noqa: E402
    PortfolioResearcher, holdings_from_file, parse_holdings,
)


def _run_cli(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = research_hub_cli.main(argv)
    return code, buf.getvalue()


class TestAbstainContract(unittest.TestCase):
    def test_abstain_to_dict_masks_probabilities_and_quantiles(self):
        fd = ForecastDistribution(
            horizon="1M", horizon_days=21, direction="bullish",
            probability_up=0.62, probability_down=0.33, probability_flat=0.05,
            median_return_pct=2.5, mean_return_pct=2.1,
            quantiles={"p05": -5.0, "p50": 2.5, "p95": 9.0},
            abstain=True, skill_score=-0.3,
        )
        d = fd.to_dict()
        self.assertTrue(d["abstain"])
        for k in ("probability_up", "probability_down", "probability_flat",
                  "median_return_pct", "mean_return_pct"):
            self.assertIsNone(d[k], k)
        self.assertEqual(d["quantiles"], {})
        self.assertEqual(d["skill_score"], -0.3)

    def test_non_abstain_to_dict_keeps_probabilities(self):
        fd = ForecastDistribution(
            horizon="1M", horizon_days=21, direction="bullish",
            probability_up=0.6, probability_down=0.3, probability_flat=0.1,
            quantiles={"p05": -3.0, "p95": 5.0}, abstain=False,
        )
        d = fd.to_dict()
        self.assertAlmostEqual(d["probability_up"], 0.6)
        self.assertIn("p95", d["quantiles"])

    def test_empty_series_warning_says_empty_not_nonpositive(self):
        from stock_researcher.research_case_forecasting import CaseBasedForecastEngine
        eng = CaseBasedForecastEngine()
        out = eng.forecast_multi([], dates=[], symbol="600519", asset_type="stock")
        for f in out:
            for w in f.to_dict().get("warnings", []):
                self.assertNotIn("含非正价格", w)


class TestInsufficientHonesty(unittest.TestCase):
    def test_offline_analyze_insufficient_no_fake_cutoff_or_neutral_score(self):
        code, out = _run_cli(["analyze", "--symbol", "600519", "--offline", "--format", "markdown"])
        self.assertEqual(code, 5, out)
        self.assertIn("数据不足", out)
        self.assertIn("暂不判断", out)
        self.assertNotIn("综合评分 +0.0/100，方向中性", out)

    def test_data_cutoff_never_uses_collected_at(self):
        from stock_researcher.research_data import LiveDataProvider
        prov = LiveDataProvider(use_network=False)
        ds = prov.collect("600519", asset_type="stock", market="cn")
        self.assertNotEqual(ds.extras.get("data_cutoff"), ds.collected_at)
        self.assertEqual(ds.extras.get("data_cutoff"), "")


class TestBatchPortfolioInsufficient(unittest.TestCase):
    def test_batch_insufficient_excluded_from_ok_and_gate(self):
        from stock_researcher.research_hub import ResearchHub
        from stock_researcher.research_data import LiveDataProvider
        hub = ResearchHub(provider=LiveDataProvider(use_network=False))
        res = BatchResearcher(hub=hub, max_workers=2).run(["600519", "000001"])
        self.assertEqual(len(res.ok_rows), 0)
        self.assertEqual(res.summary["insufficient"], 2)
        self.assertFalse(res.gate_passed)
        for r in res.rows:
            self.assertEqual(r.status, "insufficient")
            self.assertIsNone(r.probability_up_1m)
            self.assertIsNone(r.score)

    def test_batch_and_portfolio_cli_offline_exit_codes(self):
        c1, o1 = _run_cli(["batch", "--symbols", "600519,INVALIDXYZ", "--offline", "--format", "json"])
        self.assertIn(c1, (3, 4), o1)
        d1 = json.loads(o1)
        self.assertIn(d1["status"], ("insufficient", "partial", "quality_gate_failed", "error"))

        c2, o2 = _run_cli(["portfolio", "--symbols", "hk:00700,600519", "--offline", "--format", "json"])
        self.assertIn(c2, (3, 4), o2)
        d2 = json.loads(o2)
        codes = [r["code"] for r in d2["rows"]]
        self.assertIn("hk:00700", codes)

    def test_both_without_out_emits_single_json_envelope(self):
        code, out = _run_cli(["analyze", "--symbol", "600519", "--offline", "--format", "both"])
        self.assertEqual(code, 5)
        env = json.loads(out)
        self.assertIn("markdown", env)
        self.assertIn("report", env)
        self.assertIn("数据不足", env["markdown"])

        code2, out2 = _run_cli(["batch", "--symbols", "600519", "--offline", "--format", "both"])
        env2 = json.loads(out2)
        self.assertIn("markdown", env2)
        self.assertIn("data", env2)
        self.assertNotEqual(code2, 0)


class TestHoldingsParsing(unittest.TestCase):
    def test_market_colon_not_parsed_as_weight(self):
        hs = parse_holdings("hk:00700,600519")
        self.assertEqual([(h.code, h.weight) for h in hs],
                         [("hk:00700", 0.0), ("600519", 0.0)])
        hs2 = parse_holdings("hk:00700:0.3,sh:600519:0.7")
        self.assertEqual([(h.code, h.weight) for h in hs2],
                         [("hk:00700", 0.3), ("sh:600519", 0.7)])

    def test_partial_and_negative_weights_rejected(self):
        with self.assertRaises(ValueError):
            parse_holdings("600519:0.5,AAPL")
        with self.assertRaises(ValueError):
            parse_holdings("600519:-0.5")

    def test_holdings_from_file_csv(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "h.csv"
            p.write_text("code,weight\n600519,0.6\nhk:00700,0.4\n", encoding="utf-8")
            hs = holdings_from_file(p)
            self.assertEqual([(h.code, h.weight) for h in hs],
                             [("600519", 0.6), ("hk:00700", 0.4)])
            code, out = _run_cli(["portfolio", "--file", str(p), "--offline", "--format", "json"])
            self.assertIn(code, (3, 4), out)


    def test_portfolio_run_accepts_holding_objects_from_file(self):
        class DummyHub:
            def analyze(self, symbol, **kw):
                class R:
                    def to_dict(self):
                        return {"symbol": symbol, "name": "N", "asset_analysis": {"price": 10.0},
                                "data_quality": {"status": "actual", "score": 0.9},
                                "score": 15.0, "direction": "bullish", "confidence": 0.6,
                                "evidence": []}
                return R()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "h.csv"
            p.write_text("代码,权重\n600519,0.6\nhk:00700,0.4\n", encoding="utf-8")
            hs = holdings_from_file(p)
            res = PortfolioResearcher(hub=DummyHub()).run(hs)
            self.assertEqual([r.code for r in res.rows], ["600519", "hk:00700"])
            self.assertAlmostEqual(res.weights["600519"], 0.6)
            self.assertEqual(set(res.weights.keys()), {"600519", "hk:00700"})
            self.assertEqual(res.summary["insufficient"], 0)


class TestMappingMergeAndFileGate(unittest.TestCase):
    def _write_csv(self, path, n=300):
        lines = ["日期,收盘价,成交量"]
        for i in range(n):
            day = (i % 28) + 1
            month = (i // 28) % 12 + 1
            year = 2024 + (i // 336)
            lines.append(f"{year:04d}-{month:02d}-{day:02d},{100 + i * 0.1:.2f},100000")
        Path(path).write_text("\n".join(lines), encoding="utf-8")

    def test_partial_mapping_preserves_date(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "px.csv"
            self._write_csv(p)
            ds = DatasetLoader.load(str(p))
            s = DatasetLoader.to_price_series(ds, "600519", asset_type="stock",
                                              market="cn", mapping={"close": "收盘价"})
            self.assertTrue(s.as_of, "as_of 不应因部分 mapping 丢失日期")
            self.assertGreater(len(s.closes), 100)

    def test_file_min_quality_and_both_envelope(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "px.csv"
            self._write_csv(p, n=300)
            code, out = _run_cli(["file", "--path", str(p), "--symbol", "600519",
                                  "--format", "both", "--min-quality", "actual"])
            env = json.loads(out)
            self.assertIn("markdown", env)
            self.assertIn("report", env)
            if env["report"]["data_quality"]["status"] != "actual":
                self.assertEqual(code, 5)


class TestStockPredictKlineMissing(unittest.TestCase):
    def test_missing_kline_marks_signal_insufficient(self):
        q = {"name": "测试股", "price": 10.0, "chg_pct": 0.0, "open": 10.0,
             "high": 10.0, "low": 10.0, "vol": 1000, "amount": 10000,
             "pe": 12.0, "turnover": 1.0, "currency": "CNY"}
        with patch("stock_predict.fetch_quote_kline", return_value=(q, [])):
            r = stock_predict.predict("600519", silent=True)
        self.assertTrue(r["kline_missing"])
        self.assertEqual(r["signal"], "数据不足")
        self.assertIn("K线历史缺失", r["summary"])



class TestGlobalMarketAndPolish(unittest.TestCase):
    def _make_bars(self, n=40, gap_at=None, start_year=2026):
        from datetime import date, timedelta
        rows = []
        d = date(start_year, 1, 2)
        for i in range(n):
            if gap_at is not None and i == gap_at:
                d = d + timedelta(days=90)
            elif i > 0:
                d = d + timedelta(days=1)
            px = round(100.0 + i * 0.5, 2)
            rows.append([d.isoformat(), str(px), str(px + 0.2), str(px + 1.0), str(px - 1.0), "1000"])
        return rows

    def test_infer_market_suffix_and_cn_prefix(self):
        from stock_researcher.research_data import infer_market
        self.assertEqual(infer_market("cn:600519")[:2], ("cn", "600519"))
        self.assertEqual(infer_market("00700.HK")[:2], ("hk", "00700"))
        self.assertEqual(infer_market("AAPL.US")[:2], ("us", "AAPL"))
        self.assertEqual(infer_market("AAPL.OQ")[:2], ("us", "AAPL"))
        self.assertEqual(infer_market("IBM.N")[:2], ("us", "IBM"))

    def test_tencent_helpers_and_gap_rejection(self):
        from stock_researcher.research_data import (
            _tencent_hk_code, _us_base_ticker, _series_from_tc_rows,
        )
        self.assertEqual(_tencent_hk_code("700"), "hk00700")
        self.assertEqual(_tencent_hk_code("00700.HK"), "hk00700")
        self.assertEqual(_tencent_hk_code("HSI"), "hkHSI")
        self.assertEqual(_us_base_ticker("AAPL.OQ"), "AAPL")
        self.assertEqual(_us_base_ticker("IBM.NYSE"), "IBM")
        good = _series_from_tc_rows(self._make_bars(40), "hk:00700", "stock", "hk", 30, "tencent_kline")
        self.assertIsNotNone(good)
        self.assertEqual(len(good.closes), 30)
        self.assertEqual(good.quality, "actual")
        self.assertEqual(good.source, "tencent_kline")
        gapped = _series_from_tc_rows(self._make_bars(30, gap_at=15), "us:AAPL", "stock", "us", 30, "tencent_kline")
        self.assertIsNone(gapped)
        tiny = _series_from_tc_rows(self._make_bars(5), "us:AAPL", "stock", "us", 30, "tencent_kline")
        self.assertIsNone(tiny)

    def test_tencent_global_quote_and_history_mocked(self):
        from stock_researcher.research_data import LiveDataProvider
        from datetime import datetime, timedelta
        from stock_researcher.research_contracts import CN_TZ
        # 观测时间相对当前生成，避免固定日期随真实时间推移超过 3 天时效门槛变成时间炸弹
        now_cn = datetime.now(CN_TZ)
        hk_ts = (now_cn - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        us_ts = (now_cn - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        f_hk = [""] * 50
        f_hk[1], f_hk[2], f_hk[3], f_hk[4], f_hk[5], f_hk[6] = "腾讯控股", "00700", "359.0", "360.6", "356.8", "10000"
        f_hk[30], f_hk[31], f_hk[32], f_hk[33], f_hk[34] = hk_ts, "-1.6", "-0.44", "361.6", "355.8"
        f_hk[37], f_hk[39] = "3590000", "13.1"
        hk_body = (f'v_hk00700="{"~".join(f_hk)}";').encode("gb18030")

        f_us = [""] * 50
        f_us[1], f_us[2], f_us[3], f_us[4], f_us[5], f_us[6] = "苹果", "AAPL.OQ", "345.67", "344.0", "344.5", "20000"
        f_us[30], f_us[31], f_us[32], f_us[33], f_us[34] = us_ts, "1.67", "0.49", "346.5", "343.2"
        f_us[37], f_us[38], f_us[39] = "6900000", "0.5", "38.5"
        us_body = (f'v_usAAPL="{"~".join(f_us)}";').encode("gb18030")

        bars = self._make_bars(40)
        seen_urls = []
        def fake_get(url, headers=None, timeout=8, budget=10):
            seen_urls.append(url)
            if "qt.gtimg.cn/q=hk00700" in url:
                return hk_body
            if "qt.gtimg.cn/q=usAAPL" in url:
                return us_body
            if "param=usAAPL.OQ," in url:
                return json.dumps({"data": {"usAAPL.OQ": {"qfqday": bars}}}).encode("utf-8")
            if "US_MinKService" in url:
                arr = [{"d": r[0], "o": r[1], "c": r[2], "h": r[3], "l": r[4], "v": r[5]} for r in bars]
                return (f"var aapl=({json.dumps(arr)})").encode("utf-8")
            raise RuntimeError(f"unexpected url: {url}")

        prov = LiveDataProvider(use_network=True)
        with patch("stock_researcher.research_data._http_get", side_effect=fake_get):
            qh = prov._tencent_global_quote("00700", "stock", "hk")
            self.assertIsNotNone(qh)
            self.assertEqual(qh.source, "tencent_quote")
            self.assertEqual(qh.raw["currency"], "HKD")
            self.assertEqual(qh.timestamp, hk_ts.replace(" ", "T"))
            hs = prov._tencent_global_history("AAPL", "stock", "us", 30)
            self.assertIsNotNone(hs)
            self.assertEqual(len(hs.closes), 30)
            self.assertTrue(any("param=usAAPL.OQ," in u for u in seen_urls))
            hs_sina = prov._sina_us_history("AAPL", "stock", "us", 25)
            self.assertIsNotNone(hs_sina)
            self.assertEqual(hs_sina.source, "sina_us_kline")
            self.assertEqual(len(hs_sina.closes), 25)
        off = LiveDataProvider(use_network=False)
        self.assertIsNone(off._tencent_global_quote("00700", "stock", "hk"))
        self.assertIsNone(off._tencent_global_history("AAPL", "stock", "us", 30))

    def test_stock_predict_kline_bars_ok_and_hk_na_turnover(self):
        from datetime import date, timedelta
        good = []
        d = date(2026, 1, 2)
        for i in range(25):
            good.append({"date": (d + timedelta(days=i)).isoformat(),
                         "open": 10.0, "close": 10.5, "high": 11.0, "low": 9.5, "vol": 100})
        self.assertTrue(stock_predict._kline_bars_ok(good))
        self.assertFalse(stock_predict._kline_bars_ok(good[:10]))
        gapped = list(good)
        gapped[-1] = dict(gapped[-1], date=(d + timedelta(days=100)).isoformat())
        self.assertFalse(stock_predict._kline_bars_ok(gapped))
        # HK pp shows N/A for missing turnover rather than 0.0%
        q = {"name": "腾讯控股", "price": 359.0, "chg_pct": -0.44, "open": 356.8,
             "high": 361.6, "low": 355.8, "vol": 1000, "amount": 359000,
             "pe": 13.1, "turnover": None, "currency": "HKD"}
        with patch("stock_predict.fetch_quote_kline", return_value=(q, good)):
            r = stock_predict.predict("hk:00700", silent=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            stock_predict.pp(r)
        out = buf.getvalue()
        self.assertIn("换手:N/A", out)
        self.assertNotIn("换手:0.0%", out)

    def test_stock_predict_us_kline_sina_fallback(self):
        from datetime import date, timedelta
        d = date(2026, 1, 2)
        good = [{"date": (d + timedelta(days=i)).isoformat(),
                 "open": 200.0, "close": 201.0, "high": 202.0, "low": 199.0, "vol": 1000}
                for i in range(25)]
        with patch("stock_predict.fetch_quote", return_value={"tc_symbol": "usAAPL.OQ"}), \
             patch("stock_predict._fetch_tc_kline_raw", return_value=good[:2]), \
             patch("stock_predict._fetch_sina_us_kline", return_value=good) as mock_sina:
            bars = stock_predict.fetch_kline("us:AAPL", days=25, silent=True)
        self.assertEqual(len(bars), 25)
        mock_sina.assert_called_once()

    def test_data_news_filters_unrelated_code_matches(self):
        from stock_researcher import data_news
        payload = {"result": {"cmsArticle": [
            {"title": "娃哈哈停产风波：人数骤降99%", "content": "unrelated", "time": "2026-12-01"},
            {"title": "ZZZZ99 发布公告", "content": "matched code", "time": "2026-12-02"},
        ]}}
        raw = f"jQuery({json.dumps(payload, ensure_ascii=False)})"
        with patch.object(data_news, "HAS_CRAWL_UTILS", True), \
             patch.object(data_news, "safe_request", return_value=raw, create=True):
            items = data_news.NewsData().fetch_stock_news("ZZZZ99", limit=10)
        self.assertEqual(len(items), 1)
        self.assertIn("ZZZZ99", items[0]["title"])

    def test_analyze_cli_insufficient_status_not_ok(self):
        code, out = _run_cli(["analyze", "--symbol", "600519", "--offline", "--format", "both"])
        self.assertEqual(code, 5)
        env = json.loads(out)
        self.assertEqual(env["status"], "insufficient")
        self.assertFalse(env["quality_gate"]["passed"])
        code2, out2 = _run_cli(["analyze", "--symbol", "600519", "--offline",
                                "--min-quality", "derived", "--format", "both"])
        self.assertEqual(code2, 5)
        self.assertEqual(json.loads(out2)["status"], "quality_gate_failed")

    def test_quote_only_history_never_uses_now_iso(self):
        from stock_researcher.research_data import LiveDataProvider
        from stock_researcher.research_contracts import MarketQuote
        q = MarketQuote(symbol="600519", asset_type="stock", market="cn",
                        price=1500.0, timestamp="", source="mock", quality="actual")
        ds = LiveDataProvider(use_network=False).collect("600519", overrides={"quote": q})
        self.assertEqual(ds.history.as_of, "")
        self.assertEqual(ds.extras["data_cutoff"], "")

    def test_cases_cli_accepts_partial_mapping(self):
        import math
        from datetime import date, timedelta
        from stock_researcher.research_case_forecasting import CaseLibrary
        from stock_researcher.research_contracts import PriceSeries
        with tempfile.TemporaryDirectory() as td:
            lib = CaseLibrary()
            base_d = date(2024, 1, 2)
            for k in range(3):
                closes = [round(100 + 0.1 * i + 2 * math.sin(i / (5 + k)), 2) for i in range(160)]
                dates = [(base_d + timedelta(days=i)).isoformat() for i in range(160)]
                ps = PriceSeries(symbol=f"C{k}", asset_type="stock", market="cn",
                                 dates=dates, closes=closes, volumes=[1000.0] * 160, source="fixture")
                lib.add_series(ps, regime="range", case_id=f"c{k}")
            lib_path = Path(td) / "lib.json"
            lib.save(lib_path)
            csv_path = Path(td) / "q.csv"
            rows = ["日期,收盘价,成交量"] + [
                f"{(base_d + timedelta(days=i)).isoformat()},{105 + 0.2 * i:.2f},1000" for i in range(80)
            ]
            csv_path.write_text("\n".join(rows), encoding="utf-8")
            code, out = _run_cli(["cases", "--library", str(lib_path), "--path", str(csv_path),
                                  "--mapping", '{"close":"收盘价"}', "--format", "json"])
            self.assertEqual(code, 0, out)
            d = json.loads(out)
            self.assertEqual(d["case_count"], 3)
            self.assertEqual(len(d["forecasts"]), 5)

if __name__ == "__main__":
    unittest.main()