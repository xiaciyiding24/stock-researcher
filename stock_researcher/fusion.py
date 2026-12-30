"""多周期预测融合：信号采集 SignalCollector、十维共识 SignalConsensus、体制叠加 RegimeOverlay、MultiHorizonForecaster。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""

from __future__ import annotations


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/fusion_signal_consensus.py
# ══════════════════════════════════════════════════════════════════════════════
# """信号共识度分析 (v9.0.0 新增)
# ============================
# 十维信号融合时，「信号之间是否一致」本身就是信息。
#
# - 高共识（多数信号同向）：趋势确认，置信度提升
# - 高分歧（多空各半）：典型顶/底/转折区域，置信度下降，且历史上
# 高分歧后均值回归概率上升
#
# 本模块从一组 DimensionSignal 计算共识度，并给出对置信度的调整建议。
# 纯逻辑，不联网，可对任意 (score, direction) 列表计算。
#
# 用法:
# from stock_researcher.fusion_signal_consensus import SignalConsensus
# c = SignalConsensus().compute(dimensions)   # dimensions: List[DimensionSignal]
# print(c.consensus_score, c.dispersion, c.confidence_multiplier)
# """

import math
from typing import Dict, List, Optional, Sequence
from dataclasses import dataclass, field


@dataclass
class ConsensusResult:
    """信号共识度结果"""
    consensus_score: float = 0.0     # -100..+100（正=多数看多共识，负=看空共识）
    agreement_ratio: float = 0.0     # 0-1，最大阵营占比（共识强度）
    dispersion: float = 0.0          # 0-100，分歧度（越高越分歧）
    bull_count: int = 0
    bear_count: int = 0
    neutral_count: int = 0
    confidence_multiplier: float = 1.0   # 对置信度的乘数建议 0.6-1.1
    mean_reversion_tilt: float = 0.0     # >0 建议向均值回归倾斜（高分歧时）
    label: str = "中性"                  # 强共识看多/强共识看空/分歧/中性

    def get(self, key, default=None):
        return getattr(self, key, default)


# ════════════════════════════════════════════════════════════
# 纯函数层（接受简单 (score,direction) 结构，便于测试）
# ════════════════════════════════════════════════════════════
def _direction_of(score: float) -> int:
    """得分 → 方向：+1 多 / -1 空 / 0 中性。"""
    if score > 8:
        return 1
    if score < -8:
        return -1
    return 0


def compute_consensus(
    scores: Sequence[float],
    directions: Optional[Sequence[int]] = None,
) -> ConsensusResult:
    """从一组信号得分计算共识度。

    Args:
        scores: 各维度得分(-100..+100)
        directions: 可选显式方向(+1/-1/0)；不传则由 score 阈值推断
    """
    s = [float(x) for x in scores if x is not None and math.isfinite(float(x))]
    if not s:
        return ConsensusResult(label="无信号")
    dirs = list(directions) if directions is not None else [_direction_of(x) for x in s]

    bull = sum(1 for d in dirs if d > 0)
    bear = sum(1 for d in dirs if d < 0)
    neutral = sum(1 for d in dirs if d == 0)
    n = len(dirs)

    # 加权共识分（按 |score| 加权方向）
    total_w = sum(abs(x) for x in s) + 1e-9
    signed = sum(s[i] * abs(s[i]) for i in range(len(s)))   # 强化强信号方向
    consensus = signed / total_w if total_w > 1e-9 else 0.0
    consensus = max(-100.0, min(100.0, consensus))

    # 共识强度：最大阵营占比
    agreement = max(bull, bear) / n if n else 0.0

    # 分歧度：1 - agreement（标准化到 0-100），并叠加得分符号的对抗
    if bull + bear > 0:
        balance = abs(bull - bear) / (bull + bear)   # 0=完全对抗, 1=一致
    else:
        balance = 1.0
    dispersion = (1.0 - balance) * 100.0
    # 中性信号多也拉高分歧感
    if neutral / n > 0.5:
        dispersion = max(dispersion, 60.0)

    # 置信度乘数：共识高 → 提升；分歧高 → 下降
    if agreement >= 0.7 and dispersion < 40:
        conf_mult = 1.10
    elif agreement <= 0.5 or dispersion >= 70:
        conf_mult = 0.70
    elif dispersion >= 55:
        conf_mult = 0.85
    else:
        conf_mult = 1.0

    # 均值回归倾斜：高分歧时 >0（历史上高分歧后均值回归概率升）
    mr_tilt = max(0.0, (dispersion - 50.0) / 50.0) if dispersion > 50 else 0.0

    # 标签
    if dispersion >= 70:
        label = "分歧"
    elif consensus > 25 and agreement >= 0.6:
        label = "强共识看多"
    elif consensus < -25 and agreement >= 0.6:
        label = "强共识看空"
    elif consensus > 8:
        label = "偏多共识"
    elif consensus < -8:
        label = "偏空共识"
    else:
        label = "中性"

    return ConsensusResult(
        consensus_score=round(consensus, 1),
        agreement_ratio=round(agreement, 3),
        dispersion=round(dispersion, 1),
        bull_count=bull, bear_count=bear, neutral_count=neutral,
        confidence_multiplier=conf_mult,
        mean_reversion_tilt=round(mr_tilt, 3),
        label=label,
    )


class SignalConsensus:
    """对 fusion.DimensionSignal 列表计算共识度。"""

    def compute(self, dimensions) -> ConsensusResult:
        """dimensions: List[DimensionSignal]（含 score/direction/available）。"""
        scores = []
        dirs = []
        for d in dimensions:
            # 跳过不可用维度
            if hasattr(d, "available") and not d.available:
                continue
            score = getattr(d, "score", 0.0) or 0.0
            direction = getattr(d, "direction", "")
            scores.append(float(score))
            dirs.append(self._dir_from_label(direction, score))
        return compute_consensus(scores, dirs)

    @staticmethod
    def _dir_from_label(direction: str, score: float) -> int:
        d = str(direction)
        if any(k in d for k in ("看多", "积极", "低估", "流入", "利多", "买入")):
            return 1
        if any(k in d for k in ("看空", "消极", "高估", "流出", "利空", "卖出")):
            return -1
        return _direction_of(score)


def consensus_from_scores(scores: Sequence[float]) -> ConsensusResult:
    """便捷函数：纯得分列表 → 共识度。"""
    return compute_consensus(scores)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/fusion_regime_overlay.py
# ══════════════════════════════════════════════════════════════════════════════
# """体制条件化预测权重叠加层 (v9.0.0 新增)
# ==========================================
# 让预测融合层（multi_horizon_forecaster）「看懂」市场体制。
#
# 核心问题：v8.0 的 _fuse_scores 用固定权重线性融合十维信号，对体制盲。
# 但同一信号在不同体制下含义相反——
# - 牛市：技术动量延续（trend-following 有效），情绪/资金助推
# - 熊市：技术动量均值回归（超买即卖点），宏观/政策/估值主导
# - 震荡：动量衰减，估值/政策更关键
#
# 本模块提供：
# - REGIME_WEIGHTS：各体制×各周期×各维度的权重覆盖（克隆 ASSET_TYPE_WEIGHTS 形状）
# - apply_regime_weights()：把体制权重并入默认权重（体制优先）
# - momentum_dampening()：非牛市对动量类信号打折扣（保守，默认不翻号）
# - flip_momentum (opt-in)：熊市动量信号反转（激进均值回归模式）
#
# 设计：regime=None 时全部返回 None / 原样 → 调用方默认行为不变（向后兼容）。
#
# 用法:
# from stock_researcher.fusion_regime_overlay import RegimeOverlay
# w = RegimeOverlay.weights_for("熊市", "1M")      # 体制权重覆盖
# score = RegimeOverlay.momentum_dampening(30, "technical", "熊市")
# """

from typing import Dict, Optional

# 动量类维度（在熊市/震荡市需要折扣或反转）
MOMENTUM_DIMS = {"technical", "money_flow", "sentiment", "quant_factor"}

# 防御/基本面类维度（熊市更可靠）
DEFENSIVE_DIMS = {"valuation", "macro", "policy", "broker"}

KNOWN_REGIMES = ("牛市", "熊市", "震荡")

