"""用户画像与行为：UserProfile / UserBehaviorTracker 与组合风险洞察 PortfolioAnalyzer。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""

from __future__ import annotations


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/advisor_user_profile.py
# ══════════════════════════════════════════════════════════════════════════════
# """用户画像模型 (v4.0.0 新增)
#
# Risk Profile：保守/稳健/平衡/进取/激进 → 目标资产配置映射
# 持久化到 data/clients/{client_id}/profile.json
# """

import json
import math
import os
import re
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Optional
from dataclasses import dataclass
from stock_researcher.tracker_portfolio import _atomic_json, _locked

SKILL_DIR = Path(__file__).resolve().parents[1]

DATA_DIR = SKILL_DIR / "data" / "clients"

# 风险偏好 → 目标配置 {股票%, 债券%, 基金%, 现金%}
RISK_ALLOCATION = {
    "保守": {"stock": 10, "bond": 60, "fund": 20, "cash": 10},
    "稳健": {"stock": 25, "bond": 40, "fund": 25, "cash": 10},
    "平衡": {"stock": 40, "bond": 25, "fund": 25, "cash": 10},
    "进取": {"stock": 60, "bond": 10, "fund": 20, "cash": 10},
    "激进": {"stock": 75, "bond": 5, "fund": 15, "cash": 5},
}

# 风险偏好 → 建议投资时长范围(月)
RISK_DURATION = {
    "保守": (6, 12), "稳健": (12, 36), "平衡": (24, 60),
    "进取": (36, 84), "激进": (60, 120),
}


@dataclass
class UserProfile:
    client_id: str = ""
    risk_preference: str = "平衡"        # 保守/稳健/平衡/进取/激进
    expected_annual_return_pct: float = 8.0   # 预期年化收益率%
    investment_duration_months: int = 24       # 预期投资时长(月)
    total_amount: float = 0.0                  # 总投资金额
    liquidity_needs: str = "低"                # 流动性需求: 低/中/高
    constraints: str = ""                      # 特殊约束(如"不投白酒")

    def target_allocation(self) -> Dict[str, float]:
        return RISK_ALLOCATION.get(self.risk_preference,
                                   RISK_ALLOCATION["平衡"])

    def suggested_duration_range(self) -> tuple:
        return RISK_DURATION.get(self.risk_preference, (24, 60))

    def duration_match(self) -> str:
        lo, hi = self.suggested_duration_range()
        actual = self.investment_duration_months
        if lo <= actual <= hi:
            return "匹配"
        elif actual < lo:
            return f"偏短(建议≥{lo}月)"
        else:
            return f"偏长(建议≤{hi}月)"

    def to_dict(self) -> Dict:
        return {
            "client_id": self.client_id,
            "risk_preference": self.risk_preference,
            "expected_annual_return_pct": self.expected_annual_return_pct,
            "investment_duration_months": self.investment_duration_months,
            "total_amount": self.total_amount,
            "liquidity_needs": self.liquidity_needs,
            "constraints": self.constraints,
        }

    @classmethod
    def from_dict(cls, d: Dict) -> "UserProfile":
        return cls(
            client_id=d.get("client_id", ""),
            risk_preference=d.get("risk_preference", "平衡"),
            expected_annual_return_pct=d.get("expected_annual_return_pct", 8.0),
            investment_duration_months=d.get("investment_duration_months", 24),
            total_amount=d.get("total_amount", 0.0),
            liquidity_needs=d.get("liquidity_needs", "低"),
            constraints=d.get("constraints", ""),
        )

_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_client_id(client_id: str) -> str:
    """只允许单层安全目录名，拒绝绝对路径、分隔符和路径穿越。"""
    if not isinstance(client_id, str) or not _CLIENT_ID_RE.fullmatch(client_id):
        raise ValueError("client_id 只能包含字母、数字、下划线和连字符（1-64字符）")
    return client_id


def profile_path(client_id: str) -> Path:
    return DATA_DIR / validate_client_id(client_id) / "profile.json"


def load_profile(client_id: str) -> Optional[UserProfile]:
    try:
        p = profile_path(client_id)
    except ValueError:
        return None
    if not p.exists():
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            return UserProfile.from_dict(json.load(f))
    except (OSError, ValueError, TypeError):
        return None


