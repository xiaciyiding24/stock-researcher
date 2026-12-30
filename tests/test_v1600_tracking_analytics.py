# -*- coding: utf-8 -*-
"""v16 跟踪闭环与用户分析：离线、确定性、仅标准库/pytest。"""
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from stock_researcher.tracker_portfolio import PortfolioTracker
from stock_researcher.tracker_monitor import StockMonitor
from stock_researcher.tracker_alerts import AlertSystem
from stock_researcher.evolution_prediction_tracker import PredictionTracker, PredictionRecord
from stock_researcher.advisor_user_profile import (
    UserProfile, UserBehaviorTracker, load_profile, profile_path, save_profile,
)
from stock_researcher.advisor_portfolio_analyzer import PortfolioAnalyzer


def _jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_portfolio_values_persist_and_snapshot_appends(tmp_path):
    tracker = PortfolioTracker(str(tmp_path))
    tracker.add_stock("600519", "示例", cost=100, shares=10)
    assert tracker.update_stock_price("600519", 120, 2) is True
    summary = tracker.get_tracking_summary()
    assert summary["total_cost"] == 1000
    assert summary["total_value"] == 1200
    assert summary["profit_loss"] == 200
    assert summary["profit_loss_pct"] == 20
    assert summary["stocks"][0]["value"] == 1200
    reloaded = PortfolioTracker(str(tmp_path))
    assert reloaded.get_tracked_stocks()[0]["last_price"] == 120
    assert reloaded.update_stock_price("999999", 1) is False
    tracker.save_snapshot("600519", {"step": 1})
    tracker.save_snapshot("600519", {"step": 2})
    files = list((tmp_path / "tracking_history").glob("600519_*.json"))
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert [row["analysis"]["step"] for row in saved] == [1, 2]


def test_monitor_persists_prices_and_production_snapshots(tmp_path):
    tracker = PortfolioTracker(str(tmp_path))
    tracker.add_stock("600519", cost=10, shares=2)

    class Market:
        def fetch_realtime(self, codes):
            return {"600519": {"price": 12, "change_pct": 20}}

        def fetch_history(self, code, days):
            return {"closes": [10 + i for i in range(60)]}

    monitor = StockMonitor(str(tmp_path), market=Market(), request_interval=0)
    result = monitor.daily_check()
    assert result["checked"] == 1
    assert result["alerts"]
    assert PortfolioTracker(str(tmp_path)).get_tracked_stocks()[0]["last_price"] == 12
    snapshot = json.loads(next((tmp_path / "tracking_history").glob("*.json")).read_text(encoding="utf-8"))
    assert snapshot[0]["analysis"]["price"] == 12
    assert "technical" in snapshot[0]["analysis"]


def test_alerts_stable_deduplicated_and_processed_compatible(tmp_path):
    alerts = AlertSystem(str(tmp_path))
    first = alerts.create_alert("600519", "示例", "stop_loss", "消息", 9, 10)
    second = alerts.create_alert("600519", "示例", "stop_loss", "新消息", 8, 10)
    assert first["id"] == second["id"]
    assert len(alerts.alerts) == 1
    assert alerts.mark_processed(first["legacy_id"]) is True
    assert alerts.get_unprocessed_alerts() == []
    reloaded = AlertSystem(str(tmp_path))
    assert reloaded.create_alert("600519", "示例", "stop_loss", "消息", 8, 10)["processed"] is True
    assert reloaded.mark_processed(first["id"]) is True


def test_portfolio_alert_dedup_and_unprocessed(tmp_path):
    tracker = PortfolioTracker(str(tmp_path))
    tracker.add_stock("600519", cost=100, stop_loss=95)
    first = tracker.check_alerts("600519", 90)
    second = tracker.check_alerts("600519", 91)
    assert len(first) == 2
    assert second == []
    assert first[0]["id"] == tracker.get_all_alerts()[0]["id"]
    tracker.get_tracked_stocks()[0]["alerts_triggered"][0]["processed"] = True
    assert len(tracker.get_all_alerts()) == 1