# ── 各体制 × 各周期 × 维度 权重覆盖 ──
# 形状与 multi_horizon_forecaster.ASSET_TYPE_WEIGHTS 一致，便于在同一处合并。
# 仅列出与默认权重的「差异」；未列出的维度沿用默认权重。
REGIME_WEIGHTS: Dict[str, Dict[str, Dict[str, float]]] = {
    "牛市": {
        "1d": {"technical": 0.34, "sentiment": 0.22, "money_flow": 0.22},
        "5d": {"technical": 0.22, "money_flow": 0.18, "sentiment": 0.14},
        "1M": {"technical": 0.18, "money_flow": 0.10, "broker": 0.20, "valuation": 0.16},
    },
    "熊市": {
        # 动量类大幅下调，防御/宏观/估值上调
        "1d": {"technical": 0.12, "sentiment": 0.10, "money_flow": 0.10,
               "macro": 0.18, "valuation": 0.12, "policy": 0.14},
        "5d": {"technical": 0.10, "money_flow": 0.08, "sentiment": 0.08,
               "valuation": 0.18, "macro": 0.18, "policy": 0.16, "broker": 0.14},
        "1M": {"valuation": 0.26, "macro": 0.20, "policy": 0.18,
               "broker": 0.16, "technical": 0.06, "money_flow": 0.04},
        "3M": {"valuation": 0.26, "policy": 0.24, "macro": 0.22,
               "broker": 0.14, "technical": 0.04},
        "6M": {"valuation": 0.28, "policy": 0.26, "macro": 0.24,
               "broker": 0.12, "technical": 0.02},
    },
    "震荡": {
        # 动量折扣，估值/政策主导（均值回归环境）
        "5d": {"technical": 0.12, "money_flow": 0.10, "valuation": 0.16,
               "policy": 0.14, "broker": 0.14},
        "1M": {"valuation": 0.24, "policy": 0.16, "broker": 0.18,
               "technical": 0.10, "macro": 0.14},
        "3M": {"valuation": 0.26, "policy": 0.22, "macro": 0.20,
               "broker": 0.16, "technical": 0.06},
    },
}

# 非牛市对动量类信号的得分折扣（保守：仅缩放，不翻号）
# 熊市动量衰减更狠；震荡温和衰减。
MOMENTUM_DAMPING: Dict[str, float] = {
    "牛市": 1.0,
    "熊市": 0.5,     # 动量信号强度折半
    "震荡": 0.7,
}

# 激进模式：熊市动量信号反转（均值回归）。仅 flip_momentum=True 时启用。
MOMENTUM_FLIP: Dict[str, float] = {
    "牛市": 1.0,
    "熊市": -0.6,    # 翻号并缩放
    "震荡": 0.4,     # 不翻号但大幅衰减
}


class RegimeOverlay:
    """体制条件化权重叠加器。"""

    @staticmethod
    def weights_for(regime: Optional[str], horizon: str) -> Optional[Dict[str, float]]:
        """取某体制某周期的权重覆盖。regime=None/未知 → None（沿用默认）。"""
        if not regime or regime not in REGIME_WEIGHTS:
            return None
        return REGIME_WEIGHTS[regime].get(horizon)

    @staticmethod
    def apply_regime_weights(
        default_weights: Dict[str, float],
        regime: Optional[str],
        horizon: str,
    ) -> Dict[str, float]:
        """把体制权重并入默认权重（体制覆盖优先），重新归一化。

        regime=None → 返回 default_weights 副本（不变）。
        """
        if not regime or regime not in REGIME_WEIGHTS:
            return dict(default_weights)
        overlay = REGIME_WEIGHTS[regime].get(horizon)
        if not overlay:
            return dict(default_weights)
        merged = dict(default_weights)
        merged.update(overlay)   # 体制覆盖
        # 归一化（保证和为 1）
        tot = sum(merged.values())
        if tot > 0:
            merged = {k: v / tot for k, v in merged.items()}
        return merged

    @staticmethod
    def momentum_dampening(
        score: float, dimension: str, regime: Optional[str],
        flip_momentum: bool = False,
    ) -> float:
        """对动量类信号按体制折扣/反转。

        - regime=None 或牛市 → 原样返回（向后兼容）
        - 非牛市的动量类维度 → 按 MOMENTUM_DAMPING 折扣（默认）
          flip_momentum=True 时按 MOMENTUM_FLIP（熊市翻号）
        - 非动量类维度 → 原样返回
        """
        if not regime or regime == "牛市" or regime not in MOMENTUM_DAMPING:
            return score
        if dimension not in MOMENTUM_DIMS:
            return score
        factor = MOMENTUM_FLIP.get(regime, 1.0) if flip_momentum else MOMENTUM_DAMPING.get(regime, 1.0)
        return score * factor

    @staticmethod
    def confidence_adjustment(regime: Optional[str]) -> float:
        """体制对置信度的调整（熊市信号噪声大 → 降置信）。

        返回乘数 0-1。牛市/None → 1.0（不变）。
        """
        if not regime:
            return 1.0
        return {"牛市": 1.0, "熊市": 0.85, "震荡": 0.92}.get(regime, 1.0)

    @staticmethod
    def is_known_regime(regime: Optional[str]) -> bool:
        return regime in KNOWN_REGIMES


# ── 便捷：从价格序列推断体制（复用既有检测器） ──
def detect_regime_from_prices(prices) -> Optional[str]:
    """复用 scenario_simulator.detect_market_regime_from_history。

    返回 牛市/熊市/高波动/震荡市；失败 None。
    """
    try:
        from stock_researcher.quantitative_scenario_simulator import detect_market_regime_from_history
        return detect_market_regime_from_history(prices)
    except Exception:
        return None


def normalize_regime(regime: Optional[str]) -> Optional[str]:
    """把多种体制标签归一到 {牛市,熊市,震荡}。"""
    if not regime:
        return None
    r = str(regime)
    if "牛" in r or "bull" in r.lower():
        return "牛市"
    if "熊" in r or "bear" in r.lower():
        return "熊市"
    if "高波动" in r or "high" in r.lower():
        return "熊市"   # 高波动常伴下跌，归入熊市侧（保守）
    return "震荡"


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/fusion_signal_collector.py
# ══════════════════════════════════════════════════════════════════════════════
# """全维度信号归一化收集器 (v4.0.0 新增)
#
# 对给定个股/板块，从 10 个维度收集归一化信号（-100 ~ +100），
# 输出统一 SignalBundle 供多周期预测编排器融合。
#
# 维度及数据来源：
# 1. 技术面 technical    — MA/RSI/MACD/布林带/K线形态 (复用 MarketData+指标计算)
# 2. 情绪面 sentiment    — 东方财富股吧/雪球论坛情绪 (SentimentForumCrawler)
# 3. 资金面 money_flow   — 主力/北向/龙虎榜 (MoneyFlowData+SentimentEngine)
# 4. 政策面 policy       — 政策板块影响映射 (policy_crawler)
# 5. 新闻面 news         — 财联社/东财新闻关键词情感 (NewsProvider)
# 6. 券商面 broker       — 机构评级/一致预期/目标价 (broker_research) [NEW]
# 7. 估值面 valuation    — PE/PB 历史分位 (FundamentalData)
# 8. 量化面 quant_vol    — GARCH 波动率状态 (量化引擎)
# 9. 宏观面 macro        — 国际宏观风险偏好 (macro_signals) [NEW]
# 10. 量化面 quant_factor— 多因子评分 (FactorAnalyzer)
#
# 设计原则：
# - 每个维度独立 fetch + 独立 try/except，任一失败不影响其余。
# - 归一化输出 -100 ~ +100 浮点分数（正=看多，负=看空）。
# - 附带 detail 原始数据供下游推理引用。
# - 板块模式：取代表股均值聚合。
# """

import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from datetime import datetime

SKILL_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(SKILL_DIR / "scripts"))

sys.path.insert(0, str(SKILL_DIR / "pkg"))


@dataclass
class DimensionSignal:
    """单维度信号"""
    dimension: str       # 维度名
    score: float         # -100 ~ +100
    direction: str       # "看多"/"看空"/"中性"
    detail: Dict = field(default_factory=dict)
    weight: float = 0.1  # 默认融合权重（会被 horizon-specific 覆盖）
    available: bool = True
    note: str = ""


@dataclass
class SignalBundle:
    """全维度信号包"""
    target_type: str     # "stock" | "sector"
    code: str            # 股票代码 或 板块名
    name: str            # 名称
    timestamp: str
    dimensions: List[DimensionSignal] = field(default_factory=list)
    source_status: Dict[str, str] = field(default_factory=dict)

    def get_score(self, dimension: str) -> Optional[float]:
        for d in self.dimensions:
            if d.dimension == dimension and d.available:
                return d.score
        return None

    def available_dimensions(self) -> List[str]:
        return [d.dimension for d in self.dimensions if d.available]