def save_profile(profile: UserProfile) -> bool:
    try:
        p = profile_path(profile.client_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        with _locked(p.with_suffix(".lock")):
            _atomic_json(p, profile.to_dict())
        return True
    except (OSError, ValueError, TypeError):
        return False


class UserBehaviorTracker:
    """轻量本地行为事件与派生指标；不读写静态风险问卷。"""

    EVENT_TYPES = {"query", "report", "alert_handled", "portfolio_adjustment",
                   "risk_profile_update"}

    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir) if data_dir else DATA_DIR
        self._lock = threading.RLock()

    def _events_path(self, client_id: str) -> Path:
        return self.data_dir / validate_client_id(client_id) / "events.jsonl"

    def record_event(self, client_id: str, event_type: str,
                     metadata: Dict = None) -> Dict:
        if event_type not in self.EVENT_TYPES:
            raise ValueError(f"不支持的 event_type: {event_type}")
        path = self._events_path(client_id)
        event = {
            "event_id": uuid.uuid4().hex[:16],
            "client_id": client_id, "event_type": event_type,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "metadata": metadata or {},
        }
        # 在锁内序列化，非 JSON 元数据以字符串保存，避免整条事件丢失。
        payload = json.dumps(event, ensure_ascii=False, default=str)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, _locked(path.with_suffix(".lock")):
            with open(path, "a", encoding="utf-8") as f:
                f.write(payload + "\n")
                f.flush()
                os.fsync(f.fileno())
        return json.loads(payload)

    def get_events(self, client_id: str, limit: int = 100) -> list:
        path = self._events_path(client_id)
        if not path.exists():
            return []
        events = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    event = json.loads(line)
                    if isinstance(event, dict):
                        events.append(event)
                except ValueError:
                    continue
        if limit <= 0:
            return []
        return events[-limit:]

    def get_behavior_metrics(self, client_id: str, window_days: int = 30,
                             now: datetime = None) -> Dict:
        """返回可序列化派生指标；时间窗口以调用方传入 now 保证可测。"""
        now = now or datetime.now()
        cutoff = now - timedelta(days=window_days)
        events = []
        for event in self.get_events(client_id, limit=100000):
            try:
                ts = datetime.strptime(event.get("timestamp", ""), "%Y-%m-%d %H:%M:%S")
            except (TypeError, ValueError):
                continue
            if cutoff <= ts <= now:
                events.append(event)
        counts = {kind: 0 for kind in sorted(self.EVENT_TYPES)}
        active_days = set()
        response_seconds = []
        adjustment_amount = 0.0
        adjustment_count = 0
        codes = set()
        for event in events:
            kind = event.get("event_type")
            if kind in counts:
                counts[kind] += 1
            ts = datetime.strptime(event["timestamp"], "%Y-%m-%d %H:%M:%S")
            active_days.add(ts.strftime("%Y-%m-%d"))
            metadata = event.get("metadata") or {}
            if not isinstance(metadata, dict):
                continue
            code = metadata.get("code")
            if code:
                codes.add(str(code))
            if kind == "alert_handled":
                try:
                    seconds = float(metadata.get("response_seconds", 0))
                    if math.isfinite(seconds) and seconds >= 0:
                        response_seconds.append(seconds)
                except (TypeError, ValueError):
                    pass
            if kind == "portfolio_adjustment":
                adjustment_count += 1
                try:
                    amount = float(metadata.get("amount", 0))
                    if math.isfinite(amount):
                        adjustment_amount += abs(amount)
                except (TypeError, ValueError):
                    pass
        return {
            "client_id": client_id, "window_days": window_days,
            "total_events": len(events), "active_days": len(active_days),
            "event_counts": counts,
            "alert_handling": {
                "handled": counts["alert_handled"],
                "average_response_seconds": round(sum(response_seconds) / len(response_seconds), 2) if response_seconds else None,
            },
            "portfolio_adjustments": {
                "count": adjustment_count, "absolute_amount": round(adjustment_amount, 2),
            },
            "queried_codes": sorted(codes),
        }

    # 便于调用方使用更直观的分析命名。
    analyze_behavior = get_behavior_metrics


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/advisor_portfolio_analyzer.py
# ══════════════════════════════════════════════════════════════════════════════
# """持仓组合分析：配置、集中度、真实历史风险指标与行为洞察。"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional


