# -*- coding: utf-8 -*-
"""v16 基于历史案例的多资产概率预测。

设计约束：
- 每个特征只使用决策时点及以前的数据；目标收益在决策时点之后才形成。
- 样本外验证使用扩展窗口，并剔除与验证原点目标窗口重叠的训练样本（purge），
  同时保留 embargo，降低相邻收益样本的自相关造成的虚高表现。
- 外部案例必须带可比较日期；无日期案例不参与跨资产匹配。
- 概率来自互斥事件的经验分布；区间为加权经验分位数，不用正态假设伪造精度。
- 验证不占优或稳定性不足时主动弃权。
"""
from __future__ import annotations

import json
import math
import os
import statistics
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from stock_researcher.asset_profiles import apply_asset_guardrails, normalize_asset_type
from stock_researcher.research_contracts import (
    CN_TZ, ForecastDistribution, PriceSeries, clamp, finite, parse_datetime, safe_float,
)

HORIZON_LABELS: Tuple[Tuple[str, int], ...] = (
    ("1d", 1), ("5d", 5), ("1M", 21), ("3M", 63), ("6M", 126),
)
FEATURE_NAMES = (
    "momentum_5d_pct", "momentum_20d_pct", "momentum_60d_pct",
    "volatility_20d_pct", "volatility_60d_pct", "ma20_gap_pct",
    "ma60_gap_pct", "ma20_ma60_gap_pct", "rsi14", "drawdown_60d_pct",
    "volume_ratio_5_20",
)


def _normalize_regime(regime: Any) -> str:
    """把多种体制词表归一到 {bull,bear,range,unknown}，供案例条件化使用。"""
    if not regime:
        return "unknown"
    r = str(regime).strip().lower()
    if r in ("unknown", "auto", ""):
        return "unknown"
    if "牛" in r or "bull" in r or "多头" in r or r in ("up", "uptrend"):
        return "bull"
    if "熊" in r or "bear" in r or "高波动" in r or "high" in r or "空头" in r or r in ("down", "downtrend"):
        return "bear"
    if "震荡" in r or "range" in r or "盘整" in r or "consolidat" in r or "sideway" in r:
        return "range"
    return "unknown"


def _detect_regime(values: Sequence[float], t: int) -> str:
    """仅用 values[0..t] 的点时体制判定（MA20/MA60 + 60日回撤），无前视泄漏。"""
    if t < 60 or t >= len(values):
        return "unknown"
    window = values[:t + 1]
    last = window[-1]
    if last <= 0:
        return "unknown"
    ma20 = sum(window[-20:]) / 20.0
    ma60 = sum(window[-60:]) / 60.0
    peak = max(window[-60:])
    drawdown = (last / peak - 1.0) if peak > 0 else 0.0
    gap = (ma20 / ma60 - 1.0) if ma60 > 0 else 0.0
    if gap > 0.02 and drawdown > -0.10:
        return "bull"
    if gap < -0.02 or drawdown < -0.15:
        return "bear"
    return "range"


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _stdev(values: Sequence[float]) -> float:
    return statistics.stdev(values) if len(values) >= 2 else 0.0


def _quantile(values: Sequence[float], weights: Sequence[float], q: float) -> Optional[float]:
    pairs = sorted((float(v), max(1e-12, float(w))) for v, w in zip(values, weights))
    if not pairs:
        return None
    target = sum(w for _, w in pairs) * clamp(q, 0.0, 100.0) / 100.0
    acc = 0.0
    for value, weight in pairs:
        acc += weight
        if acc >= target:
            return value
    return pairs[-1][0]


def _weighted_mean(values: Sequence[float], weights: Sequence[float]) -> float:
    total = sum(weights)
    return sum(v * w for v, w in zip(values, weights)) / total if total > 0 else 0.0


def _log_returns(values: Sequence[float]) -> List[float]:
    return [math.log(values[i] / values[i - 1]) for i in range(1, len(values))
            if values[i] > 0 and values[i - 1] > 0]