class SignalCollector:
    """全维度信号收集器"""

    # 默认维度权重（会被各周期的 horizon weights 覆盖，这里仅作各维度本身的基准）
    DEFAULT_WEIGHTS = {
        "technical": 0.15, "sentiment": 0.12, "money_flow": 0.12,
        "policy": 0.10, "news": 0.08, "broker": 0.12,
        "valuation": 0.12, "quant_vol": 0.05, "macro": 0.10, "quant_factor": 0.04,
    }

    def __init__(self):
        self._latest_macro = None  # 缓存每次会话的宏观信号（全场共享）

    # ─── 1. 技术面 ───────────────────────────────────────
    def _collect_technical(self, kline: Dict) -> DimensionSignal:
        """基于K线计算技术综合评分"""
        closes = kline.get("closes", []) if kline else []
        if len(closes) < 20:
            return DimensionSignal("technical", 0, "中性", available=False,
                                   note="K线数据不足(需≥20日)")
        import math
        current = closes[-1]
        score = 0.0
        detail = {}

        # 均线排列
        mas = {}
        for p in [5, 10, 20, 60]:
            if len(closes) >= p:
                ma = sum(closes[-p:]) / p
                mas[f"ma{p}"] = round(ma, 2)
        ma_keys = sorted(mas.keys())
        if len(ma_keys) >= 2:
            # 多头排列检查
            bullish = all(mas[k1] > mas[k2] for k1, k2 in zip(ma_keys[:-1], ma_keys[1:]))
            bearish = all(mas[k1] < mas[k2] for k1, k2 in zip(ma_keys[:-1], ma_keys[1:]))
            if bullish:
                score += 30; detail["ma_trend"] = "多头排列"
            elif bearish:
                score -= 30; detail["ma_trend"] = "空头排列"
            else:
                detail["ma_trend"] = "交叉整理"

        # RSI (14)
        rsi = self._calc_rsi(closes, 14)
        detail["rsi14"] = round(rsi, 1)
        if rsi > 70:
            score -= 10  # 超买
        elif rsi < 30:
            score += 15  # 超卖反弹
        elif rsi > 50:
            score += 5

        # MACD
        dif, hist = self._calc_macd(closes)
        detail["macd_hist"] = round(hist, 4)
        # 阈值按价格归一（hist 是价格量纲，高价股/低价股不可比）
        rel = abs(hist) / current if current > 0 else 0
        if hist > 0:
            score += 10 if rel > 0.0005 else 5
        else:
            score -= 10 if rel > 0.0005 else 5

        # 布林带位置
        if len(closes) >= 20:
            ma20 = sum(closes[-20:]) / 20
            std20 = math.sqrt(sum((c - ma20) ** 2 for c in closes[-20:]) / 20)
            bb_pos = (current - (ma20 - 2 * std20)) / (4 * std20) if std20 > 0 else 0.5
            detail["bb_position"] = round(bb_pos, 2)
            if bb_pos < 0.1:
                score += 15
            elif bb_pos > 0.9:
                score -= 10

        # 量比
        volumes = kline.get("volumes", [])
        if len(volumes) >= 6:
            ma5 = sum(volumes[-6:-1]) / 5 if len(volumes) >= 6 else volumes[-1]
            vol_ratio = volumes[-1] / ma5 if ma5 > 0 else 1.0
            detail["vol_ratio"] = round(vol_ratio, 2)
            if vol_ratio > 2.0:
                score += 10  # 放量
            elif vol_ratio < 0.5:
                score -= 5

        score = max(-100.0, min(100.0, score))
        direction = "看多" if score > 15 else ("看空" if score < -15 else "中性")
        return DimensionSignal("technical", round(score, 1), direction,
                               detail=detail, weight=self.DEFAULT_WEIGHTS["technical"])

    @staticmethod
    def _calc_rsi(prices: List[float], period: int = 14) -> float:
        """与 core.TechnicalIndicators.calc_rsi 同口径（保留方法名兼容内部调用）"""
        from stock_researcher.core import TechnicalIndicators
        return TechnicalIndicators.calc_rsi(prices, period)

    @staticmethod
    def _calc_macd(prices: List[float]) -> Tuple[float, float]:
        if len(prices) < 26:
            return 0.0, 0.0
        def ema_series(data, n):
            k = 2.0 / (n + 1)
            out = [data[0]]
            for v in data[1:]:
                out.append(v * k + out[-1] * (1 - k))
            return out
        ema12 = ema_series(prices, 12)
        ema26 = ema_series(prices, 26)
        dif_series = [a - b for a, b in zip(ema12, ema26)]
        dea_series = ema_series(dif_series, 9)
        dif = dif_series[-1]
        return dif, dif - dea_series[-1]  # hist = DIF - DEA

    # ─── 2. 情绪面 ──────────────────────────────────────
    def _collect_sentiment(self, code: str) -> DimensionSignal:
        try:
            from stock_researcher.sentiment_sentiment_engine import UnifiedSentimentEngine
            engine = UnifiedSentimentEngine()
            report = engine.analyze_stock(code, market="cn")
            if not report.get("sources"):
                return DimensionSignal("sentiment", 0, "中性", available=False,
                                       note="舆情数据不可用(新闻/论坛/资金流均失败)")
            score = report.get("score", 0)
            forum = report.get("forum") or {}
            score = max(-100.0, min(100.0, score))
            direction = "看多" if score > 15 else ("看空" if score < -15 else "中性")
            return DimensionSignal("sentiment", round(score, 1), direction,
                                   detail={"label": report.get("label", ""),
                                           "confidence": report.get("confidence", 0),
                                           "sources": report.get("sources", []),
                                           "forum_score": forum.get("sentiment_score"),
                                           "forum_heat": forum.get("heat"),
                                           "bullish_ratio": forum.get("bullish_ratio"),
                                           "crowd_extreme": forum.get("crowd_extreme", False),
                                           "good_news_count": len(report.get("good_news", [])),
                                           "bad_news_count": len(report.get("bad_news", []))},
                                   weight=self.DEFAULT_WEIGHTS["sentiment"],
                                   note=(report.get("forum") or {}).get("note", "")[:80])
        except Exception as e:
            return DimensionSignal("sentiment", 0, "中性", available=False, note=f"情绪数据获取失败: {e}")

    # ─── 3. 资金面 ──────────────────────────────────────
    def _collect_money_flow(self, code: str, kline: Dict) -> DimensionSignal:
        try:
            from core.data_providers.stock_price import StockPriceProvider
            provider = StockPriceProvider()
            rt = provider.get(code) or {}
            main_flow = rt.get("main_net_flow", 0)
            chg_pct = rt.get("change_pct", 0)
            turnover = rt.get("turnover", 0)
            # 主力净流入评分
            if main_flow and abs(main_flow) > 0:
                score = (main_flow / 1e8) * 0.5  # 每亿流入=0.5分
            else:
                score = chg_pct * 3  # 用涨跌近似
            score = max(-100.0, min(100.0, score))
            direction = "流入" if score > 10 else ("流出" if score < -10 else "中性")
            return DimensionSignal("money_flow", round(score, 1), direction,
                                   detail={"main_net_flow": main_flow, "change_pct": chg_pct,
                                           "turnover": turnover},
                                   weight=self.DEFAULT_WEIGHTS["money_flow"])
        except Exception as e:
            # 降级：用当日涨跌近似
            chg = (kline.get("closes", [0]) or [0])[-1]
            prev = (kline.get("closes", [0, 0]) or [0, 0])[-2]
            chg_pct = (chg - prev) / prev * 100 if prev > 0 else 0
            score = chg_pct * 3
            return DimensionSignal("money_flow", round(max(-100, min(100, score)), 1),
                                   "中性", available=True,
                                   detail={"change_pct_approx": round(chg_pct, 2)},
                                   note=f"实时行情不可用({e})，以K线涨跌幅近似")

    # ─── 4. 政策面 ──────────────────────────────────────
    def _collect_policy(self, sector_hint: str = "") -> DimensionSignal:
        try:
            from scripts.policy_crawler import analyze_policy_impact, fetch_csrc_news, assess_impact
            news_list = fetch_csrc_news(limit=10) or []
            if not news_list:
                return DimensionSignal("policy", 0, "中性", available=False,
                                       note="未获取到实时政策")
            for n in news_list:
                n["impact"] = assess_impact(n.get("title", ""))
            analysis = analyze_policy_impact(news_list)
            sentiment = analysis.get("sentiment", "中性")
            smap = {"偏多": 30, "中性": 0, "偏空": -30}
            score = smap.get(sentiment, 0)
            detail = {"sentiment": sentiment}
            if sector_hint and analysis.get("sector_impact"):
                si = analysis["sector_impact"].get(sector_hint, {})
                detail["sector_impact"] = si
                if si.get("impact") == "利好":
                    score += 20
                elif si.get("impact") == "利空":
                    score -= 20
            score = max(-100.0, min(100.0, score))
            direction = "看好" if score > 10 else ("看空" if score < -10 else "中性")
            return DimensionSignal("policy", round(score, 1), direction, detail=detail,
                                   weight=self.DEFAULT_WEIGHTS["policy"])
        except Exception as e:
            return DimensionSignal("policy", 0, "中性", available=False, note=f"政策数据获取失败: {e}")

    # ─── 5. 新闻面 ──────────────────────────────────────
    def _collect_news(self, code: str) -> DimensionSignal:
        try:
            from stock_researcher.data_news import NewsData
            from stock_researcher.sentiment_news_impact import analyze_news_impact, summarize_good_news, summarize_bad_news, news_score
            news = NewsData().fetch_stock_news(code, limit=20)
            if not news:
                return DimensionSignal("news", 0, "中性", available=False,
                                       note="未检索到相关新闻")
            analyzed = analyze_news_impact(news)
            good = summarize_good_news(news, top_n=5)
            bad = summarize_bad_news(news, top_n=5)
            pos = sum(1 for a in analyzed if a["direction"] == "利好")
            neg = sum(1 for a in analyzed if a["direction"] == "利空")
            score = news_score(news)
            score = max(-100.0, min(100.0, score))
            direction = "偏多" if score > 15 else ("偏空" if score < -15 else "中性")
            return DimensionSignal("news", round(score, 1), direction,
                                   detail={"articles": len(news),
                                           "good_news_count": len(good),
                                           "bad_news_count": len(bad),
                                           "positive_hits": pos, "negative_hits": neg,
                                           "good_news": [g.get("title", "") for g in good[:3]],
                                           "bad_news": [b.get("title", "") for b in bad[:3]]},
                                   weight=self.DEFAULT_WEIGHTS["news"])
        except Exception:
            return DimensionSignal("news", 0, "中性", available=False, note="新闻数据获取失败")

    # ─── 6. 券商面 ──────────────────────────────────────
    def _collect_broker(self, code: str) -> DimensionSignal:
        try:
            from stock_researcher.research_broker_research import BrokerResearcher
            nr = BrokerResearcher(recent_days=365)
            result = nr.analyze(code, limit=30)
            score = result.get("broker_score", 0)
            direction = result.get("consensus_rating", "中性")
            return DimensionSignal("broker", round(score, 1), direction,
                                   detail={"avg_score": result.get("avg_rating_score"),
                                           "total_ratings": result.get("total_ratings"),
                                           "consensus": result.get("consensus_rating"),
                                           "target_mean": result.get("target_price", {}).get("mean")},
                                   weight=self.DEFAULT_WEIGHTS["broker"])
        except Exception as e:
            return DimensionSignal("broker", 0, "中性", available=False, note=f"券商数据: {e}")

    # ─── 7. 估值面 ──────────────────────────────────────
    def _collect_valuation(self, code: str) -> DimensionSignal:
        try:
            from stock_researcher.data_fundamental import FundamentalData
            fd = FundamentalData()
            fin = fd.get_valuation(code) or {}
            pe = fin.get("pe", 0)
            pb = fin.get("pb", 0)
            if not pe or pe <= 0:
                return DimensionSignal("valuation", 0, "中性", available=False,
                                       note="估值数据缺失")
            # 简化的估值评分：PE 15~30 为中性偏低负分, PE < 10 为正分
            if pe < 10:
                score = 40
            elif pe < 15:
                score = 20
            elif pe < 30:
                score = 0
            elif pe < 50:
                score = -15
            else:
                score = -30
            detail = {"pe": pe, "pb": pb}
            direction = "低估" if score > 15 else ("高估" if score < -15 else "中性")
            return DimensionSignal("valuation", round(score, 1), direction, detail=detail,
                                   weight=self.DEFAULT_WEIGHTS["valuation"])
        except Exception as e:
            return DimensionSignal("valuation", 0, "中性", available=False,
                                   note=f"财务数据获取失败: {e}")

    # ─── 8. 宏观面 ──────────────────────────────────────
    def _collect_macro(self) -> DimensionSignal:
        try:
            if self._latest_macro is None:
                from stock_researcher.research_macro_signals import get_macro_signals
                self._latest_macro = get_macro_signals(with_news=False)
            risk = self._latest_macro.get("global_risk_appetite", {})
            score = risk.get("score", 0)
            direction = risk.get("label", "中性")[:2]
            return DimensionSignal("macro", round(score, 1), direction,
                                   detail={"label": risk.get("label"), "confidence": risk.get("confidence"),
                                           "contributors": risk.get("contributors", [])},
                                   weight=self.DEFAULT_WEIGHTS["macro"])
        except Exception:
            return DimensionSignal("macro", 0, "中性", available=False, note="宏观数据获取失败")

    # ─── 9 & 10. 量化面 ────────────────────────────────
    def _collect_quant(self, code: str, kline: Dict) -> Dict:
        """返回 quant_vol + quant_factor 两个维度"""
        vol_signal = DimensionSignal("quant_vol", 0, "中性", available=False, note="未启用")
        factor_signal = DimensionSignal("quant_factor", 0, "中性", available=False, note="未启用")
        closes = kline.get("closes", []) if kline else []
        if len(closes) < 50:
            return {"quant_vol": vol_signal, "quant_factor": factor_signal}

        # GARCH 波动率状态
        try:
            from stock_researcher.quantitative_garch_model import GarchForecaster
            fc = GarchForecaster(auto_select=True)
            result = fc.forecast(closes, horizon=5)
            regime = fc.analyze_volatility_regime(closes)
            reg = regime.get("regime", "正常")
            # 低波动偏多，高波动偏空，极低波动中性
            score_map = {"极低波动": -5, "低波动": 15, "正常": 0, "高波动": -20, "极高波动": -40}
            score = score_map.get(reg, 0)
            vol_signal = DimensionSignal("quant_vol", round(score, 1),
                                         "看空" if score < -10 else ("看多" if score > 10 else "中性"),
                                         detail={"regime": reg, "annual_vol": result.current_vol,
                                                 "forecast_vol": result.forecast_annual_vol},
                                         weight=self.DEFAULT_WEIGHTS["quant_vol"])
        except Exception as e:
            vol_signal.note = f"GARCH不可用: {e}"

        # 多因子（真实财务指标 + 真实估值 + K线动量/波动率；取不到真实数据则不可用）
        try:
            from stock_researcher.quantitative_factor_analysis import FactorAnalyzer
            from stock_researcher.data_fundamental import FundamentalData
            fd = FundamentalData()
            raw = fd.fetch_financial_indicators(code) or {}
            rows = raw.get("data") or []
            val = fd.get_valuation(code) or {}
            if not rows or not val.get("pe"):
                raise ValueError("无真实财务/估值数据")
            latest = rows[0]
            rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
            rmu = sum(rets) / len(rets)
            rvar = sum((r - rmu) ** 2 for r in rets) / len(rets)
            stock_data = {
                "symbol": code,
                "pe": val.get("pe", 0), "pb": val.get("pb", 0),
                "roe": fd.safe_float(latest.get("ROEJQ")),
                "gross_margin": fd.safe_float(latest.get("XSMLL")),
                "debt_ratio": fd.safe_float(latest.get("ZCFZL")),
                "eps_growth": fd.safe_float(latest.get("EPSJBTZ")),
                "revenue_growth": fd.safe_float(latest.get("TOTALOPERATEREVETZ")),
                "volatility": math.sqrt(max(rvar, 0)) * (252 ** 0.5) * 100,
                "ret_20d": (closes[-1] / closes[-21] - 1) * 100 if len(closes) > 21 else None,
                "ret_60d": (closes[-1] / closes[-61] - 1) * 100 if len(closes) > 61 else None,
            }
            analyzer = FactorAnalyzer()
            reports = analyzer.score_stocks([stock_data])
            if reports:
                comp = reports[0].composite_score
                s = (comp - 50) * 1.0  # 50分→0
                factor_signal = DimensionSignal("quant_factor", round(max(-100, min(100, s)), 1),
                                                reports[0].recommendation,
                                                detail={"composite_score": comp,
                                                        "recommendation": reports[0].recommendation},
                                                weight=self.DEFAULT_WEIGHTS["quant_factor"])
        except Exception as e:
            factor_signal.note = f"因子数据不可用: {e}"
        return {"quant_vol": vol_signal, "quant_factor": factor_signal}

    # ─── 主入口 ──────────────────────────────────────────
    def collect_stock(self, code: str, kline: Optional[Dict] = None,
                       sector_hint: str = "") -> SignalBundle:
        """收集个股全维度信号"""
        code = str(code).zfill(6)
        if kline is None:
            try:
                from stock_researcher.data_market import MarketData
                kline = MarketData().fetch_history(code, days=120) or {}
            except Exception:
                kline = {}

        dimensions = [
            self._collect_technical(kline),
            self._collect_sentiment(code),
            self._collect_money_flow(code, kline),
            self._collect_policy(sector_hint),
            self._collect_news(code),
            self._collect_broker(code),
            self._collect_valuation(code),
            self._collect_macro(),
        ]
        quant_signals = self._collect_quant(code, kline)
        dimensions.append(quant_signals["quant_vol"])
        dimensions.append(quant_signals["quant_factor"])

        status = {d.dimension: ("ok" if d.available else "degraded") for d in dimensions}
        return SignalBundle(
            target_type="stock", code=code, name="",
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            dimensions=dimensions, source_status=status,
        )

    def collect_sector(self, sector_name: str, codes: List[str]) -> SignalBundle:
        """板块信号 = 代表股 signal bundle 均值聚合"""
        bundles = []
        for c in codes[:5]:  # 最多5只代表股
            try:
                bundles.append(self.collect_stock(c, sector_hint=sector_name))
            except Exception:
                continue
        if not bundles:
            return SignalBundle("sector", sector_name, sector_name,
                                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                source_status={"error": "无代表股数据"})

        # 按维度聚合
        dim_names = list(self.DEFAULT_WEIGHTS.keys())
        merged = []
        for dn in dim_names:
            entries = []
            for b in bundles:
                for d in b.dimensions:
                    if d.dimension == dn and d.available:
                        entries.append(d)
            if entries:
                avg_score = sum(d.score for d in entries) / len(entries)
                merged.append(DimensionSignal(dn, round(avg_score, 1),
                                              "看多" if avg_score > 15 else ("看空" if avg_score < -15 else "中性"),
                                              available=True, weight=self.DEFAULT_WEIGHTS[dn],
                                              note=f"基于{len(entries)}只代表股"))
            else:
                merged.append(DimensionSignal(dn, 0, "中性", available=False))
        return SignalBundle("sector", sector_name, sector_name,
                            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            dimensions=merged,
                            source_status={d.dimension: ("ok" if d.available else "degraded")
                                           for d in merged})


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/fusion_multi_horizon_forecaster.py
# ══════════════════════════════════════════════════════════════════════════════
# """多周期预测编排器 (v4.0.0 新增)
#
# 对个股或板块，融合 10 维信号，按 1日/3日/5日/1月/1季 五个周期
# 输出统一 ForecastResult：涨跌方向 + 涨跌幅度 + 百分位置信区间 + 推演说明。
#
# 融合权重按周期特异：
# - 短期(1d/3d): 技术 + 情绪 + 资金 + 新闻 + 量化(短期) 主导
# - 中期(5d/1M): 技术 + 资金 + 券商 + 估值 + 政策 均衡
# - 长期(1Q): 估值 + 券商 + 政策 + 历史 + 宏观 主导
#
# 权重源优先级：
# 1. data/evolution/weights.json（进化模块产出）
# 2. 硬编码默认值（内置后备）
#
# 输出 ForecastResult 必含：
# - direction（看多/看空/震荡）
# - predicted_pct（预测涨跌幅度%）
# - p10/p50/p90（蒙特卡洛模拟的 80% 置信区间）
# - confidence（综合置信度 0~1）
# - top_drivers（贡献最大的信号维度+理由）
# - risk_factors（主要风险因素）
# - narrative（推演说明：一段可读的自然语言解释）
# """