@dataclass
class PortfolioSnapshot:
    client_id: str
    timestamp: str
    total_items: int
    total_value: float
    by_type: Dict[str, Dict] = field(default_factory=dict)
    concentration: Dict = field(default_factory=dict)
    profile_match: Dict = field(default_factory=dict)
    risk_metrics: Dict = field(default_factory=dict)
    behavior: Dict = field(default_factory=dict)
    insights: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "client_id": self.client_id, "timestamp": self.timestamp,
            "total_items": self.total_items, "total_value": self.total_value,
            "by_type": self.by_type, "concentration": self.concentration,
            "profile_match": self.profile_match, "risk_metrics": self.risk_metrics,
            "behavior": self.behavior, "insights": self.insights,
        }


class PortfolioAnalyzer:
    """分析客户持仓；历史不足时风险指标明确为 None，不伪造数值。"""

    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir) if data_dir else DATA_DIR

    @staticmethod
    def _position_value(item: Dict) -> float:
        try:
            return max(0.0, float(item.get("shares", 0)) *
                       float(item.get("price") or item.get("cost", 0)))
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _risk_metrics(snapshots: List[Dict], benchmark_returns=None) -> Dict:
        series = []
        for snapshot in snapshots:
            try:
                value = float(snapshot.get("total_value", snapshot.get("value")))
            except (TypeError, ValueError):
                continue
            if math.isfinite(value) and value > 0:
                series.append(value)
        returns = [(series[i] - series[i - 1]) / series[i - 1]
                   for i in range(1, len(series))]
        result = {
            "observations": len(series), "annualized_volatility_pct": None,
            "max_drawdown_pct": None, "cumulative_return_pct": None,
            "beta": None,
        }
        if len(returns) >= 2:
            mean = sum(returns) / len(returns)
            variance = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
            result["annualized_volatility_pct"] = round(math.sqrt(variance) * math.sqrt(252) * 100, 2)
        if len(series) >= 2:
            peak, drawdown = series[0], 0.0
            for value in series:
                peak = max(peak, value)
                drawdown = min(drawdown, value / peak - 1)
            result["max_drawdown_pct"] = round(drawdown * 100, 2)
            result["cumulative_return_pct"] = round((series[-1] / series[0] - 1) * 100, 2)
        if benchmark_returns is not None:
            try:
                benchmark = [float(v) for v in benchmark_returns]
            except (TypeError, ValueError):
                benchmark = []
            if (len(benchmark) == len(returns) and len(returns) >= 2 and
                    all(math.isfinite(v) for v in benchmark)):
                mean_p = sum(returns) / len(returns)
                mean_b = sum(benchmark) / len(benchmark)
                covariance = sum((r - mean_p) * (b - mean_b)
                                 for r, b in zip(returns, benchmark)) / (len(returns) - 1)
                var_b = sum((b - mean_b) ** 2 for b in benchmark) / (len(benchmark) - 1)
                if var_b > 0:
                    result["beta"] = round(covariance / var_b, 4)
        return result

    def _load_history(self, client_id: str) -> List[Dict]:
        path = self.data_dir / validate_client_id(client_id) / "holdings_history.jsonl"
        if not path.exists():
            return []
        snapshots = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        snapshots.append(row)
                except ValueError:
                    continue
        return snapshots

    def analyze(self, client_id: str, snapshots: List[Dict] = None,
                benchmark_returns=None) -> Optional[PortfolioSnapshot]:
        """分析持仓；snapshots 为含 total_value 的按时序排列历史快照。"""
        try:
            validate_client_id(client_id)
        except ValueError:
            return None
        hfile = self.data_dir / client_id / "holdings.json"
        if not hfile.exists():
            return None
        try:
            with open(hfile, "r", encoding="utf-8") as f:
                holdings = json.load(f)
        except (OSError, ValueError, TypeError):
            return None
        if not holdings or not isinstance(holdings, list):
            return None

        items = holdings
        total_value = sum(self._position_value(item) for item in items)
        by_type = {}
        weights = []
        for item in items:
            asset_type = item.get("item_type") or item.get("type", "stock")
            value = self._position_value(item)
            weight = value / total_value if total_value > 0 else 0
            weights.append(weight)
            bucket = by_type.setdefault(asset_type, {"value": 0, "count": 0, "items": []})
            bucket["value"] += value
            bucket["count"] += 1
            bucket["items"].append(item.get("code") or item.get("name", ""))
        for bucket in by_type.values():
            bucket["weight_pct"] = round(bucket["value"] / total_value * 100, 1) if total_value > 0 else 0

        hhi = round(sum(w * w for w in weights) * 10000, 0)
        top1 = round(max(weights) * 100, 1)
        concentration = {
            "hhi": hhi, "top1_weight_pct": top1,
            "diversification": "分散" if hhi < 1000 else ("中等集中" if hhi < 2500 else "高度集中"),
        }

        profile_match = {}
        profile = None
        try:
            with open(self.data_dir / client_id / "profile.json", "r", encoding="utf-8") as f:
                profile = UserProfile.from_dict(json.load(f))
        except (OSError, ValueError, TypeError):
            pass
        if profile:
            target = profile.target_allocation()
            actual = {key: by_type.get(key, {}).get("weight_pct", 0) for key in target}
            gaps = {key: round(actual[key] - target[key], 1) for key in target}
            profile_match = {
                "target": target, "actual": actual, "gaps": gaps,
                "match_score": max(0, min(100, round(100 - sum(abs(v) for v in gaps.values()) * 0.5, 0))),
                "duration_match": profile.duration_match(),
            }

        history = self._load_history(client_id) if snapshots is None else snapshots
        risk_metrics = self._risk_metrics(history or [], benchmark_returns)
        behavior = UserBehaviorTracker(self.data_dir).get_behavior_metrics(client_id)
        insights = []
        if hhi >= 2500:
            insights.append(f"组合高度集中（Top1 {top1}%），可考虑降低单一持仓权重。")
        for asset_type, gap in profile_match.get("gaps", {}).items():
            if abs(gap) > 5:
                insights.append(f"{asset_type} 配置偏离目标 {gap:+.1f} 个百分点，可分批再平衡。")
        if risk_metrics.get("max_drawdown_pct") is not None and risk_metrics["max_drawdown_pct"] <= -15:
            insights.append(f"历史最大回撤 {risk_metrics['max_drawdown_pct']}%，需确认风险承受能力。")
        if risk_metrics.get("beta") is not None and risk_metrics["beta"] > 1.2:
            insights.append("历史 Beta 高于 1.2，组合波动可能放大市场风险。")
        if behavior.get("event_counts", {}).get("portfolio_adjustment", 0) >= 3:
            insights.append("近期组合调整较频繁，建议设置再平衡阈值并保留交易记录。")
        if behavior.get("total_events", 0) == 0:
            insights.append("暂无行为事件，风险指标仅依据持仓与历史快照。")

        return PortfolioSnapshot(
            client_id=client_id,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            total_items=len(items), total_value=round(total_value, 2),
            by_type=by_type, concentration=concentration,
            profile_match=profile_match, risk_metrics=risk_metrics,
            behavior=behavior, insights=insights,
        )