def _rsi(values: Sequence[float], window: int = 14) -> float:
    if len(values) < window + 1:
        return 50.0
    gains, losses = [], []
    for i in range(-window, 0):
        delta = values[i] - values[i - 1]
        gains.append(max(0.0, delta))
        losses.append(max(0.0, -delta))
    avg_gain, avg_loss = _mean(gains), _mean(losses)
    if avg_loss <= 1e-12:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def _features(values: Sequence[float], volumes: Sequence[float], t: int) -> Optional[List[float]]:
    if t < 59 or t >= len(values) or any(x <= 0 for x in values[max(0, t - 59):t + 1]):
        return None
    current = values[t]
    mom5 = (current / values[t - 5] - 1.0) * 100.0
    mom20 = (current / values[t - 20] - 1.0) * 100.0
    mom60 = (current / values[t - 60] - 1.0) * 100.0
    vol20 = _stdev(_log_returns(values[t - 19:t + 1])) * math.sqrt(252.0) * 100.0
    vol60 = _stdev(_log_returns(values[t - 59:t + 1])) * math.sqrt(252.0) * 100.0
    ma20 = _mean(values[t - 19:t + 1])
    ma60 = _mean(values[t - 59:t + 1])
    ma20_gap = (current / ma20 - 1.0) * 100.0 if ma20 else 0.0
    ma60_gap = (current / ma60 - 1.0) * 100.0 if ma60 else 0.0
    ma_gap = (ma20 / ma60 - 1.0) * 100.0 if ma60 else 0.0
    peak = max(values[t - 59:t + 1])
    drawdown = (current / peak - 1.0) * 100.0 if peak else 0.0
    volume_ratio = 1.0
    if len(volumes) == len(values) and t >= 20:
        recent = _mean(volumes[t - 4:t + 1])
        base = _mean(volumes[t - 19:t + 1])
        if base > 0:
            volume_ratio = recent / base
    return [mom5, mom20, mom60, vol20, vol60, ma20_gap, ma60_gap,
            ma_gap, _rsi(values[max(0, t - 14):t + 1]), drawdown, volume_ratio]


def _normalise_dates(dates: Sequence[Any], size: int) -> Tuple[List[str], bool]:
    raw = list(dates or [])
    if len(raw) != size:
        return [], False
    parsed = [parse_datetime(x) if x else None for x in raw]
    if any(x is None for x in parsed):
        return [str(x or "") for x in raw], False
    if any(parsed[i] <= parsed[i - 1] for i in range(1, len(parsed))):
        return [str(x or "") for x in raw], False
    return [x.isoformat() for x in parsed], True


def _finalize_forecast(forecast: ForecastDistribution, dates: Sequence[str],
                       dated: bool, asset_type: str) -> ForecastDistribution:
    if dated and dates:
        forecast.as_of = str(dates[-1])
        forecast.period_start = str(dates[-1])
    forecast.asset_type = normalize_asset_type(asset_type)
    return apply_asset_guardrails(forecast, asset_type)


@dataclass
class HistoricalCase:
    """一段已完成的历史行情案例；日期是跨资产点时可比较的必要条件。"""

    case_id: str
    symbol: str
    dates: List[str] = field(default_factory=list)
    closes: List[float] = field(default_factory=list)
    volumes: List[float] = field(default_factory=list)
    asset_type: str = "stock"
    regime: str = "unknown"
    source: str = ""

    def __post_init__(self) -> None:
        self.closes = finite(self.closes)
        self.volumes = finite(self.volumes)
        self.dates, self.dated = _normalise_dates(self.dates, len(self.closes))
        self.regime = str(self.regime or "unknown").lower()
        if not self.case_id:
            self.case_id = f"{self.symbol or 'case'}-{len(self.closes)}"

    @property
    def valid(self) -> bool:
        return len(self.closes) >= 2 and all(x > 0 for x in self.closes)

    @property
    def last_date(self) -> Optional[datetime]:
        if not self.dated or not self.dates:
            return None
        return parse_datetime(self.dates[-1])

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id, "symbol": self.symbol,
            "dates": self.dates, "closes": self.closes, "volumes": self.volumes,
            "asset_type": self.asset_type, "regime": self.regime, "source": self.source,
        }