import json
import random

# 预测周期定义（v7.0 新增 3M/6M 长周期）
HORIZONS = {"1d": 1, "3d": 3, "5d": 5, "1M": 22, "3M": 63, "6M": 126, "1Q": 66}

# ── 默认逐周期权重（若 evolution/weights.json 不存在）───────
# 短期(1d/3d): 技术面主导 + 情绪/资金 + 量化波动
# 中期(5d/1M): 均衡混合 技术+资金+券商+估值+政策
# 长期(1Q/3M/6M): 估值+券商+政策+宏观主导
DEFAULT_HORIZON_WEIGHTS = {
    "1d": {
        "technical": 0.30, "sentiment": 0.20, "money_flow": 0.20,
        "news": 0.10, "quant_vol": 0.10, "macro": 0.05, "policy": 0.03,
        "valuation": 0.02,
    },
    "3d": {
        "technical": 0.25, "sentiment": 0.18, "money_flow": 0.18,
        "news": 0.10, "quant_vol": 0.08, "macro": 0.08,
        "broker": 0.05, "policy": 0.05, "valuation": 0.03,
    },
    "5d": {
        "technical": 0.18, "money_flow": 0.15, "sentiment": 0.12,
        "broker": 0.12, "valuation": 0.10, "policy": 0.10,
        "news": 0.08, "macro": 0.08, "quant_vol": 0.05, "quant_factor": 0.02,
    },
    "1M": {
        "valuation": 0.20, "broker": 0.18, "technical": 0.15,
        "policy": 0.12, "macro": 0.10, "money_flow": 0.08,
        "sentiment": 0.07, "quant_factor": 0.05, "news": 0.05,
    },
    "1Q": {
        "valuation": 0.25, "broker": 0.20, "policy": 0.15,
        "macro": 0.12, "technical": 0.10, "quant_factor": 0.08,
        "money_flow": 0.05, "sentiment": 0.03, "news": 0.02,
    },
    # v7.0 新增：3个月（63交易日）和6个月（126交易日）
    "3M": {
        "valuation": 0.22, "policy": 0.20, "macro": 0.18,
        "broker": 0.15, "technical": 0.10, "quant_factor": 0.08,
        "money_flow": 0.04, "sentiment": 0.02, "news": 0.01,
    },
    "6M": {
        "valuation": 0.25, "policy": 0.22, "macro": 0.20,
        "broker": 0.15, "technical": 0.08, "quant_factor": 0.05,
        "money_flow": 0.03, "sentiment": 0.01, "news": 0.01,
    },
}