def format_portfolio_report(ps: PortfolioSnapshot) -> str:
    lines = [f"📋 持仓组合分析  |  {ps.client_id}  |  {ps.timestamp}",
             "=" * 60,
             f"  持仓数量: {ps.total_items} 项  总市值: {ps.total_value:,.0f}"]
    lines.append("")
    lines.append("  资产分配:")
    for asset_type, value in ps.by_type.items():
        lines.append(f"    {asset_type}: {value['weight_pct']}% ({value['count']}项, {value['value']:,.0f})")
    conc = ps.concentration
    if conc:
        lines.extend(["", f"  集中度: HHI={conc['hhi']:.0f} [{conc['diversification']}]  Top1权重: {conc['top1_weight_pct']}%"])
    risk = ps.risk_metrics or {}
    labels = {
        "annualized_volatility_pct": "年化波动率%",
        "max_drawdown_pct": "最大回撤%", "beta": "Beta",
    }
    if risk:
        lines.extend(["", f"  历史风险指标（{risk.get('observations', 0)}个快照）:"])
        for key, label in labels.items():
            value = risk.get(key)
            lines.append(f"    {label}: {value if value is not None else '数据不足'}")
    pm = ps.profile_match
    if pm:
        lines.extend(["", f"  画像匹配: {pm['match_score']}分"])
        for key, gap in pm.get("gaps", {}).items():
            if abs(gap) > 5:
                lines.append(f"    {key}: 实际{pm['actual'].get(key, 0)}% vs 目标{pm['target'].get(key, 0)}% gap={gap:+.1f}%")
        lines.append(f"  时长匹配: {pm.get('duration_match', '?')}")
    if ps.insights:
        lines.extend(["", "  可操作洞察:"])
        lines.extend(f"    - {insight}" for insight in ps.insights)
    lines.append("=" * 60)
    return "\n".join(lines)