class CaseLibrary:
    """内存案例库，可 JSON 持久化；同 case_id 更新而不是重复累积。"""

    def __init__(self, cases: Optional[Iterable[HistoricalCase]] = None) -> None:
        self._cases: Dict[str, HistoricalCase] = {}
        for case in cases or []:
            self.add(case)

    def add(self, case: HistoricalCase) -> None:
        if case and case.valid:
            self._cases[case.case_id] = case

    def add_series(self, series: PriceSeries, regime: str = "unknown",
                   case_id: str = "") -> None:
        self.add(HistoricalCase(
            case_id=case_id or f"{series.symbol}:{series.as_of or len(series.closes)}",
            symbol=series.symbol, dates=list(series.dates), closes=list(series.closes),
            volumes=list(series.volumes), asset_type=series.asset_type,
            regime=regime, source=series.source,
        ))

    def all(self) -> List[HistoricalCase]:
        return list(self._cases.values())

    def __len__(self) -> int:
        return len(self._cases)

    def to_dict(self) -> Dict[str, Any]:
        return {"schema_version": "16.0", "cases": [c.to_dict() for c in self.all()]}

    @classmethod
    def from_dict(cls, payload: Any) -> "CaseLibrary":
        rows = payload.get("cases", []) if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise ValueError("案例库必须是数组，或包含 cases 数组的对象")
        cases = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            cases.append(HistoricalCase(
                case_id=str(row.get("case_id") or row.get("id") or ""),
                symbol=str(row.get("symbol") or row.get("code") or ""),
                dates=list(row.get("dates") or []), closes=list(row.get("closes") or row.get("prices") or []),
                volumes=list(row.get("volumes") or []),
                asset_type=str(row.get("asset_type") or "stock"),
                regime=str(row.get("regime") or "unknown"), source=str(row.get("source") or ""),
            ))
        return cls(cases)

    @classmethod
    def load(cls, path: str) -> "CaseLibrary":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path: str) -> str:
        target = Path(path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.to_dict(), ensure_ascii=False, indent=2)
        tmp_name = ""
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(target.parent),
                                             prefix=target.name + ".", suffix=".tmp", delete=False) as fh:
                tmp_name = fh.name
                fh.write(text)
            os.replace(tmp_name, target)
        finally:
            if tmp_name and os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return str(target)


@dataclass
class _TrainingCase:
    features: List[float]
    target: float
    case_id: str
    symbol: str
    regime: str
    origin_index: int
    target_index: int
    origin_date: Optional[datetime]
    target_date: Optional[datetime]