def test_prediction_new_record_captures_baseline_and_target(tmp_path, monkeypatch):
    dates = ["2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"]

    class Market:
        def fetch_history(self, code, days):
            return {"dates": dates, "closes": [100, 101, 102, 103]}

    monkeypatch.setattr("stock_researcher.data_market.MarketData", Market)
    tracker = PredictionTracker(str(tmp_path))
    record = tracker.new_record("stock", "600519", "1d", "m", "看多", 2, .8,
                                as_of="2026-12-21")
    assert record.baseline_price == 101
    assert record.as_of == "2026-12-21"
    assert record.target_date == "2026-12-22"
    assert record.horizon_days == 1
    stored = _jsonl(tmp_path / "predictions.jsonl")[0]
    assert stored["baseline_price"] == 101


def test_prediction_resolves_real_dates_not_recent_window(tmp_path, monkeypatch):
    dates = ["2026-01-02", "2026-01-05", "2026-02-02"]
    closes = [100, 110, 90]

    class Market:
        def fetch_history(self, code, days):
            return {"dates": dates, "closes": closes}

    monkeypatch.setattr("stock_researcher.data_market.MarketData", Market)
    path = tmp_path / "predictions.jsonl"
    old = PredictionRecord("legacy", "stock", "600519", "1d", "m", "看多",
                           10, .8, "2026-01-02 09:00:00")
    path.write_text(json.dumps(old.__dict__, ensure_ascii=False) + "\n", encoding="utf-8")
    tracker = PredictionTracker(str(tmp_path))
    assert tracker.resolve_pending() == 1
    stored = _jsonl(path)[0]
    # 基准是 1/2 收盘 100，1/5 是明确的下一个交易日，不是最新 90。
    assert stored["actual_pct"] == 10
    assert stored["as_of"] == "2026-01-02"
    assert stored["target_date"] == "2026-01-05"
    assert stored["direction_match"] is True


def test_prediction_explicit_target_and_trading_offset(tmp_path, monkeypatch):
    dates = ["2026-01-02", "2026-01-05", "2026-01-06"]
    closes = [100, 120, 90]

    class Market:
        def fetch_history(self, code, days):
            return {"dates": dates, "closes": closes}

    monkeypatch.setattr("stock_researcher.data_market.MarketData", Market)
    path = tmp_path / "predictions.jsonl"
    record = PredictionRecord("p", "stock", "600519", "5d", "m", "看空",
                              -5, .7, "2026-01-02 09:00:00",
                              as_of="2026-01-02", target_date="2026-01-06",
                              baseline_price=100)
    path.write_text(json.dumps(record.__dict__) + "\n", encoding="utf-8")
    assert PredictionTracker(str(tmp_path)).resolve_pending() == 1
    assert _jsonl(path)[0]["actual_pct"] == -10

    class OffsetTracker(PredictionTracker):
        def _fetch_actual(self, code, pred_date, days, **kwargs):
            return self._fetch_actual_dates(code, pred_date, days, **kwargs)

        def _fetch_actual_dates(self, code, pred_date, days, **kwargs):
            return super()._fetch_actual(code, pred_date, days, **kwargs)

    offset = PredictionRecord("q", "stock", "600519", "1d", "m", "看空",
                              -5, .7, "2026-01-02 09:00:00",
                              anchor_date="2026-01-05", trading_offset=1,
                              baseline_price=120)
    path.write_text(json.dumps(offset.__dict__) + "\n", encoding="utf-8")
    assert PredictionTracker(str(tmp_path)).resolve_pending() == 1
    assert _jsonl(path)[0]["actual_pct"] == -25


def test_prediction_missing_dates_or_target_does_not_guess(tmp_path, monkeypatch):
    class Market:
        def fetch_history(self, code, days):
            return {"dates": [], "closes": [100, 110]}

    monkeypatch.setattr("stock_researcher.data_market.MarketData", Market)
    path = tmp_path / "predictions.jsonl"
    record = PredictionRecord("p", "stock", "600519", "1d", "m", "看多",
                              1, .8, "2026-01-02 09:00:00")
    path.write_text(json.dumps(record.__dict__) + "\n", encoding="utf-8")
    assert PredictionTracker(str(tmp_path)).resolve_pending() == 0
    assert _jsonl(path)[0]["status"] == "pending"