# v7.0 资产类型特定权重覆盖（指数/商品/基金）
ASSET_TYPE_WEIGHTS = {
    "index": {
        "1M": {"macro": 0.25, "policy": 0.22, "valuation": 0.18,
               "technical": 0.15, "broker": 0.10, "sentiment": 0.05,
               "money_flow": 0.05},
        "3M": {"policy": 0.28, "macro": 0.25, "valuation": 0.20,
               "broker": 0.12, "technical": 0.10, "sentiment": 0.05},
        "6M": {"policy": 0.30, "macro": 0.28, "valuation": 0.22,
               "broker": 0.10, "technical": 0.05, "sentiment": 0.05},
    },
    "commodity": {
        "1d": {"technical": 0.25, "sentiment": 0.10, "money_flow": 0.15,
               "macro": 0.20, "quant_vol": 0.15, "news": 0.10, "policy": 0.05},
        "5d": {"macro": 0.30, "technical": 0.20, "money_flow": 0.15,
               "policy": 0.15, "sentiment": 0.10, "news": 0.10},
        "1M": {"macro": 0.35, "policy": 0.20, "technical": 0.15,
               "money_flow": 0.10, "valuation": 0.10, "sentiment": 0.10},
    },
    "fund": {
        "5d": {"technical": 0.15, "sentiment": 0.15, "valuation": 0.20,
               "macro": 0.20, "policy": 0.15, "quant_factor": 0.15},
        "1M": {"valuation": 0.30, "macro": 0.25, "policy": 0.15,
               "quant_factor": 0.15, "sentiment": 0.10, "technical": 0.05},
    },
}

# 信号方向中文描述
DIRECTION_LABELS = {
    True: {"看多": "看多", "看空": "看空", "中性": "震荡"},
    False: {"positive": "积极", "negative": "消极", "neutral": "中性"},
}


@dataclass
class ForecastResult:
    """单周期预测结果"""
    horizon: str               # "1d"/"3d"/"5d"/"1M"/"1Q"
    horizon_days: int          # 对应交易日数
    direction: str             # "看多"/"看空"/"震荡"/"分歧偏多"/"分歧偏空"/"分歧"
    predicted_pct: float       # 预测涨跌幅度 %
    p10: float                 # 蒙特卡洛 10% 分位数（80%区间下界）
    p50: float                 # 中位数
    p90: float                 # 90% 分位数（80%区间上界）
    prob_up: float             # 上涨概率 %
    confidence: float          # 综合置信度 0~1
    composite_score: float     # 融合得分 -100~+100
    top_drivers: List[Dict]    # [{"dimension":"券商面","contribution":+25,"reason":"一致买入"},...]
    risk_factors: List[str]    # 风险因素
    narrative: str             # 推演说明（自然语言）
    # v9.0 增量字段（默认空，向后兼容）
    regime: Optional[str] = None          # 预测时所处市场体制
    consensus: Optional[Dict] = None      # 信号共识度
    scenario: Optional[Dict] = None       # 宏观情景（概率加权）
    # v17.1 增量：数据不足时弃权（铁律②，不输出占位概率），向后兼容
    abstain: bool = False
    quality: str = "estimated"


@dataclass
class MultiHorizonForecast:
    """多周期预测结果集"""
    target_type: str           # "stock"|"sector"|"index"|"commodity"|"fund"
    asset_type: str = "stock"  # v7.0: 资产类型标识
    code: str = ""
    name: str = ""
    timestamp: str = ""
    horizons: Dict[str, ForecastResult] = field(default_factory=dict)
    signal_summary: Dict = field(default_factory=dict)
    source_status: Dict[str, str] = field(default_factory=dict)
    # v9.0 增量
    regime: Optional[str] = None          # 整体市场体制（自上而下）


