#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""进化辅助模块 (v4.0.0)
- feedback_store: 用户反馈持久化
- weight_optimizer: 滚动命中率指数加权权重建议(仅建议,不自动应用)
- audit_log: 进化操作审计日志
- evolution_runner: 定期进化例行
"""
from __future__ import annotations
import sys, json, math, uuid
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime

SKILL_DIR = Path(__file__).resolve().parents[1]
EVO_DIR = SKILL_DIR / "data" / "evolution"
EVO_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(SKILL_DIR / "scripts"))

# ────────────────────────────────────────────────────────────
# feedback_store
# ────────────────────────────────────────────────────────────


# ────────────────────────────────────────────────────────────
# weight_optimizer
# ────────────────────────────────────────────────────────────
class WeightOptimizer:
    """基于滚动命中率的指数加权权重建议器 (半自动)"""

    @staticmethod
    def propose_weights(accuracy_report: Dict) -> Optional[Dict]:
        """从准确率报告生成权重调整建议。
        by_model 命中率 → 指数加权转化为建议权重。
        返回 None 表示无明显调整信号或数据不足。
        """
        by_model = accuracy_report.get("by_model", {})
        if not by_model or len(by_model) < 2:
            return None

        # 指数加权: weight ∝ exp(hit_rate - baseline)
        rates = []
        for model, rate in by_model.items():
            if rate > 0:
                rates.append((model, rate))
        if not rates:
            return None

        baseline = sum(r for _, r in rates) / len(rates)
        weights = {}
        for model, rate in rates:
            w = math.exp((rate - baseline) / 10)
            weights[model] = round(w, 4)

        total = sum(weights.values())
        if total > 0:
            weights = {k: round(v / total, 4) for k, v in weights.items()}

        # 按周期汇总（若有）
        by_horizon = accuracy_report.get("by_horizon", {})
        horizon_weights = {}
        for h, rate in by_horizon.items():
            if rate > 0:
                horizon_weights[h] = round(math.exp((rate - baseline) / 10), 4)
        if horizon_weights:
            ht = sum(horizon_weights.values())
            if ht > 0:
                horizon_weights = {k: round(v / ht, 4) for k, v in horizon_weights.items()}

        return {
            "model_weights": weights,
            "horizon_weights": horizon_weights or None,
            "baseline_hit_rate": round(baseline, 1),
            "proposed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }


# ────────────────────────────────────────────────────────────
# audit_log
# ────────────────────────────────────────────────────────────
class AuditLog:
    def __init__(self):
        self._file = EVO_DIR / "audit.jsonl"

    def log(self, action: str, before: Dict = None, after: Dict = None,
            reason: str = "", report: Dict = None):
        entry = {
            "id": str(uuid.uuid4())[:8],
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "action": action,
            "before": before or {},
            "after": after or {},
            "reason": reason,
            "accuracy_report": report or {},
        }
        with open(self._file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def tail(self, n: int = 20) -> List[Dict]:
        entries = []
        if not self._file.exists():
            return entries
        with open(self._file, "r", encoding="utf-8") as f:
            for line in f.readlines()[-n:]:
                try:
                    entries.append(json.loads(line.strip()))
                except Exception:
                    pass
        return entries




# ────────────────────────────────────────────────────────────
# evolution_runner
# ────────────────────────────────────────────────────────────
class EvolutionRunner:
    """定期进化例行（半自动：建议 → 审计 → 待确认）"""

    def __init__(self):
        # PredictionTracker 定义在 evolution_prediction_tracker，旧版漏导入导致 run() 从未可用（零生产调用方）。
        from stock_researcher.evolution_prediction_tracker import PredictionTracker
        self.tracker = PredictionTracker()
        self.optimizer = WeightOptimizer()
        self.audit = AuditLog()

    def run(self, mode: str = "propose") -> Dict:
        """执行进化例行。

        mode: "propose" — 解析pending→计算命中→输出权重建议(不应用,写审计)
              "apply"  — 同上+应用权重到 weights.json(半自动,用户确认后调用)

        Returns:
            Dict: 进化操作摘要
        """
        # 1. 解析 pending 预测
        resolved = self.tracker.resolve_pending()

        # 2. 获取准确率报告
        report = self.tracker.accuracy_report(window_days=90)

        # 3. 生成权重建议
        proposal = self.optimizer.propose_weights(report)

        result = {
            "resolved_predictions": resolved,
            "total_tracked": report["total_predictions"],
            "hit_rate_pct": report["hit_rate_pct"],
            "by_horizon": report.get("by_horizon", {}),
            "by_model": report.get("by_model", {}),
            "proposal": proposal,
            "applied": False,
        }

        # 审计
        if proposal:
            self.audit.log("evolution_propose", reason=f"hit_rate={report['hit_rate_pct']}%",
                           report=report)
            if mode == "apply":
                # 将模型层权重映射为融合层可读格式
                # fusion 读取: {horizon: {dimension: weight}} 或 {"_flat": {dimension: weight}}
                weights_file = EVO_DIR / "weights.json"
                fusion_weights = self._to_fusion_format(proposal)
                with open(weights_file, "w", encoding="utf-8") as f:
                    json.dump(fusion_weights, f, ensure_ascii=False, indent=2)
                result["applied"] = True
                self.audit.log("evolution_apply", after=fusion_weights,
                               reason=f"用户确认应用: hit_rate={report['hit_rate_pct']}%",
                               report=report)
        else:
            result["note"] = "数据不足以生成权重调整建议(需≥2个模型有命中数据)"

        return result

    @staticmethod
    def _to_fusion_format(proposal: Dict) -> Dict:
        """将模型层可靠性权重映射为融合层 {horizon: {dimension: weight}} 格式。

        修复：旧版直接用 source_model 键查融合维度名（模型名≠维度名）导致缩放恒为 1.0、
        权重原样返回（no-op）。现显式把模型名映射到融合维度，再按相对可靠性等比缩放。"""
        from stock_researcher.fusion_multi_horizon_forecaster import DEFAULT_HORIZON_WEIGHTS
        model_weights = proposal.get("model_weights", {})
        if not model_weights:
            return DEFAULT_HORIZON_WEIGHTS

        # 模型名（source_model/method）→ 融合维度名 的显式别名映射（顺序敏感，具体在前）。
        aliases = (
            ("money_flow", "money_flow"), ("fund_flow", "money_flow"), ("flow", "money_flow"),
            ("broker", "broker"), ("analyst", "broker"),
            ("valuation", "valuation"), ("fundamental", "valuation"),
            ("policy", "policy"), ("macro", "macro"),
            ("news", "news"), ("sentiment", "news"),
            ("quant_factor", "quant_factor"), ("case_knn", "quant_factor"),
            ("empirical_knn", "quant_factor"), ("pattern", "quant_factor"),
            ("ml", "quant_factor"), ("factor", "quant_factor"),
            ("quant_vol", "quant_vol"), ("garch", "quant_vol"), ("vol", "quant_vol"),
            ("technical", "technical"), ("trend", "technical"), ("momentum", "technical"),
        )

        def to_dim(model: str):
            m = str(model).lower()
            for key, dim in aliases:
                if key in m:
                    return dim
            return None

        # 把模型可靠性权重聚合到维度（多个模型映射到同一维度时求和）。
        dim_weights: Dict[str, float] = {}
        for model, w in model_weights.items():
            dim = to_dim(model)
            if dim is None:
                continue
            try:
                dim_weights[dim] = dim_weights.get(dim, 0.0) + float(w)
            except (TypeError, ValueError):
                continue
        if not dim_weights:
            return DEFAULT_HORIZON_WEIGHTS

        avg_dw = sum(dim_weights.values()) / len(dim_weights)
        result = {}
        for horizon, dw_map in DEFAULT_HORIZON_WEIGHTS.items():
            result[horizon] = {}
            for dim, dw in dw_map.items():
                mw = dim_weights.get(dim, avg_dw)
                scale = mw / avg_dw if avg_dw > 0 else 1.0
                result[horizon][dim] = round(dw * max(0.3, min(3.0, scale)), 4)
            total = sum(result[horizon].values())
            if total > 0:
                result[horizon] = {k: round(v / total, 4) for k, v in result[horizon].items()}
        return result


def run_self_evolution(mode: str = "propose") -> Dict:
    return EvolutionRunner().run(mode)