def test_prediction_metrics_and_calibration(tmp_path, monkeypatch):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    class Market:
        def fetch_history(self, code, days):
            return {"dates": ["2026-12-21", "2026-12-22"], "closes": [100, 103]}

    monkeypatch.setattr("stock_researcher.data_market.MarketData", Market)
    tracker = PredictionTracker(str(tmp_path))
    tracker.new_record("stock", "600519", "1d", "model_a", "看多", 1, .8,
                       as_of="2026-12-21", target_date="2026-12-22", baseline_price=100)
    # 显式到期日未来时不结算；直接写入已结算旧格式样本测试指标。
    path = tmp_path / "predictions.jsonl"
    rows = _jsonl(path)
    rows[0].update(status="resolved", actual_pct=3, hit=True,
                   direction_match=True, magnitude_error_pct=2, brier_score=.04)
    rows.append({"pred_id": "b", "target_type": "stock", "code": "x", "horizon": "1d",
                 "source_model": "model_a", "predicted_direction": "看空",
                 "predicted_pct": -2, "confidence": .6, "timestamp": now,
                 "status": "resolved", "actual_pct": 3, "hit": False,
                 "direction_match": False, "magnitude_error_pct": 5, "brier_score": .36})
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    report = tracker.accuracy_report(window_days=365)
    assert report["magnitude_mae_pct"] == 3.5
    assert report["direction_accuracy_pct"] == 50
    assert report["brier_score"] == .2
    assert report["calibration"]["0.6-0.8"]["count"] == 1
    assert report["calibration"]["0.8-1.0"]["count"] == 1
    assert report["calibration"]["0.8-1.0"]["mean_confidence"] == .8
    assert report["by_horizon"] == {"1d": 50}
    json.dumps(report)


def test_prediction_atomic_lock_supports_concurrent_loggers(tmp_path):
    def write(index):
        record = PredictionRecord(str(index), "stock", "600519", "1d", "m",
                                  "看多", 1, .8, "2026-12-23 00:00:00")
        PredictionTracker(str(tmp_path)).log(record)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write, range(12)))
    assert len(_jsonl(tmp_path / "predictions.jsonl")) == 12
    assert not (tmp_path / "predictions.jsonl.tmp").exists()


def test_client_id_validation_and_profile_event_separation(tmp_path, monkeypatch):
    import stock_researcher.advisor_user_profile as profile_module
    monkeypatch.setattr(profile_module, "DATA_DIR", tmp_path)
    for bad in ("../escape", "a/b", "a\\b", "", "..", "/tmp/x"):
        with pytest.raises(ValueError):
            profile_path(bad)
    assert save_profile(UserProfile(client_id="../escape")) is False
    profile = UserProfile(client_id="client_1", risk_preference="保守")
    assert save_profile(profile)
    before = profile_path("client_1").read_bytes()
    behavior = UserBehaviorTracker(tmp_path)
    event = behavior.record_event("client_1", "query", {"code": "600519"})
    behavior.record_event("client_1", "alert_handled", {"response_seconds": 10})
    behavior.record_event("client_1", "portfolio_adjustment", {"amount": -100})
    assert profile_path("client_1").read_bytes() == before
    assert load_profile("client_1").risk_preference == "保守"
    latest = datetime.strptime(event["timestamp"], "%Y-%m-%d %H:%M:%S")
    metrics = behavior.get_behavior_metrics("client_1", now=latest + timedelta(seconds=1))
    assert metrics["total_events"] == 3
    assert metrics["event_counts"]["query"] == 1
    assert metrics["alert_handling"]["average_response_seconds"] == 10
    assert metrics["portfolio_adjustments"] == {"count": 1, "absolute_amount": 100}
    json.dumps(metrics)
    with pytest.raises(ValueError):
        behavior.record_event("../x", "query")