class CaseBasedForecastEngine:
    """多因子、跨资产、点过程安全的历史案例预测器。"""

    def __init__(self, horizons: Sequence[Tuple[str, int]] = HORIZON_LABELS,
                 case_library: Optional[CaseLibrary] = None, min_samples: int = 24,
                 min_eval: int = 10, folds: int = 4, embargo: int = 5,
                 recency_half_life: float = 252.0, shrinkage: float = 16.0) -> None:
        self.horizons = list(horizons)
        self.case_library = case_library or CaseLibrary()
        self.min_samples = max(8, int(min_samples))
        self.min_eval = max(6, int(min_eval))
        self.folds = max(1, min(6, int(folds)))
        self.embargo = max(0, int(embargo))
        self.recency_half_life = max(20.0, float(recency_half_life))
        self.shrinkage = max(1.0, float(shrinkage))
        self.lookback = 60
        self._feature_cache: Dict[Tuple[Any, ...], Optional[List[float]]] = {}

    def _case_features(self, case: HistoricalCase) -> List[Optional[List[float]]]:
        key = (case.case_id, case.symbol, len(case.closes),
               case.closes[0] if case.closes else 0.0,
               case.closes[-1] if case.closes else 0.0,
               case.volumes[-1] if case.volumes else 0.0)
        if key in self._feature_cache:
            return self._feature_cache[key]
        out = [_features(case.closes, case.volumes, t) for t in range(len(case.closes))]
        if len(self._feature_cache) >= 256:
            self._feature_cache.pop(next(iter(self._feature_cache)))
        self._feature_cache[key] = out
        return out

    @staticmethod
    def _prepare(prices: Sequence[float], dates: Sequence[Any]) -> Tuple[List[float], List[str], bool, List[str]]:
        vals = finite(prices)
        warnings: List[str] = []
        if len(vals) != len(prices):
            warnings.append("价格含非有限值，已拒绝整段序列以避免压缩时间轴")
            return [], [], False, warnings
        if not vals:
            warnings.append("历史价格序列为空，无可用输入，预测弃权")
            return [], [], False, warnings
        if any(x <= 0 for x in vals):
            warnings.append("价格必须全为正数；序列含非正价格，预测弃权")
            return [], [], False, warnings
        norm_dates, dated = _normalise_dates(dates, len(vals))
        if dates and not dated:
            warnings.append("日期缺失、重复或倒序；跨资产案例匹配已禁用")
        return vals, norm_dates, dated, warnings

    def _training_cases(self, values: Sequence[float], dates: Sequence[str], dated: bool,
                        days: int, origin_index: int, symbol: str, asset_type: str,
                        volumes: Sequence[float], point_in_time: bool,
                        validation_date: Optional[datetime] = None) -> List[_TrainingCase]:
        rows: List[_TrainingCase] = []
        if validation_date is not None and validation_date.tzinfo is None:
            validation_date = validation_date.replace(tzinfo=CN_TZ)
        current = HistoricalCase(
            case_id="__current__", symbol=symbol, dates=dates, closes=values,
            volumes=list(volumes), asset_type=asset_type, regime="unknown",
        )
        feats = self._case_features(current)
        for t in range(self.lookback, origin_index - days + 1):
            feat = feats[t]
            if feat is None:
                continue
            if point_in_time and t + days > origin_index - self.embargo:
                continue
            rows.append(_TrainingCase(
                features=feat, target=(values[t + days] / values[t] - 1.0) * 100.0,
                case_id="current_history", symbol=symbol, regime=_detect_regime(values, t),
                origin_index=t, target_index=t + days,
                origin_date=parse_datetime(dates[t]) if dated else None,
                target_date=parse_datetime(dates[t + days]) if dated else None,
            ))
        for case in self.case_library.all():
            if not dated:
                # 当前序列没有可比日期时，跨资产案例无法证明点过程安全。
                continue
            if case.symbol == symbol or not case.valid:
                continue
            if asset_type and case.asset_type and case.asset_type != asset_type:
                continue
            # 无日期外部案例无法证明在验证原点之前已结局，不能用于点过程安全验证。
            if point_in_time and not case.dated:
                continue
            case_feats = self._case_features(case)
            for t in range(self.lookback, len(case.closes) - days):
                feat = case_feats[t]
                if feat is None:
                    continue
                target_date = parse_datetime(case.dates[t + days]) if case.dated else None
                if validation_date is not None and case.dated:
                    cutoff = validation_date - timedelta(days=self.embargo)
                    if target_date is None or target_date > cutoff:
                        continue
                elif point_in_time and not case.dated:
                    continue
                rows.append(_TrainingCase(
                    features=feat, target=(case.closes[t + days] / case.closes[t] - 1.0) * 100.0,
                    case_id=case.case_id, symbol=case.symbol, regime=case.regime,
                    origin_index=t, target_index=t + days,
                    origin_date=parse_datetime(case.dates[t]) if case.dated else None,
                    target_date=target_date,
                ))
        return rows

    @staticmethod
    def _scale(train: Sequence[_TrainingCase], current: Sequence[float]) -> Tuple[List[List[float]], List[float]]:
        dims = len(current)
        centers, scales = [], []
        for d in range(dims):
            col = [r.features[d] for r in train]
            center = statistics.median(col)
            q1, q3 = _quantile(col, [1.0] * len(col), 25), _quantile(col, [1.0] * len(col), 75)
            spread = (q3 - q1) if q1 is not None and q3 is not None else 0.0
            if spread <= 1e-9:
                spread = _stdev(col)
            centers.append(center)
            scales.append(spread if spread > 1e-9 else 1.0)

        def one(row: Sequence[float]) -> List[float]:
            return [clamp((row[d] - centers[d]) / scales[d], -6.0, 6.0) for d in range(dims)]

        return [one(r.features) for r in train], one(current)

    def _predict_training(self, train: Sequence[_TrainingCase], current: Sequence[float],
                          symbol: str, regime: str, origin_index: int,
                          origin_date: Optional[datetime], days: int,
                          daily_vol: float) -> Dict[str, Any]:
        if not train:
            return {}
        stand, cur = self._scale(train, current)
        distances = [math.sqrt(sum((a - b) ** 2 for a, b in zip(row, cur)) / max(1, len(cur)))
                     for row in stand]
        k = min(len(train), max(self.min_samples, min(80, int(math.sqrt(len(train)) * 4))))
        nearest = sorted(range(len(train)), key=lambda i: (distances[i], train[i].target_index))[:k]
        bandwidth = max(0.35, statistics.median([distances[i] for i in nearest]))
        local_weights, global_weights = [], []
        for i, row in enumerate(train):
            age = max(0, origin_index - row.target_index)
            if origin_date is not None and row.target_date is not None:
                age = max(0, (origin_date - row.target_date).total_seconds() / 86400.0)
            recency = 0.5 + 0.5 * math.exp(-age / self.recency_half_life)
            regime_factor = 1.2 if regime != "unknown" and row.regime == regime else 0.8 if regime != "unknown" and row.regime not in ("unknown", regime) else 1.0
            symbol_factor = 1.15 if row.symbol == symbol else 1.0
            global_weights.append(recency * regime_factor)
            if i in nearest:
                local_weights.append(math.exp(-0.5 * (distances[i] / bandwidth) ** 2)
                                     * recency * regime_factor * symbol_factor)
            else:
                local_weights.append(0.0)
        total_local = sum(local_weights)
        if total_local <= 1e-12:
            local_weights = [1.0 if i in nearest else 0.0 for i in range(len(train))]
            total_local = sum(local_weights)
        local_weights = [w / total_local for w in local_weights]
        total_global = sum(global_weights)
        global_weights = [w / total_global for w in global_weights]
        n_eff = 1.0 / sum(w * w for w in local_weights)
        # 重叠目标窗会抬高有效样本量；按独立窗口数折扣，避免自相关虚高置信。
        span = max(1, origin_index - self.lookback)
        independent = max(1.0, span / max(1, days))
        if len(train) > independent:
            n_eff *= independent / len(train)
        shrink = n_eff / (n_eff + self.shrinkage)
        targets = [r.target for r in train]

        def blend(q: float) -> float:
            g = _quantile(targets, global_weights, q)
            l = _quantile(targets, local_weights, q)
            if g is None:
                g = l if l is not None else 0.0
            if l is None:
                l = g
            return shrink * l + (1.0 - shrink) * g

        quantiles = {f"p{q:02d}": blend(q) for q in (5, 25, 50, 75, 95)}
        median = quantiles["p50"]
        mean_ret = shrink * _weighted_mean(targets, local_weights) + (1.0 - shrink) * _weighted_mean(targets, global_weights)
        period_sigma = max(0.05, daily_vol * math.sqrt(max(1, days)) * 100.0)
        threshold = max(0.20, period_sigma * 0.25)

        def event_prob(kind: str, weights: Sequence[float]) -> float:
            return sum(w for value, w in zip(targets, weights)
                       if (kind == "up" and value > threshold)
                       or (kind == "flat" and abs(value) <= threshold)
                       or (kind == "down" and value < -threshold))

        p_up = shrink * event_prob("up", local_weights) + (1.0 - shrink) * event_prob("up", global_weights)
        p_flat = shrink * event_prob("flat", local_weights) + (1.0 - shrink) * event_prob("flat", global_weights)
        p_down = shrink * event_prob("down", local_weights) + (1.0 - shrink) * event_prob("down", global_weights)
        total = max(1e-12, p_up + p_flat + p_down)
        p_up, p_flat, p_down = p_up / total, p_flat / total, p_down / total
        quantiles_raw = {k: round(v, 4) for k, v in quantiles.items()}
        min_half = max(0.35, period_sigma * 0.35)
        quantiles["p05"] = min(quantiles["p05"], median - min_half)
        quantiles["p95"] = max(quantiles["p95"], median + min_half)
        quantiles["p25"] = min(quantiles["p25"], median - min_half * 0.35)
        quantiles["p75"] = max(quantiles["p75"], median + min_half * 0.35)
        quantiles["p50"] = median
        top = sorted(nearest, key=lambda i: local_weights[i], reverse=True)[:5]
        analogs = [{
            "case_id": train[i].case_id, "symbol": train[i].symbol,
            "origin_date": train[i].origin_date.isoformat() if train[i].origin_date else "",
            "target_date": train[i].target_date.isoformat() if train[i].target_date else "",
            "return_pct": round(train[i].target, 4), "distance": round(distances[i], 4),
            "weight": round(local_weights[i], 6), "regime": train[i].regime,
        } for i in top]
        return {
            "quantiles": {k: round(v, 4) for k, v in quantiles.items()},
            "quantiles_raw": quantiles_raw,
            "median": median, "mean": mean_ret, "p_up": p_up, "p_flat": p_flat,
            "p_down": p_down, "n_eff": n_eff, "sample_size": len(train),
            "threshold": threshold, "analogs": analogs,
            "global_p_up": event_prob("up", global_weights),
        }

    def _validate(self, values: Sequence[float], dates: Sequence[str], dated: bool,
                  days: int, symbol: str, asset_type: str, volumes: Sequence[float],
                  daily_vol: float) -> Dict[str, Any]:
        n = len(values)
        end = n - days
        start = max(self.lookback + days + self.embargo + 10, int(n * 0.55))
        if end - start < self.min_eval:
            start = max(self.lookback + days + self.embargo + 5, end - self.min_eval)
        eval_times = list(range(start, end))
        if len(eval_times) < self.min_eval:
            return {"evaluated": 0, "note": "可用样本外窗口不足"}
        fold_count = min(self.folds, max(1, len(eval_times) // 6))
        buckets: List[List[int]] = [[] for _ in range(fold_count)]
        for idx, t in enumerate(eval_times):
            buckets[min(fold_count - 1, idx * fold_count // len(eval_times))].append(t)
        all_brier, all_base, all_correct, all_ae, all_covered, all_covered_raw = [], [], [], [], [], []
        fold_metrics = []
        for fold_no, times in enumerate(buckets, start=1):
            briers, bases, correct, aes, covered, covered_raw = [], [], [], [], [], []
            for t in times:
                origin_date = parse_datetime(dates[t]) if dated else None
                train = self._training_cases(values, dates, dated, days, t, symbol, asset_type,
                                             volumes, point_in_time=True, validation_date=origin_date)
                if len(train) < max(8, self.min_samples // 2):
                    continue
                current = _features(values, volumes, t)
                if current is None:
                    continue
                # 波动率阈值也只使用验证原点之前的数据，避免用全样本波动率泄漏未来。
                local_vol = _stdev(_log_returns(values[max(0, t - 100):t + 1]))
                # 点时体制：仅用验证原点及以前数据判定，与实盘条件化用同一检测器，无前视泄漏。
                local_regime = _detect_regime(values, t)
                pred = self._predict_training(train, current, symbol, local_regime, t, origin_date, days, local_vol)
                if not pred:
                    continue
                actual = (values[t + days] / values[t] - 1.0) * 100.0
                outcome = 1.0 if actual > pred["threshold"] else 0.0
                briers.append((pred["p_up"] - outcome) ** 2)
                bases.append((pred["global_p_up"] - outcome) ** 2)
                probs = {"up": pred["p_up"], "flat": pred["p_flat"], "down": pred["p_down"]}
                actual_class = "up" if actual > pred["threshold"] else "down" if actual < -pred["threshold"] else "flat"
                correct.append(1.0 if max(probs, key=probs.get) == actual_class else 0.0)
                aes.append(abs(pred["median"] - actual))
                covered.append(1.0 if pred["quantiles"]["p05"] <= actual <= pred["quantiles"]["p95"] else 0.0)
                raw_q = pred.get("quantiles_raw") or pred["quantiles"]
                covered_raw.append(1.0 if raw_q["p05"] <= actual <= raw_q["p95"] else 0.0)
            if not briers:
                continue
            brier, baseline = _mean(briers), _mean(bases)
            skill = 1.0 - brier / baseline if baseline > 1e-9 else None
            fold_metrics.append({
                "fold": fold_no, "samples": len(briers), "brier": round(brier, 5),
                "baseline_brier": round(baseline, 5),
                "skill": round(skill, 4) if skill is not None else None,
                "direction_accuracy": round(_mean(correct), 4),
                "magnitude_mae_pct": round(_mean(aes), 4),
                "interval_coverage": round(_mean(covered), 4),
                "interval_coverage_raw": round(_mean(covered_raw), 4),
            })
            all_brier.extend(briers)
            all_base.extend(bases)
            all_correct.extend(correct)
            all_ae.extend(aes)
            all_covered.extend(covered)
            all_covered_raw.extend(covered_raw)
        if not all_brier:
            return {"evaluated": 0, "note": "样本外预测均未达到最低训练样本"}
        brier, baseline = _mean(all_brier), _mean(all_base)
        skill = 1.0 - brier / baseline if baseline > 1e-9 else None
        skills = [f["skill"] for f in fold_metrics if f["skill"] is not None]
        positive_folds = sum(1 for x in skills if x > 0) / len(skills) if skills else 0.0
        stability = 0.6 * positive_folds + 0.4 * clamp(1.0 - _stdev(skills), 0.0, 1.0)
        return {
            "evaluated": len(all_brier), "folds": fold_metrics,
            "brier": round(brier, 5), "baseline_brier": round(baseline, 5),
            "skill": round(skill, 4) if skill is not None else None,
            "direction_accuracy": round(_mean(all_correct), 4),
            "magnitude_mae_pct": round(_mean(all_ae), 4),
            "interval_coverage": round(_mean(all_covered), 4),
            "interval_coverage_raw": round(_mean(all_covered_raw), 4),
            "interval_coverage_note": "interval_coverage 含强制展宽；interval_coverage_raw 为展宽前经验分位覆盖率",
            "positive_fold_ratio": round(positive_folds, 4),
            "stability_score": round(stability, 4),
            "method": "expanding_window_purged_embargo",
        }

    @staticmethod
    def _playbook(label: str, days: int, quantiles: Dict[str, float],
                  current_price: float, abstain: bool) -> Dict[str, Any]:
        if abstain:
            return {"horizon": label, "status": "observe_only",
                    "action": "暂停方向性判断，先补充历史或等待新的已完成案例"}
        p05, p25, p75, p95 = (current_price * (1.0 + quantiles[f"p{q:02d}"] / 100.0)
                              for q in (5, 25, 75, 95))
        return {
            "horizon": label, "observation_window": f"未来 {days} 个交易日",
            "status": "conditional_research_plan",
            "neutral_zone": [round(p25, 4), round(p75, 4)],
            "confirmation": f"收盘进入 {p75:.4f} 以上区域，且成交量/资金流未出现相反信号时，才确认偏强情景",
            "invalidation": f"收盘跌破 {p05:.4f} 时，偏弱情景得到确认；应重新评估而非机械沿用原预测",
            "upside_reference": round(p95, 4), "downside_reference": round(p05, 4),
            "next_review": "每 5 个交易日或出现财报、公告、资金流异常时复核一次",
            "note": "这些是研究复核条件，不是买卖指令；失效后以新数据重新计算",
        }

    def forecast_horizon(self, prices: Sequence[float], label: str, days: int,
                         dates: Optional[Sequence[Any]] = None, symbol: str = "",
                         asset_type: str = "stock", regime: str = "unknown",
                         volumes: Optional[Sequence[float]] = None) -> ForecastDistribution:
        values, norm_dates, dated, warnings = self._prepare(prices, dates or [])
        vol_values = finite(volumes or [])
        if volumes and len(vol_values) != len(values):
            vol_values = []
            warnings.append("成交量长度与价格不一致，量价特征按缺失处理")
        n = len(values)
        regime = _normalize_regime(regime)
        if regime == "unknown" and n >= 61:
            regime = _detect_regime(values, n - 1)
        rets = _log_returns(values[-min(101, n):]) if n >= 2 else []
        daily_vol = _stdev(rets) if len(rets) >= 2 else 0.0
        current_features = _features(values, vol_values, n - 1) if values else None
        origin_date = parse_datetime(norm_dates[-1]) if dated else None
        train = self._training_cases(values, norm_dates, dated, days, n - 1, symbol, asset_type,
                                     vol_values, point_in_time=True,
                                     validation_date=origin_date) if values else []
        if not train or current_features is None:
            return _finalize_forecast(ForecastDistribution(
                horizon=label, horizon_days=days, direction="neutral", quality="insufficient",
                probability_up=0.0, probability_down=0.0, probability_flat=0.0,
                median_return_pct=0.0, mean_return_pct=0.0, quantiles={},
                abstain=True, confidence=0.0, sample_size=len(train), method="case_knn_purged_v16",
                regime=regime, warnings=warnings + ["历史案例或当前特征不足，无法估计该周期分布"],
            ), norm_dates, dated, asset_type)
        pred = self._predict_training(train, current_features, symbol, regime, n - 1,
                                      origin_date, days, daily_vol)
        validation = self._validate(values, norm_dates, dated, days, symbol, asset_type,
                                    vol_values, daily_vol)
        n_eval = int(validation.get("evaluated", 0))
        skill = safe_float(validation.get("skill"), None)
        stability = safe_float(validation.get("stability_score"), None)
        sample_factor = min(1.0, len(train) / 120.0)
        eff_factor = min(1.0, pred["n_eff"] / 30.0)
        edge = abs(pred["p_up"] - pred["p_down"])
        width = max(0.01, pred["quantiles"]["p95"] - pred["quantiles"]["p05"])
        tight = 1.0 / (1.0 + max(0.0, width / max(0.2, pred["threshold"] * 4) - 1.0) * 0.5)
        confidence = 0.18 + 0.27 * sample_factor + 0.20 * eff_factor + 0.15 * min(1.0, edge / 0.35) + 0.10 * tight
        if skill is not None:
            confidence *= clamp(0.80 + 0.20 * clamp(skill, -1.0, 1.0), 0.55, 1.0)
            confidence *= 0.75 + 0.25 * clamp(stability or 0.0, 0.0, 1.0)
        else:
            confidence *= 0.72
        confidence = clamp(confidence, 0.0, 0.90)
        abstain = False
        if len(train) < self.min_samples or n < self.lookback + 20:
            abstain = True
            confidence = min(confidence, 0.30)
            warnings.append(f"样本不足（历史 {n}，条件案例 {len(train)}），预测降级")
        if skill is not None and skill < -0.10 and n_eval >= max(8, self.min_eval // 2):
            abstain = True
            confidence = min(confidence, 0.30)
            warnings.append("样本外 Brier 技能分为负，模型主动弃权")
        if skill is not None and skill <= 0 and (stability or 0) < 0.35 and n_eval >= max(8, self.min_eval // 2):
            abstain = True
            confidence = min(confidence, 0.35)
            warnings.append("样本外表现跨折叠不稳定，模型主动弃权")
        if n_eval < self.min_eval:
            warnings.append("样本外验证窗口不足，置信度已下调")
        if n < 150:
            warnings.append("历史窗口较短，区间与概率不确定性较高")
        quality = ("insufficient" if len(train) < self.min_samples or n < self.lookback + 20
                   else "validated" if skill is not None and skill > 0 and stability is not None and stability >= 0.5 and n_eval >= self.min_eval
                   else "derived" if n >= 120 else "estimated")
        if quality == "estimated":
            confidence = min(confidence, 0.58)
        elif quality == "derived":
            confidence = min(confidence, 0.75)
        elif quality == "validated":
            confidence = min(confidence, 0.88)
        direction = "neutral"
        if not abstain:
            if pred["p_up"] - pred["p_down"] >= 0.08 and pred["median"] > pred["threshold"] * 0.25:
                direction = "bullish"
            elif pred["p_down"] - pred["p_up"] >= 0.08 and pred["median"] < -pred["threshold"] * 0.25:
                direction = "bearish"
        return _finalize_forecast(ForecastDistribution(
            horizon=label, horizon_days=days, direction=direction,
            probability_up=(0.0 if abstain else round(pred["p_up"], 4)),
            probability_down=(0.0 if abstain else round(pred["p_down"], 4)),
            probability_flat=(0.0 if abstain else round(pred["p_flat"], 4)),
            median_return_pct=(0.0 if abstain else round(pred["median"], 3)),
            mean_return_pct=(0.0 if abstain else round(pred["mean"], 3)),
            quantiles=({} if abstain else pred["quantiles"]),
            confidence=round(confidence, 3), sample_size=len(train),
            effective_sample_size=round(pred["n_eff"], 2), method="case_knn_purged_v16",
            brier_score=validation.get("brier"), baseline_brier=validation.get("baseline_brier"),
            skill_score=validation.get("skill"), quality=quality, abstain=abstain,
            warnings=list(dict.fromkeys(warnings)), analogs=pred["analogs"], validation=validation,
            regime=regime, feature_snapshot={k: round(v, 4) for k, v in zip(FEATURE_NAMES, current_features)},
            playbook=self._playbook(label, days, pred["quantiles"], values[-1], abstain),
            stability_score=stability, event_threshold=pred["threshold"],
        ), norm_dates, dated, asset_type)

    def forecast_multi(self, prices: Sequence[float],
                       horizons: Optional[Sequence[Tuple[str, int]]] = None,
                       dates: Optional[Sequence[Any]] = None, symbol: str = "",
                       asset_type: str = "stock", regime: str = "unknown",
                       volumes: Optional[Sequence[float]] = None) -> List[ForecastDistribution]:
        return [self.forecast_horizon(prices, label, days, dates=dates, symbol=symbol,
                                      asset_type=asset_type, regime=regime, volumes=volumes)
                for label, days in (horizons or self.horizons)]


__all__ = [
    "HORIZON_LABELS", "FEATURE_NAMES", "HistoricalCase", "CaseLibrary",
    "CaseBasedForecastEngine",
]