class MultiHorizonForecaster:
    """多周期预测编排器"""

    def __init__(self, seed: int = None):
        # 独立随机源，不污染全局 random 状态
        self._rng = random.Random(seed)
        # 加载进化权重（若存在）
        self._weights = self._load_weights()
        self._collector = SignalCollector()

    def _load_weights(self) -> Dict[str, Dict[str, float]]:
        """从 data/evolution/weights.json 读取自定义权重，否则用默认"""
        wfile = SKILL_DIR / "data" / "evolution" / "weights.json"
        if wfile.exists():
            try:
                with open(wfile, "r", encoding="utf-8") as f:
                    custom = json.load(f)
                if isinstance(custom, dict) and all(
                    isinstance(v, dict) for v in custom.values()
                ):
                    return custom
            except Exception:
                pass
        return DEFAULT_HORIZON_WEIGHTS

    def _make_reason(self, d: DimensionSignal) -> str:
        """从维度信号提取有效的理由文本"""
        # 优先取最有趣的详情字段
        detail = d.detail
        if detail:
            for key in ("ma_trend", "rsi14", "label", "regime", "bullish_ratio",
                        "consensus", "avg_score", "articles", "composite_score", "pe"):
                v = detail.get(key)
                if v is not None and v != "" and v != 0:
                    if isinstance(v, float):
                        v = round(v, 1)
                    return f"{d.direction}({d.dimension}面,{key}={v})"
        # 回退
        if d.note:
            return d.note[:40]
        return f"{d.direction}({d.dimension}面)"

    def _fuse_scores(
        self, bundle: SignalBundle, horizon: str, asset_type: str = "stock",
        regime: Optional[str] = None,
    ) -> Tuple[List[DimensionSignal], float, float, List[str]]:
        """按 horizon 权重融合，返回 (入选信号列表, 综合得分, 置信, 风险)

        v7.0: 支持 asset_type 特定权重覆盖（index/commodity/fund）
        v9.0: 支持 regime 体制条件化权重 + 动量折扣（regime=None 时行为不变）
        """
        # 优先加载资产类型特定权重，其次通用权重
        hw = None
        if asset_type in ASSET_TYPE_WEIGHTS:
            asset_cfg = ASSET_TYPE_WEIGHTS[asset_type]
            hw = asset_cfg.get(horizon)
        if hw is None:
            hw = self._weights.get(horizon, DEFAULT_HORIZON_WEIGHTS.get(horizon, {}))
        # v9.0: 体制权重叠加（regime=None 时不变）
        if regime:
            try:
                hw = RegimeOverlay.apply_regime_weights(hw, regime, horizon)
            except Exception:
                pass
        if not hw:
            dims = [d for d in bundle.dimensions if d.available]
            if not dims:
                return [], 0, 0.1, ["无可用信号"]
            avg = sum(d.score for d in dims) / len(dims)
            return dims, avg, 0.3, []

        # 只使用本周期有权重的维度
        used: List[DimensionSignal] = []
        total_w = 0.0
        for d in bundle.dimensions:
            w = hw.get(d.dimension, 0)
            if w > 0 and d.available:
                used.append(d)
                total_w += w

        if not used or total_w == 0:
            return [], 0, 0.1, ["该周期无有效信号维度"]

        # 加权融合（v9.0: 体制对动量类信号折扣）
        composite = 0.0
        for d in used:
            w = hw.get(d.dimension, 0)
            score = d.score
            if regime:
                try:
                    score = RegimeOverlay.momentum_dampening(score, d.dimension, regime)
                except Exception:
                    pass
            composite += score * w / total_w

        # 置信度 = (1 - 离散度惩罚) × 信号覆盖率（可用维度数 / 全部10维）
        if len(used) > 1:
            dispersion = sum(abs(d.score - composite) for d in used) / len(used)
            base = 1.0 - (dispersion / 100 * 0.5)
        else:
            base = 0.4
        coverage = len(used) / 10.0
        confidence = base * coverage
        confidence = max(0.15, min(0.95, confidence))

        # 风险因素
        risks = []
        if composite < -20:
            risks.append("综合信号偏空")
        for d in used:
            if d.score < -50:
                risks.append(f"{d.dimension}面信号极弱({d.score:.0f})")
        if len(used) < 3:
            risks.append(f"可用信号维度仅{len(used)}个，置信有限")
        return used, round(composite, 1), round(confidence, 3), risks

    def _monte_carlo(
        self, prices: List[float], horizon_days: int, sims: int = 500,
        composite: float = 0.0,
    ) -> Tuple[float, float, float, float, float]:
        """蒙特卡洛模拟：返回 (predicted_pct, p10, p50, p90, prob_up)

        融合信号 composite(-100~+100) 映射为日收益 μ 的调整项：
        mu_adj = mu + clamp(composite/100 * 0.5, ±0.25) * sigma，
        调整上限 ±0.25σ/日，避免信号主导淹没历史波动结构。
        """
        if len(prices) < 30:
            # 数据不足，简单趋势外推
            if len(prices) > 1:
                chg = (prices[-1] / prices[0] - 1) / len(prices)**0.5 * horizon_days**0.5 * 100
                lo, hi = sorted((chg * 0.5, chg * 1.5))
                return round(chg, 2), round(lo, 2), round(chg, 2), round(hi, 2), 50
            return 0, -2, 0, 2, 50

        # 日收益率统计
        returns = [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]
        mu = sum(returns) / len(returns)
        variance = sum((r - mu) ** 2 for r in returns) / len(returns)
        sigma = math.sqrt(max(variance, 1e-12))

        # 融合信号 → μ 调整（封上限 ±0.25σ）
        adj = max(-0.25, min(0.25, composite / 100 * 0.5))
        mu_adj = mu + adj * sigma

        # 模拟 horizon_days 个交易日
        results = []
        for _ in range(sims):
            price = 1.0
            for _ in range(horizon_days):
                price *= (1 + self._rng.gauss(mu_adj, sigma))
            results.append(price - 1.0)  # 收益率

        results.sort()
        n = len(results)
        predicted_pct = sum(results) / n * 100
        p10 = results[int(n * 0.1)] * 100
        p50 = results[n // 2] * 100
        p90 = results[int(n * 0.9)] * 100
        prob_up = sum(1 for r in results if r > 0) / n * 100

        return round(predicted_pct, 2), round(p10, 2), round(p50, 2), round(p90, 2), round(prob_up, 1)

    def _generate_narrative(
        self, horizon: str, result: ForecastResult,
        used_dimensions: List[DimensionSignal]
    ) -> str:
        """生成推演说明"""
        hlabel = {"1d": "下一个交易日", "3d": "未来3个交易日",
                  "5d": "未来一周", "1M": "未来一个月", "1Q": "未来一个季度"}
        period = hlabel.get(horizon, horizon)

        # 按归一化贡献 |score×权重| 排序
        hw = self._weights.get(horizon, DEFAULT_HORIZON_WEIGHTS.get(horizon, {}))
        tw = sum(hw.get(d.dimension, 0) for d in used_dimensions) or 1
        dims_sorted = sorted(
            used_dimensions,
            key=lambda d: abs(d.score * hw.get(d.dimension, 0) / tw),
            reverse=True,
        )
        top_dimensions = dims_sorted[:4]

        parts = [f"{period}，"]

        if result.direction == "看多":
            parts.append("综合信号偏多，")
        elif result.direction == "看空":
            parts.append("综合信号偏空，")
        elif result.direction == "分歧偏多":
            parts.append("信号看多但历史动量不配合（分歧偏多），")
        elif result.direction == "分歧偏空":
            parts.append("信号看空但历史动量偏强（分歧偏空），")
        else:
            parts.append("信号分化，方向不明确，")

        # 关键驱动
        drivers_text = []
        for d in top_dimensions:
            dname = {"technical": "技术", "sentiment": "情绪", "money_flow": "资金",
                     "policy": "政策", "news": "新闻", "broker": "券商",
                     "valuation": "估值", "macro": "宏观",
                     "quant_vol": "量化波动率", "quant_factor": "量化因子"}.get(d.dimension, d.dimension)
            drivers_text.append(f"{dname}面{'+' if d.score > 0 else ''}{d.score:.0f}分")
        parts.append("、".join(drivers_text[:3]) + "；")

        parts.append(f"蒙特卡洛{horizon}模拟显示{result.prob_up:.0f}%概率上涨，"
                     f"预期涨跌幅{result.predicted_pct:+.2f}%，"
                     f"80%置信区间为{result.p10:+.2f}%至{result.p90:+.2f}%。")

        if result.risk_factors:
            parts.append("注意风险：" + "；".join(result.risk_factors[:2]) + "。")

        parts.append(f"综合置信度{result.confidence:.0%}。")
        return "".join(parts)

    @staticmethod
    def _kline_to_ohlcv(kline):
        """v8.0: 把 kline dict（dates/opens/highs/lows/closes/volumes）转 OHLCV 列表。"""
        if not kline or not kline.get("closes"):
            return []
        closes = kline.get("closes", [])
        opens = kline.get("opens", []) or closes
        highs = kline.get("highs", []) or closes
        lows = kline.get("lows", []) or closes
        volumes = kline.get("volumes", []) or [0] * len(closes)
        out = []
        for i in range(len(closes)):
            out.append({
                "open": opens[i] if i < len(opens) else closes[i],
                "high": highs[i] if i < len(highs) else closes[i],
                "low": lows[i] if i < len(lows) else closes[i],
                "close": closes[i],
                "volume": volumes[i] if i < len(volumes) else 0,
            })
        return out

    def _ml_overlay(self, fr: ForecastResult, kline) -> ForecastResult:
        """v8.0: 短期(1d/3d/5d)ML 叠加 — 有 sklearn 时把 ML 概率与 MC prob_up 按 0.4/0.6 混合。
        任何异常/缺依赖都静默降级返回原结果（不改变融合链路行为）。"""
        if fr.horizon not in ("1d", "3d", "5d"):
            return fr
        try:
            from stock_researcher.quantitative_ml_predictor import ml_available
            if not ml_available():
                return fr
            from stock_researcher.quantitative_ml_predictor import MultiHorizonMLPredictor
            ohlcv = self._kline_to_ohlcv(kline)
            if len(ohlcv) < 60:
                return fr
            mres = MultiHorizonMLPredictor(model_type="randomforest").train_and_predict(ohlcv)
            if not isinstance(mres, dict) or fr.horizon not in mres:
                return fr
            m = mres[fr.horizon]
            ml_up = m.get("prob_up")
            ml_conf = m.get("confidence", 0.0)
            if ml_up is None:
                return fr
            ml_up_pct = ml_up * 100.0 if ml_up <= 1.0 else float(ml_up)
            # 仅当 ML 置信度高且方向分歧明显时才改写（避免低置信噪声）
            if ml_conf >= 0.5 and abs(ml_up_pct - fr.prob_up) > 15:
                fr.prob_up = round(0.6 * fr.prob_up + 0.4 * ml_up_pct, 1)
                if fr.prob_up > 55:
                    fr.direction = "看多"
                elif fr.prob_up < 45:
                    fr.direction = "看空"
                else:
                    fr.direction = "震荡"
                fr.narrative += f"｜ML叠加↑(prob_up→{fr.prob_up:.0f}%, conf={ml_conf:.2f})"
        except Exception:
            pass
        return fr

    def _track_predictions(self, target_type: str, code, hresults) -> None:
        """v8.0: 接通进化闭环（PredictionTracker）— 默认关闭，track=True 时启用。"""
        try:
            from stock_researcher.evolution_prediction_tracker import PredictionTracker
            t = PredictionTracker()
            for h, fr in (hresults or {}).items():
                if isinstance(fr, ForecastResult):
                    t.new_record(target_type, str(code), h, "multi_horizon_forecaster",
                                 fr.direction, fr.predicted_pct, fr.confidence)
        except Exception:
            pass

    def _forecast_from_bundle(
        self, bundle: SignalBundle, prices: List[float],
        horizons: List[str] = None, kline=None, regime: Optional[str] = None,
    ) -> Dict[str, ForecastResult]:
        """从 SignalBundle 生成所有周期的 ForecastResult

        v9.0: regime 非 None 时启用体制条件化融合（权重+动量折扣+置信调整）。
        """
        horizons = horizons or list(HORIZONS.keys())
        results = {}

        # v9.0: 体制下的信号共识度（一次性，供各周期置信调整复用）
        consensus_dict = None
        if regime:
            try:
                cons = SignalConsensus().compute(bundle.dimensions)
                consensus_dict = {
                    "label": cons.label, "consensus_score": cons.consensus_score,
                    "dispersion": cons.dispersion,
                    "confidence_multiplier": cons.confidence_multiplier,
                }
            except Exception:
                pass

        for h in horizons:
            horizon_days = HORIZONS[h]

            # 融合得分（v9.0: 传入 regime）
            used, composite, conf_fusion, risks = self._fuse_scores(
                bundle, h, regime=regime,
            )

            # 蒙特卡洛（融合得分以 μ 调整项进入模拟）
            if prices and len(prices) >= 20:
                pred_pct, p10, p50, p90, prob_up = self._monte_carlo(
                    prices, horizon_days, sims=500, composite=composite
                )
            else:
                # 无价格数据：仅用融合得分推断
                pred_pct = composite * 0.1  # 简单缩放
                lo, hi = sorted((pred_pct * 0.7, pred_pct * 1.3))
                p10, p50, p90 = lo, pred_pct, hi
                prob_up = 50

            # 铁律②：价格历史不足30点时弃权，不输出占位概率/幅度。
            data_insufficient = not prices or len(prices) < 30
            # 方向判定（综合融合得分 + MC结果，当两者矛盾时标注"分歧"）
            mc_bullish = prob_up > 55
            signal_bullish = composite > 10
            signal_bearish = composite < -10

            if signal_bullish and mc_bullish:
                direction = "看多"
            elif signal_bearish and not mc_bullish:
                direction = "看空"
            elif signal_bullish and not mc_bullish:
                direction = "分歧偏多"  # 信号看多但动量/趋势不配合
            elif signal_bearish and mc_bullish:
                direction = "分歧偏空"
            elif abs(composite) <= 10:
                direction = "震荡"
            else:
                direction = "分歧"
            if data_insufficient:
                direction = "数据不足"
                pred_pct = p10 = p50 = p90 = 0.0
                prob_up = 0.0
                risks.append("价格历史不足30点，预测弃权：不输出有效方向概率与区间")

            # MC 置信度：预测幅度越小越可信，并随区间宽度惩罚（长周期区间宽 → 置信降）
            if prices and len(prices) >= 30:
                width_penalty = max(0.5, 1.0 - (p90 - p10) / 60)
                mc_conf = 0.6 * max(0.1, 1.0 - abs(pred_pct) / 20) * width_penalty
            else:
                mc_conf = 0.3
            confidence = round(max(0.1, min(0.95, conf_fusion * 0.6 + mc_conf * 0.4)), 3)

            # v9.0: 体制 + 共识度对置信度的调整（regime=None 时不变）
            if regime:
                try:
                    confidence *= RegimeOverlay.confidence_adjustment(regime)
                    if consensus_dict:
                        confidence *= consensus_dict["confidence_multiplier"]
                    confidence = round(max(0.1, min(0.95, confidence)), 3)
                except Exception:
                    pass

            # 驱动因素（按归一化贡献 |score×权重| 排序）
            hw = self._weights.get(h, DEFAULT_HORIZON_WEIGHTS.get(h, {}))
            tw = sum(hw.get(d.dimension, 0) for d in used) or 1

            def _contrib(d: DimensionSignal) -> float:
                return d.score * hw.get(d.dimension, 0) / tw

            dims_sorted = sorted(used, key=lambda d: abs(_contrib(d)), reverse=True)
            top_drivers = [
                {
                    "dimension": d.dimension,
                    "contribution": round(_contrib(d), 1),
                    "reason": self._make_reason(d),
                }
                for d in dims_sorted[:4]
            ]

            if data_insufficient:
                confidence = round(min(confidence, 0.30), 3)
            fr = ForecastResult(
                horizon=h, horizon_days=horizon_days, direction=direction,
                predicted_pct=pred_pct, p10=p10, p50=p50, p90=p90,
                prob_up=prob_up, confidence=confidence, composite_score=composite,
                top_drivers=top_drivers, risk_factors=risks[:3],
                narrative="",
                regime=regime, consensus=consensus_dict,
                abstain=data_insufficient,
                quality="insufficient" if data_insufficient else "estimated",
            )
            if fr.abstain:
                fr.narrative = f"{h} 价格历史不足，预测弃权；不输出方向概率与区间，仅观察。"
            else:
                fr.narrative = self._generate_narrative(h, fr, used)
            # v8.0: 短期 ML 叠加（有 sklearn 时生效，否则 no-op）
            if kline is not None:
                fr = self._ml_overlay(fr, kline)
            results[h] = fr

        return results

    # ─── 个股预测 ────────────────────────────────────────
    def forecast_stock(
        self, code: str, kline: Dict = None, horizons: List[str] = None,
        track: bool = False, regime: Optional[str] = None,
    ) -> MultiHorizonForecast:
        """个股多周期预测。

        v8.0: track=True 时写入 PredictionTracker 接通进化闭环。
        v9.0: regime 启用体制条件化预测。
              regime=None（默认）→ 行为与 v8.0 完全一致（向后兼容）；
              regime="auto"     → 从价格历史自动检测体制（牛/熊/震荡）；
              regime="牛市"/"熊市"/"震荡" → 显式指定体制。
        """
        bundle = self._collector.collect_stock(code, kline)
        prices = kline.get("closes", []) if kline else []
        if not prices:
            try:
                from stock_researcher.data_market import MarketData
                kline = MarketData().fetch_history(code, days=120) or {}
                prices = kline.get("closes", [])
            except Exception:
                prices = []

        # v9.0: 体制检测（仅 regime="auto" 时）
        effective_regime = regime
        if regime == "auto":
            effective_regime = self._detect_regime(prices)

        hresults = self._forecast_from_bundle(
            bundle, prices, horizons, kline=kline, regime=effective_regime,
        )
        if track:
            self._track_predictions("stock", code, hresults)
        name = ""
        try:
            from core.data_providers.stock_price import StockPriceProvider
            name = StockPriceProvider().get(str(code).zfill(6)).get("name", "") or ""
        except Exception:
            pass
        return MultiHorizonForecast(
            target_type="stock", code=code, name=name,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            horizons=hresults,
            signal_summary={d.dimension: d.score for d in bundle.dimensions if d.available},
            source_status=bundle.source_status,
            regime=effective_regime,
        )

    def _detect_regime(self, prices: List[float]) -> Optional[str]:
        """v9.0: 从价格序列推断体制（复用 scenario_simulator 检测器 + 归一）。"""
        if not prices or len(prices) < 60:
            return None
        try:
            raw = detect_regime_from_prices(prices)
            return normalize_regime(raw)
        except Exception:
            return None

    # ─── 板块预测 ────────────────────────────────────────
    def forecast_sector(
        self, sector_name: str, codes: List[str], horizons: List[str] = None,
        track: bool = False
    ) -> MultiHorizonForecast:
        """板块多周期预测（取代表股信号均值 + 代表性最相关的K线）"""
        bundle = self._collector.collect_sector(sector_name, codes)

        # 取第一只代表股的价格做 MC（板块指数本身不直接有K线）
        prices = []
        kline = None
        if codes:
            try:
                from stock_researcher.data_market import MarketData
                kline = MarketData().fetch_history(codes[0], days=120) or {}
                prices = kline.get("closes", [])
            except Exception:
                pass

        hresults = self._forecast_from_bundle(bundle, prices, horizons, kline=kline)
        if track:
            self._track_predictions("sector", sector_name, hresults)
        return MultiHorizonForecast(
            target_type="sector", code=sector_name, name=sector_name,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            horizons=hresults,
            signal_summary={d.dimension: d.score for d in bundle.dimensions if d.available},
            source_status=bundle.source_status,
        )

    # ─── v7.0 统一资产预测 ─────────────────────────────────
    def forecast_asset(
        self, code: str, asset_type: str = "stock",
        name: str = "", horizons: List[str] = None,
        prices: List[float] = None, track: bool = False,
    ) -> MultiHorizonForecast:
        """
        统一资产多周期预测（v7.0 新增；v8.0 支持 ML overlay + 进化闭环 track）。

        支持四种资产类型：
          - "stock": 个股（默认，走 forecast_stock）
          - "index": 指数（走宏观+政策+估值主导权重）
          - "commodity": 商品（走宏观+技术主导权重）
          - "fund": 基金（走估值+宏观+政策主导权重）

        Args:
            code: 资产代码
            asset_type: "stock"|"index"|"commodity"|"fund"
            name: 资产名称（可选）
            horizons: 预测周期列表（默认全部）
            prices: 历史价格序列（可选，用于蒙特卡洛）
            track: v8.0 是否写入 PredictionTracker（进化闭环，默认关）

        Returns:
            MultiHorizonForecast
        """
        horizons = horizons or list(HORIZONS.keys())

        # 按资产类型选择信号采集方式
        if asset_type == "stock":
            bundle = self._collector.collect_stock(code)
        elif asset_type in ("index", "commodity"):
            # 指数/商品走通用信号采集（禁用不适用维度）
            bundle = self._collector.collect_stock(code)
        elif asset_type == "fund":
            bundle = self._collector.collect_stock(code)
        else:
            bundle = self._collector.collect_stock(code)

        # 获取价格序列（v8.0: 保留 kline 供 ML overlay 使用）
        kline = None
        if prices is None:
            try:
                from stock_researcher.data_market import MarketData
                kline = MarketData().fetch_history(code, days=250) or {}
                prices = kline.get("closes", [])
            except Exception:
                try:
                    from stock_researcher.data_global_market import fetch_global_kline
                    kline = fetch_global_kline(code, days=250)
                    prices = [k["close"] for k in kline] if kline else []
                except Exception:
                    prices = []

        # 按资产类型融合权重进行预测
        hresults = {}
        for h in horizons:
            horizon_days = HORIZONS[h]
            used, composite, conf_fusion, risks = self._fuse_scores(
                bundle, h, asset_type=asset_type
            )
            if prices and len(prices) >= 20:
                pred_pct, p10, p50, p90, prob_up = self._monte_carlo(
                    prices, horizon_days, sims=500, composite=composite
                )
            else:
                pred_pct = composite * 0.1
                lo, hi = sorted((pred_pct * 0.7, pred_pct * 1.3))
                p10, p50, p90 = lo, pred_pct, hi
                prob_up = 50

            # 方向判定
            mc_bullish = prob_up > 55
            signal_bullish = composite > 10
            signal_bearish = composite < -10
            if signal_bullish and mc_bullish:
                direction = "看多"
            elif signal_bearish and not mc_bullish:
                direction = "看空"
            elif signal_bullish and not mc_bullish:
                direction = "分歧偏多"
            elif signal_bearish and mc_bullish:
                direction = "分歧偏空"
            elif abs(composite) <= 10:
                direction = "震荡"
            else:
                direction = "分歧"

            if prices and len(prices) >= 30:
                width_penalty = max(0.5, 1.0 - (p90 - p10) / 80)
                mc_conf = 0.6 * max(0.1, 1.0 - abs(pred_pct) / 25) * width_penalty
            else:
                mc_conf = 0.3
            confidence = round(max(0.1, min(0.95, conf_fusion * 0.6 + mc_conf * 0.4)), 3)

            # 驱动因素
            hw = self._weights.get(h, DEFAULT_HORIZON_WEIGHTS.get(h, {}))
            if asset_type in ASSET_TYPE_WEIGHTS:
                asset_cfg = ASSET_TYPE_WEIGHTS[asset_type]
                if h in asset_cfg:
                    hw = {**hw, **asset_cfg[h]}
            tw = sum(hw.get(d.dimension, 0) for d in used) or 1

            def _contrib(d): return d.score * hw.get(d.dimension, 0) / tw
            dims_sorted = sorted(used, key=lambda d: abs(_contrib(d)), reverse=True)
            top_drivers = [
                {"dimension": d.dimension, "contribution": round(_contrib(d), 1),
                 "reason": self._make_reason(d)}
                for d in dims_sorted[:4]
            ]

            fr = ForecastResult(
                horizon=h, horizon_days=horizon_days, direction=direction,
                predicted_pct=pred_pct, p10=p10, p50=p50, p90=p90,
                prob_up=prob_up, confidence=confidence, composite_score=composite,
                top_drivers=top_drivers, risk_factors=risks[:3], narrative="",
            )
            fr.narrative = self._generate_narrative(h, fr, used)
            # v8.0: 短期 ML 叠加（有 sklearn 时生效，否则 no-op）
            if kline is not None:
                fr = self._ml_overlay(fr, kline)
            hresults[h] = fr

        if track:
            self._track_predictions(asset_type, code, hresults)

        return MultiHorizonForecast(
            target_type=asset_type, asset_type=asset_type,
            code=code, name=name or code,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            horizons=hresults,
            signal_summary={d.dimension: d.score for d in bundle.dimensions if d.available},
            source_status=bundle.source_status,
        )


# ── 模块级便捷函数 ──────────────────────────────────────────
def forecast_stock(code: str) -> MultiHorizonForecast:
    return MultiHorizonForecaster().forecast_stock(code)




def format_forecast(fc: MultiHorizonForecast) -> str:
    asset_label = {"stock": "个股", "index": "指数", "sector": "板块",
                   "commodity": "商品", "fund": "基金"}.get(
        getattr(fc, 'asset_type', fc.target_type), fc.target_type)
    lines = [f"📊 多周期预测  |  {asset_label} {fc.code}  |  {fc.timestamp}",
             "=" * 75]
    labels = {"1d": "1个交易日", "3d": "3个交易日", "5d": "一周(5日)",
              "1M": "一个月(22日)", "1Q": "一个季度(66日)",
              "3M": "三个月(63日)", "6M": "半年(126日)"}
    for h in ["1d", "3d", "5d", "1M", "1Q", "3M", "6M"]:
        r = fc.horizons.get(h)
        if not r:
            continue
        lines.append(f"")
        lines.append(f"  [{labels.get(h, h):<16}]  {r.direction}  "
                     f"涨跌幅预测: {r.predicted_pct:+.2f}%")
        lines.append(f"    置信区间(80%): [{r.p10:+.2f}%  ~  {r.p90:+.2f}%]  "
                     f"中位数: {r.p50:+.2f}%  |  上涨概率: {r.prob_up:.0f}%")
        lines.append(f"    置信度: {r.confidence:.0%}  |  综合得分: {r.composite_score:+.0f}")
        for dr in r.top_drivers[:3]:
            lines.append(f"    · {dr['dimension']}面 {dr['contribution']:+.0f}分: {dr['reason'][:40]}")
        lines.append(f"    推演: {r.narrative}")
        if r.risk_factors:
            lines.append(f"    风险: {' | '.join(r.risk_factors[:2])}")
    lines.append("=" * 75)
    return "\n".join(lines)


def main():
    fc = forecast_stock("600519")
    print(format_forecast(fc))


# 原 stock_researcher/fusion_multi_horizon_forecaster.py 的脚本入口（python -m stock_researcher.fusion）
if __name__ == "__main__":
    main()