def test_analyzer_real_risk_metrics_behavior_and_serialization(tmp_path):
    client = tmp_path / "client_1"
    client.mkdir()
    (client / "holdings.json").write_text(json.dumps([
        {"code": "600519", "type": "stock", "shares": 10, "price": 100},
        {"code": "bond", "type": "bond", "shares": 10, "price": 100},
    ]), encoding="utf-8")
    (client / "profile.json").write_text(json.dumps(UserProfile(client_id="client_1").to_dict()), encoding="utf-8")
    history = [{"timestamp": "2026-12-18", "total_value": 2000},
               {"timestamp": "2026-12-21", "total_value": 2200},
               {"timestamp": "2026-12-22", "total_value": 1980},
               {"timestamp": "2026-12-23", "total_value": 2178}]
    (client / "holdings_history.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in history), encoding="utf-8")
    behavior = UserBehaviorTracker(tmp_path)
    for _ in range(3):
        behavior.record_event("client_1", "portfolio_adjustment", {"amount": 100})
    snapshot = PortfolioAnalyzer(str(tmp_path)).analyze("client_1", benchmark_returns=[.01, -.02, .03])
    assert snapshot.total_value == 2000
    assert snapshot.concentration["hhi"] == 5000
    assert snapshot.risk_metrics["observations"] == 4
    assert snapshot.risk_metrics["max_drawdown_pct"] == -10
    assert snapshot.risk_metrics["beta"] is not None
    assert snapshot.risk_metrics["annualized_volatility_pct"] > 0
    assert any("频繁" in insight for insight in snapshot.insights)
    assert any("集中" in insight for insight in snapshot.insights)
    json.dumps(snapshot.to_dict())


def test_analyzer_no_history_reports_unavailable_and_rejects_traversal(tmp_path):
    client = tmp_path / "client_1"
    client.mkdir()
    (client / "holdings.json").write_text(json.dumps([
        {"code": "600519", "shares": 10, "cost": 100},
    ]), encoding="utf-8")
    analyzer = PortfolioAnalyzer(str(tmp_path))
    snapshot = analyzer.analyze("client_1")
    assert snapshot.total_value == 1000
    assert snapshot.risk_metrics["annualized_volatility_pct"] is None
    assert snapshot.risk_metrics["beta"] is None
    assert analyzer.analyze("../client_1") is None


# ── v17.1 闭环诚实化回归 ──
def test_brier_aligns_with_event_threshold():
    rec = PredictionRecord(
        pred_id="t1", target_type="stock", code="600000", horizon="5d",
        source_model="case_knn_purged_v16", predicted_direction="bullish",
        predicted_pct=0.8, confidence=0.6, timestamp="2026-01-01 00:00:00",
        event_threshold=0.5,
    )
    # actual 0.3 < 阈值 0.5 → 方向事件未发生，Brier=(0.6-0)^2
    assert PredictionTracker._brier(rec, 0.3) == pytest.approx(0.36, abs=1e-6)
    # actual 0.8 > 阈值 0.5 → 事件发生，Brier=(0.6-1)^2
    assert PredictionTracker._brier(rec, 0.8) == pytest.approx(0.16, abs=1e-6)
    # 无阈值（旧记录）退回收益符号：actual 0.3>0 → 事件发生
    rec.event_threshold = None
    assert PredictionTracker._brier(rec, 0.3) == pytest.approx(0.16, abs=1e-6)


def test_resolved_pairs_filters_by_model(tmp_path):
    tr = PredictionTracker(file_path=str(tmp_path / "pred.jsonl"))
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = [("case_knn_purged_v16", True), ("rule_v1100", False), ("case_knn_purged_v16", False)]
    for i, (model, hit) in enumerate(rows):
        tr.log(PredictionRecord(
            pred_id=f"p{i}", target_type="stock", code="600000", horizon="5d",
            source_model=model, predicted_direction="bullish", predicted_pct=0.5,
            confidence=0.6, timestamp=now, status="resolved", hit=hit,
        ))
    assert len(tr.resolved_pairs(horizon="5d")) == 3
    assert len(tr.resolved_pairs(horizon="5d", model="case_knn")) == 2
    assert len(tr.resolved_pairs(horizon="5d", model="rule_v1100")) == 1


def test_runner_maps_model_reliability_to_fusion_dimensions():
    from stock_researcher.evolution_evolution_runner import EvolutionRunner
    from stock_researcher.fusion_multi_horizon_forecaster import DEFAULT_HORIZON_WEIGHTS
    prop = {"model_weights": {"case_knn_purged_v16": 0.7, "technical": 0.3}}
    out = EvolutionRunner._to_fusion_format(prop)
    defw = DEFAULT_HORIZON_WEIGHTS["1M"]
    neww = out["1M"]
    # 不再 no-op：高可靠模型映射的维度权重上升，低可靠的下降
    assert neww["quant_factor"] > defw["quant_factor"]
    assert neww["technical"] < defw["technical"]
    assert abs(sum(neww.values()) - 1.0) < 0.02


def test_runner_run_propose_does_not_raise_nameerror():
    # 回归：EvolutionRunner.__init__ 旧版漏导入 PredictionTracker，run() 从未可用（零生产调用方）。
    from stock_researcher.evolution_evolution_runner import EvolutionRunner
    out = EvolutionRunner().run("propose")
    assert isinstance(out, dict)
    assert "resolved_predictions" in out and "proposal" in out
    assert out["applied"] is False  # propose 只建议，不改权重
