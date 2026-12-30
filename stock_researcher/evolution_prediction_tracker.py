#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""预测追踪器：记录带基准价与交易日锚点的预测，并按真实日期结算。"""
from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from stock_researcher.tracker_portfolio import _locked

SKILL_DIR = Path(__file__).resolve().parents[1]
EVO_DIR = SKILL_DIR / "data" / "evolution"
EVO_DIR.mkdir(parents=True, exist_ok=True)

HORIZON_DAYS = {"1d": 1, "3d": 3, "5d": 5, "1M": 22,
                "3M": 63, "6M": 126, "1Q": 66}


def _parse_date(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value.replace(hour=0, minute=0, second=0, microsecond=0)
    if isinstance(value, str):
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(value[:19], fmt)
            except ValueError:
                pass
    return None


def _date_text(value) -> str:
    parsed = _parse_date(value)
    return parsed.strftime("%Y-%m-%d") if parsed else str(value or "")


@dataclass
class PredictionRecord:
    pred_id: str
    target_type: str
    code: str
    horizon: str
    source_model: str
    predicted_direction: str
    predicted_pct: float
    confidence: float
    timestamp: str
    status: str = "pending"
    actual_pct: Optional[float] = None
    hit: Optional[bool] = None
    direction_match: Optional[bool] = None
    resolved_at: Optional[str] = None
    # 新字段均有缺省值，旧 JSONL / 九参数构造保持兼容。
    baseline_price: Optional[float] = None
    as_of: Optional[str] = None
    target_date: Optional[str] = None
    horizon_days: Optional[int] = None
    anchor_date: Optional[str] = None
    trading_offset: Optional[int] = None
    magnitude_error_pct: Optional[float] = None
    brier_score: Optional[float] = None
    event_threshold: Optional[float] = None


class PredictionTracker:
    def __init__(self, data_dir: str = None, file_path: str = None):
        self._file = (Path(file_path) if file_path else
                      (Path(data_dir) if data_dir else EVO_DIR) / "predictions.jsonl")
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def log(self, record: PredictionRecord) -> bool:
        with self._lock, _locked(self._file.with_suffix(".lock")):
            records = self._read_all()
            if any(r.pred_id == record.pred_id for r in records):
                return False
            # JSONL 单条追加 + fsync；崩溃残留的半行由读取端忽略。
            with open(self._file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record.__dict__, ensure_ascii=False,
                                   default=str) + "\n")
                f.flush()
                os.fsync(f.fileno())
            return True

    def new_record(
        self, target_type: str, code: str, horizon: str,
        source_model: str, direction: str, predicted_pct: float,
        confidence: float, baseline_price: float = None,
        as_of: str = None, target_date: str = None,
        anchor_date: str = None, trading_offset: int = None,
    ) -> PredictionRecord:
        now = datetime.now()
        record_date = _date_text(as_of or now)
        days = HORIZON_DAYS.get(horizon, 5)
        if baseline_price is None or target_date is None:
            context = self._capture_context(code, record_date, days)
            if baseline_price is None:
                baseline_price = context.get("baseline_price")
            record_date = context.get("as_of") or record_date
            target_date = target_date or context.get("target_date")
        r = PredictionRecord(
            pred_id=str(uuid.uuid4())[:12], target_type=target_type,
            code=str(code), horizon=horizon, source_model=source_model,
            predicted_direction=direction, predicted_pct=predicted_pct,
            confidence=confidence, timestamp=now.strftime("%Y-%m-%d %H:%M:%S"),
            baseline_price=baseline_price, as_of=record_date,
            target_date=target_date, horizon_days=days,
            anchor_date=anchor_date, trading_offset=trading_offset,
        )
        self.log(r)
        return r

    def record_report(self, report) -> Dict:
        """把 ResearchReport 中未弃权的周期预测写入跟踪账本；不联网补上下文。"""
        recorded = []
        generated = str(getattr(report, "generated_at", "") or "")
        try:
            generated = datetime.fromisoformat(generated).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        asset = getattr(report, "asset_analysis", None)
        baseline = getattr(asset, "price", None)
        as_of = getattr(report, "data_cutoff", "") or getattr(report, "as_of", "")
        for forecast in getattr(report, "forecasts", []):
            if getattr(forecast, "abstain", True):
                continue
            direction = getattr(forecast, "direction", "neutral")
            if direction == "bullish":
                probability = getattr(forecast, "probability_up", 0.5)
            elif direction == "bearish":
                probability = getattr(forecast, "probability_down", 0.5)
            else:
                probability = getattr(forecast, "probability_flat", 0.5)
            record = PredictionRecord(
                pred_id=str(uuid.uuid4())[:12], target_type=getattr(report, "asset_type", "stock"),
                code=str(getattr(report, "symbol", "")), horizon=getattr(forecast, "horizon", "1d"),
                source_model=str(getattr(forecast, "method", "research_report")),
                predicted_direction=direction, predicted_pct=float(getattr(forecast, "median_return_pct", 0.0)),
                confidence=float(probability), timestamp=generated,
                baseline_price=baseline, as_of=as_of,
                target_date=str(getattr(forecast, "target_date", "") or ""),
                horizon_days=int(getattr(forecast, "horizon_days", HORIZON_DAYS.get(getattr(forecast, "horizon", "1d"), 1))),
                event_threshold=float(getattr(forecast, "event_threshold", 0.0) or 0.0),
            )
            if self.log(record):
                recorded.append(record.pred_id)
        return {"status": "recorded", "recorded": len(recorded), "prediction_ids": recorded}

    def resolve_pending(self) -> int:
        """按 as_of/显式到期日及交易日锚点结算，绝不使用最近 N 日窗口。"""
        with self._lock, _locked(self._file.with_suffix(".lock")):
            records = self._read_all()
            now = datetime.now()
            resolved = 0
            for rec in records:
                if rec.status != "pending":
                    continue
                ts = _parse_date(rec.timestamp)
                if ts is None:
                    continue
                rec.as_of = rec.as_of or _date_text(ts)
                rec.horizon_days = rec.horizon_days or HORIZON_DAYS.get(rec.horizon, 5)
                explicit_target = _parse_date(rec.target_date)
                # 无显式目标日时，日历仅用于避免过早请求；真正定位依赖 K 线日期。
                if explicit_target is None:
                    estimated = ts + timedelta(days=rec.horizon_days)
                    if now < estimated:
                        continue
                elif explicit_target > now:
                    continue

                actual = self._resolve_actual(rec)
                if actual is None:
                    continue
                rec.actual_pct = round(actual, 3)
                rec.status = "resolved"
                rec.resolved_at = now.strftime("%Y-%m-%d %H:%M:%S")
                want_up = rec.predicted_direction in ("看多", "分歧偏多", "增持", "up", "bullish")
                want_down = rec.predicted_direction in ("看空", "分歧偏空", "减持", "down", "bearish")
                neutral = rec.predicted_direction in ("震荡", "中性", "分歧", "neutral", "flat")
                # 铁律：hit 须与模型方向事件阈值一致（probability_up=P(收益>阈值)），而非简单收益符号。
                thr = float(rec.event_threshold or 0.0)
                neutral_thr = thr if thr > 0 else 0.5
                if want_up:
                    rec.direction_match = actual > thr
                elif want_down:
                    rec.direction_match = actual < -thr
                elif neutral:
                    rec.direction_match = abs(actual) <= neutral_thr and abs(rec.predicted_pct) < 1
                else:
                    rec.direction_match = False
                rec.hit = rec.direction_match
                rec.magnitude_error_pct = round(abs(actual - rec.predicted_pct), 3)
                rec.brier_score = self._brier(rec, actual)
                resolved += 1
            if resolved:
                self._write_all(records)
            return resolved

    @staticmethod
    def _brier(record: PredictionRecord, actual: float) -> float:
        try:
            confidence = float(record.confidence)
        except (TypeError, ValueError):
            return 0.25
        if not 0 <= confidence <= 1:
            return 0.25
        direction = record.predicted_direction
        thr = float(record.event_threshold or 0.0)
        neutral_thr = thr if thr > 0 else 0.5
        if direction in ("看多", "分歧偏多", "增持", "up", "bullish"):
            probability, outcome = confidence, float(actual > thr)
        elif direction in ("看空", "分歧偏空", "减持", "down", "bearish"):
            probability, outcome = confidence, float(actual < -thr)
        else:
            probability = confidence
            outcome = float(abs(actual) <= neutral_thr and abs(record.predicted_pct) < 1)
        return round((probability - outcome) ** 2, 6)

    def _capture_context(self, code: str, as_of: str, days: int) -> Dict:
        try:
            from stock_researcher.data_market import MarketData
            kline = MarketData().fetch_history(code, days=max(days + 60, 180)) or {}
            dates = [_date_text(d) for d in kline.get("dates", [])]
            closes = kline.get("closes", [])
            index = next((i for i, d in enumerate(dates) if d >= as_of), None)
            if index is None or index >= len(closes):
                return {}
            baseline = float(closes[index])
            target_index = index + days
            return {
                "baseline_price": baseline, "as_of": dates[index],
                "target_date": dates[target_index] if target_index < len(dates) else None,
            }
        except Exception:
            return {}

    def _resolve_actual(self, record: PredictionRecord) -> Optional[float]:
        return self._fetch_actual(
            record.code, _parse_date(record.timestamp), record.horizon_days or 5,
            as_of=record.as_of, target_date=record.target_date,
            baseline_price=record.baseline_price, anchor_date=record.anchor_date,
            trading_offset=record.trading_offset, _record=record,
        )

    def _fetch_actual(self, code: str, pred_date: datetime, days: int,
                      as_of: str = None, target_date: str = None,
                      baseline_price: float = None, anchor_date: str = None,
                      trading_offset: int = None,
                      _record: PredictionRecord = None) -> Optional[float]:
        """按真实 K 线日期定位；缺日期或目标日未收盘时拒绝猜测。"""
        try:
            from stock_researcher.data_market import MarketData
            target = _parse_date(target_date)
            lookback = max(days + 90,
                           ((target - pred_date).days + 90) if target and pred_date else days + 90)
            kline = MarketData().fetch_history(code, days=max(lookback, 1)) or {}
            raw_dates = kline.get("dates", [])
            closes = kline.get("closes", [])
            if not raw_dates or len(raw_dates) != len(closes):
                return None
            dated = [(_parse_date(d), float(p)) for d, p in zip(raw_dates, closes)]
            dated = [(d, p) for d, p in dated if d is not None and p > 0]
            dated.sort(key=lambda item: item[0])
            if not dated:
                return None

            if target is not None:
                target_index = next((i for i, (d, _) in enumerate(dated)
                                     if d == target), None)
                if target_index is None:
                    return None
            else:
                anchor_text = _date_text(anchor_date or as_of or pred_date)
                anchor_index = next((i for i, (d, _) in enumerate(dated)
                                     if _date_text(d) >= anchor_text), None)
                if anchor_index is None:
                    return None
                offset = days if trading_offset is None else int(trading_offset)
                target_index = anchor_index + offset
                if target_index >= len(dated):
                    return None

            if _record is not None:
                _record.target_date = _date_text(dated[target_index][0])
            if baseline_price is not None:
                try:
                    baseline = float(baseline_price)
                except (TypeError, ValueError):
                    return None
                if baseline <= 0:
                    return None
            else:
                anchor_text = _date_text(anchor_date or as_of or pred_date)
                anchor_index = next((i for i, (d, _) in enumerate(dated)
                                     if _date_text(d) >= anchor_text and i <= target_index), None)
                if anchor_index is None:
                    return None
                baseline = dated[anchor_index][1]
            return (dated[target_index][1] - baseline) / baseline * 100
        except Exception:
            return None

    def resolved_pairs(self, horizon: str = None, window_days: int = 365,
                       limit: int = 1000, model: str = None) -> List[tuple]:
        """已解析 (confidence, hit) 序列，供概率校准使用；可按模型过滤避免混池。"""
        cutoff = datetime.now() - timedelta(days=window_days)
        pairs = []
        for r in self._read_all():
            if r.status != "resolved" or r.hit is None:
                continue
            if horizon and r.horizon != horizon:
                continue
            if model and model not in r.source_model:
                continue
            ts = _parse_date(r.timestamp)
            if ts is None or ts < cutoff:
                continue
            try:
                conf = float(r.confidence)
            except (TypeError, ValueError):
                continue
            if 0 <= conf <= 1:
                pairs.append((conf, bool(r.hit)))
        return pairs[-limit:]

    def accuracy_report(self, model: str = None, horizon: str = None,
                        window_days: int = 90) -> Dict:
        """旧命中率字段保持兼容，新增 MAE、方向准确率、Brier 与校准分桶。"""
        records = self._read_all()
        cutoff = datetime.now() - timedelta(days=window_days)
        filtered = []
        for r in records:
            if r.status != "resolved" or r.hit is None:
                continue
            ts = _parse_date(r.timestamp)
            if ts is None or ts < cutoff:
                continue
            if model and model not in r.source_model:
                continue
            if horizon and r.horizon != horizon:
                continue
            filtered.append(r)

        total = len(filtered)
        hits = sum(1 for r in filtered if r.hit)
        directions = [r.direction_match for r in filtered if r.direction_match is not None]
        errors = [abs(r.actual_pct - r.predicted_pct) for r in filtered
                  if isinstance(r.actual_pct, (int, float)) and
                  isinstance(r.predicted_pct, (int, float))]
        briers = [r.brier_score for r in filtered
                  if isinstance(r.brier_score, (int, float))]
        bins = {"0.0-0.6": [], "0.6-0.8": [], "0.8-1.0": []}
        for r in filtered:
            try:
                conf = float(r.confidence)
            except (TypeError, ValueError):
                continue
            if not 0 <= conf <= 1:
                continue
            key = "0.0-0.6" if conf < 0.6 else "0.6-0.8" if conf < 0.8 else "0.8-1.0"
            bins[key].append((conf, bool(r.hit)))
        calibration = {}
        for key, pairs in bins.items():
            calibration[key] = {
                "count": len(pairs),
                "mean_confidence": round(sum(p[0] for p in pairs) / len(pairs), 4) if pairs else None,
                "observed_hit_rate": round(sum(p[1] for p in pairs) / len(pairs), 4) if pairs else None,
                "brier_score": round(sum((p[0] - float(p[1])) ** 2 for p in pairs) / len(pairs), 4) if pairs else None,
            }

        def metrics(rows):
            n = len(rows)
            ds = [r.direction_match for r in rows if r.direction_match is not None]
            es = [abs(r.actual_pct - r.predicted_pct) for r in rows
                  if isinstance(r.actual_pct, (int, float)) and isinstance(r.predicted_pct, (int, float))]
            bs = [r.brier_score for r in rows if isinstance(r.brier_score, (int, float))]
            return {"total": n, "hits": sum(bool(r.hit) for r in rows),
                    "hit_rate_pct": round(sum(bool(r.hit) for r in rows) / n * 100, 1) if n else 0,
                    "direction_accuracy_pct": round(sum(ds) / len(ds) * 100, 1) if ds else None,
                    "magnitude_mae_pct": round(sum(es) / len(es), 3) if es else None,
                    "brier_score": round(sum(bs) / len(bs), 4) if bs else None}

        by_horizon = sorted({r.horizon for r in filtered})
        by_model = sorted({r.source_model for r in filtered})
        return {
            "window_days": window_days, "total_predictions": total,
            "hits": hits, "hit_rate_pct": round(hits / total * 100, 1) if total else 0,
            "direction_accuracy_pct": round(sum(directions) / len(directions) * 100, 1) if directions else None,
            "magnitude_mae_pct": round(sum(errors) / len(errors), 3) if errors else None,
            "brier_score": round(sum(briers) / len(briers), 4) if briers else None,
            "calibration": calibration,
            "by_horizon": {h: metrics([r for r in filtered if r.horizon == h])["hit_rate_pct"] for h in by_horizon},
            "by_model": {m: metrics([r for r in filtered if r.source_model == m])["hit_rate_pct"] for m in by_model},
            "metrics_by_horizon": {h: metrics([r for r in filtered if r.horizon == h]) for h in by_horizon},
            "metrics_by_model": {m: metrics([r for r in filtered if r.source_model == m]) for m in by_model},
        }

    def _read_all(self) -> List[PredictionRecord]:
        records = []
        if not self._file.exists():
            return records
        with open(self._file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    records.append(PredictionRecord(**data))
                except (ValueError, TypeError):
                    continue
        return records

    def _write_all(self, records: List[PredictionRecord]):
        tmp = self._file.with_name(self._file.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r.__dict__, ensure_ascii=False, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._file)
