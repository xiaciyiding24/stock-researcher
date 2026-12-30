"""多资产推演：五维分析、AssetForecaster 多资产预测、自上而下全景 TopDownReport。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""

from __future__ import annotations


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/analysis_five_dim_analyzer.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 五维信息聚合分析器 (v7.1)
# =========================
# 统一聚合政策面 / 资金面 / 财经信息 / 论坛信息 / 社会舆情 五类信号，
# 对股票/基金/期货/指数给出 -100 ~ +100 的综合评分 + 维度拆分 + 信号归类。
#
# v7.1 设计要点：
# - 复用现有 PolicyAnalyzer / UnifiedSentimentEngine / MoneyFlowData
# - 失败优雅降级（每个维度单独 try/except，不阻断其他维度）
# - 权重可在 __init__ 覆盖（默认 policy=0.10/capital=0.25/news=0.25/forum=0.20/sentiment=0.20）
# - 输出包含每个维度的 raw_score + confidence + key_signals
# """

import sys
from pathlib import Path
from typing import Dict, List, Optional, Any

SKILL_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(SKILL_DIR / "scripts"))

sys.dont_write_bytecode = True


class FiveDimAnalyzer:
    """五维信息聚合器 — 政策/资金/财经/论坛/舆情"""

    # 默认权重（v7.1：资金面加重到 25%，反映 A股资金驱动特征）
    DEFAULT_WEIGHTS: Dict[str, float] = {
        "policy": 0.10,    # 政策面
        "capital": 0.25,   # 资金面
        "news": 0.25,      # 财经信息（新闻利好/利空）
        "forum": 0.20,     # 论坛信息（股吧/雪球情绪）
        "sentiment": 0.20, # 社会舆情（综合情绪）
    }

    # 信号等级阈值
    SIGNAL_THRESHOLDS = [
        (60, "强烈看多"),
        (30, "看多"),
        (-30, "中性"),
        (-60, "看空"),
    ]
    NEG_INF_SIGNAL = "强烈看空"

    def __init__(self, weights: Optional[Dict[str, float]] = None,
                 cache_ttl_seconds: int = 300):
        self.weights = {**self.DEFAULT_WEIGHTS, **(weights or {})}
        self._cache: Dict[str, Any] = {}
        self._cache_ttl = cache_ttl_seconds

    # ===== 主入口 =====

    def analyze(self, code: str, market: str = "cn",
                asset_type: str = "stock") -> Dict[str, Any]:
        """对单标的做五维分析。

        Args:
            code: 代码（如 "600519" / "hk:00700" / "us:AAPL" / "gold:comex"）
            market: 市场代码 cn/hk/us/global
            asset_type: 资产类型 stock/fund/futures/index/commodity

        Returns:
            {
              "code": str, "market": str, "asset_type": str,
              "timestamp": str,
              "dimensions": {                  # 五维各自详情
                "policy":   {"score": -100~+100, "confidence": 0~1, "signals": [...]},
                "capital":  {...},
                "news":     {...},
                "forum":    {...},
                "sentiment":{...},
              },
              "total_score": -100~+100,        # 加权综合
              "signal": "强烈看多/看多/中性/看空/强烈看空",
              "confidence": 0~1,               # 五维一致性 × 平均强度
              "available_sources": int,        # 实际成功获取的维度数（0~5）
              "missing_sources": [str],        # 失败的维度名
              "key_signals": [str],            # 高影响信号摘要
              "risk_flags": [str],
            }
        """
        cache_key = f"{market}:{asset_type}:{code}"
        cached = self._cache_get(cache_key)
        if cached:
            return cached

        import time
        from datetime import datetime
        dimensions: Dict[str, Dict] = {}
        missing: List[str] = []
        key_signals: List[str] = []

        # 1) 政策面
        policy_result = self._analyze_policy(code, market, asset_type)
        if policy_result is None:
            missing.append("policy")
        else:
            dimensions["policy"] = policy_result
            key_signals.extend(policy_result.get("signals", [])[:2])

        # 2) 资金面
        capital_result = self._analyze_capital(code, market)
        if capital_result is None:
            missing.append("capital")
        else:
            dimensions["capital"] = capital_result
            key_signals.extend(capital_result.get("signals", [])[:2])

        # 3) 财经信息（新闻利好/利空）
        news_result = self._analyze_news(code, market)
        if news_result is None:
            missing.append("news")
        else:
            dimensions["news"] = news_result
            key_signals.extend(news_result.get("signals", [])[:2])

        # 4) 论坛信息（股吧/雪球）
        forum_result = self._analyze_forum(code, market)
        if forum_result is None:
            missing.append("forum")
        else:
            dimensions["forum"] = forum_result
            key_signals.extend(forum_result.get("signals", [])[:2])

        # 5) 社会舆情（综合情绪指数）
        sentiment_result = self._analyze_sentiment(code, market)
        if sentiment_result is None:
            missing.append("sentiment")
        else:
            dimensions["sentiment"] = sentiment_result
            key_signals.extend(sentiment_result.get("signals", [])[:2])

        # 加权综合（按可用维度归一化）
        total_score, total_weight = 0.0, 0.0
        for name, dim in dimensions.items():
            w = self.weights.get(name, 0.0)
            total_score += dim.get("score", 0) * w
            total_weight += w
        if total_weight > 0:
            total_score = total_score / total_weight
        total_score = max(-100.0, min(100.0, total_score))

        # 一致性 × 平均强度
        if dimensions:
            abs_scores = [abs(d.get("score", 0)) for d in dimensions.values()]
            avg_abs = sum(abs_scores) / len(abs_scores)
            # 一致性：所有维度是否同号
            signs = [1 if d.get("score", 0) >= 0 else -1 for d in dimensions.values()]
            consistency = abs(sum(signs)) / len(signs) if signs else 0
            confidence = round(min(0.95, max(0.30,
                0.5 * (avg_abs / 100) + 0.5 * consistency)), 3)
        else:
            confidence = 0.3

        result = {
            "code": code,
            "market": market,
            "asset_type": asset_type,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "dimensions": dimensions,
            "total_score": round(total_score, 2),
            "signal": self._score_to_signal(total_score),
            "confidence": confidence,
            "available_sources": len(dimensions),
            "missing_sources": missing,
            "key_signals": key_signals[:5],
            "risk_flags": self._collect_risk_flags(dimensions),
        }

        self._cache_set(cache_key, result)
        return result

    def analyze_batch(self, codes: List[str], market: str = "cn",
                      asset_type: str = "stock") -> List[Dict[str, Any]]:
        """批量分析（顺序调用，依赖各自缓存）。"""
        return [self.analyze(code, market=market, asset_type=asset_type) for code in codes]

    # ===== 各维度 =====

    def _analyze_policy(self, code: str, market: str, asset_type: str) -> Optional[Dict]:
        """政策面：调用 PolicyAnalyzer 的市场级 + 板块级影响。

        可靠性：
          - try/except 包裹整个调用，任何失败返回 None（不阻断其他维度）
          - 输入白名单校验（market 在 cn/hk/us/global）
          - 返回结构始终一致
        """
        if not self._validate_market(market):
            return None
        try:
            from stock_researcher.policy_policy_analyzer import PolicyAnalyzer
            pa = PolicyAnalyzer()
            market_impact = pa.analyze_market_impact(market)
            if not isinstance(market_impact, dict):
                return None
            score = market_impact.get("score", 0)
            signals = []
            if market_impact.get("key_policies"):
                signals.extend(market_impact["key_policies"][:2])
            return {
                "score": max(-100, min(100, float(score) if score is not None else 0)),
                "confidence": 0.6 if score else 0.3,
                "signals": signals or ["政策环境稳定"],
                "source": market_impact.get("source", "policy_analyzer"),
            }
        except Exception as e:
            # 静默失败，不抛给上层（保证五维中其他维度仍能跑）
            return {"score": 0, "confidence": 0.2,
                    "signals": [f"政策数据异常:{type(e).__name__}"],
                    "source": "policy_analyzer (error)"}

    def _analyze_capital(self, code: str, market: str) -> Optional[Dict]:
        """资金面：调用 MoneyFlowData 拿单只/北向/主力资金流向。

        可靠性：
          - 输入校验（code 必须非空）
          - 数据缺失返回 None（让上层记录 missing_sources）
          - 异常也返回降级结构而非 None（避免完全丢失该维度）
        """
        if not code or not isinstance(code, str):
            return None
        try:
            from stock_researcher.data_money_flow import MoneyFlowData
            mf = MoneyFlowData()
            data = mf.get_money_flow([code])
            if not isinstance(data, dict) or code not in data:
                return None
            item = data[code]
            if not isinstance(item, dict):
                return None
            raw_score = float(item.get("money_flow_score", 0) or 0)
            signals = []
            main_inflow = item.get("main_inflow", 0)
            if main_inflow:
                if main_inflow > 0:
                    signals.append(f"主力资金净流入 {main_inflow:.0f}万")
                elif main_inflow < 0:
                    signals.append(f"主力资金净流出 {abs(main_inflow):.0f}万")
            return {
                "score": max(-100, min(100, raw_score)),
                "confidence": 0.7 if raw_score != 0 else 0.4,
                "signals": signals or ["资金流向平稳"],
                "source": "money_flow",
            }
        except Exception as e:
            return {"score": 0, "confidence": 0.2,
                    "signals": [f"资金数据异常:{type(e).__name__}"],
                    "source": "money_flow (error)"}

    def _analyze_news(self, code: str, market: str) -> Optional[Dict]:
        """财经信息：调用 UnifiedSentimentEngine 的新闻利好/利空分析。

        可靠性：
          - 输入校验（code/market）
          - 返回字典始终含 score / confidence / signals
          - 异常返回降级结构（避免五维中该维度消失）
        """
        if not code or not self._validate_market(market):
            return None
        try:
            from stock_researcher.sentiment_sentiment_engine import UnifiedSentimentEngine
            engine = UnifiedSentimentEngine()
            report = engine.analyze_stock(code, market=market)
            if not isinstance(report, dict):
                return None
            news_good = len(report.get("good_news", []) or [])
            news_bad = len(report.get("bad_news", []) or [])
            raw_score = float(report.get("score", 0) or 0)
            signals = []
            if news_good > news_bad:
                signals.append(f"利好新闻 {news_good} 条")
            elif news_bad > news_good:
                signals.append(f"利空新闻 {news_bad} 条")
            if report.get("risk_flags"):
                signals.append("新闻提示风险标记")
            return {
                "score": max(-100, min(100, raw_score)),
                "confidence": 0.6 if (news_good + news_bad) > 0 else 0.3,
                "signals": signals or ["暂无显著新闻"],
                "source": "news_impact",
                "good_count": news_good,
                "bad_count": news_bad,
            }
        except Exception as e:
            return {"score": 0, "confidence": 0.2,
                    "signals": [f"新闻数据异常:{type(e).__name__}"],
                    "source": "news_impact (error)"}

    def _analyze_forum(self, code: str, market: str) -> Optional[Dict]:
        """论坛信息：调用 forum_sentiment 拿股吧/雪球情绪聚合。

        可靠性：
          - 调用方可能返回 None 或 {"available": False}，统一降级为 0 分结构
          - 异常返回降级结构，confidence=0.2（不让该维度彻底消失）
        """
        if not code:
            return None
        try:
            from stock_researcher.sentiment_forum_sentiment import analyze_forum_sentiment
            result = analyze_forum_sentiment(code, market=market)
            if not result or not result.get("available"):
                return {
                    "score": 0, "confidence": 0.2,
                    "signals": ["论坛数据不可用"],
                    "source": "forum_sentiment (degraded)",
                }
            score = float(result.get("sentiment_score", 0) or 0)
            signals = []
            post_count = int(result.get("post_count", 0) or 0)
            if post_count > 0:
                signals.append(f"论坛帖数 {post_count}")
            if result.get("crowd_extreme"):
                signals.append("⚠️ 论坛情绪极端（反向风险）")
            return {
                "score": max(-100, min(100, score)),
                "confidence": 0.5 if post_count > 10 else 0.3,
                "signals": signals or ["论坛情绪平稳"],
                "source": "forum_sentiment",
                "post_count": post_count,
            }
        except Exception as e:
            return {"score": 0, "confidence": 0.2,
                    "signals": [f"论坛数据异常:{type(e).__name__}"],
                    "source": "forum_sentiment (error)"}

    def _analyze_sentiment(self, code: str, market: str) -> Optional[Dict]:
        """社会舆情：调用 get_market_sentiment + 关键词扫描。

        可靠性：
          - 即使 get_market_sentiment 返回非 dict，也降级返回中性值
          - 输入校验（market 在白名单内）
        """
        if not self._validate_market(market):
            return None
        try:
            from stock_researcher.sentiment_sentiment_engine import UnifiedSentimentEngine
            engine = UnifiedSentimentEngine()
            ms = engine.get_market_sentiment(market=market)
            if not isinstance(ms, dict):
                ms = {"fear_greed": 50, "label": "中性"}
            fear_greed = int(ms.get("fear_greed", 50) or 50)
            # fear_greed 0-100 转换为 -100 ~ +100
            raw_score = (fear_greed - 50) * 2
            label = ms.get("label", "中性")
            signals = [f"市场情绪: {label} ({fear_greed})"]
            return {
                "score": max(-100, min(100, raw_score)),
                "confidence": 0.5,
                "signals": signals,
                "source": "market_sentiment",
                "fear_greed": fear_greed,
            }
        except Exception as e:
            return {"score": 0, "confidence": 0.3,
                    "signals": [f"舆情数据异常:{type(e).__name__}"],
                    "source": "market_sentiment (error)"}

    # ===== 输入校验 =====

    @staticmethod
    def _validate_market(market: str) -> bool:
        """校验 market 参数。"""
        return market in ("cn", "hk", "us", "global")

    # ===== 辅助 =====

    def _score_to_signal(self, score: float) -> str:
        for thresh, sig in self.SIGNAL_THRESHOLDS:
            if score > thresh:
                return sig
        return self.NEG_INF_SIGNAL

    def _collect_risk_flags(self, dimensions: Dict[str, Dict]) -> List[str]:
        flags = []
        for name, dim in dimensions.items():
            if "⚠️" in str(dim.get("signals", [])):
                flags.append(f"{name}: 论坛情绪极端")
            for sig in dim.get("signals", []):
                if "风险" in str(sig) and "⚠️" not in str(sig):
                    flags.append(f"{name}: {sig}")
        return flags

    def _cache_get(self, key: str):
        import time
        if key in self._cache:
            ts, val = self._cache[key]
            if time.time() - ts < self._cache_ttl:
                return val
        return None

    def _cache_set(self, key: str, value):
        import time
        self._cache[key] = (time.time(), value)


# ===== 便捷函数 =====
def quick_five_dim(code: str, market: str = "cn",
                   asset_type: str = "stock") -> Dict[str, Any]:
    """便捷函数：用默认配置做五维分析。"""
    return FiveDimAnalyzer().analyze(code, market=market, asset_type=asset_type)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/analysis_asset_forecaster.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 多资产推演引擎 (v7.2)
# =====================
# 对股票 / 基金 / 期货 / 指数 四类资产做差异化涨跌推演，
# 整合五维分析与历史数据，输出多周期方向预测。
#
# v7.2 设计要点：
# - 修复 _get_technical_score 签名错误 (代码改用 MarketData + TechnicalAnalyzer.analyze)
# - 修复 _build_stock_narrative 字段名 (composite_score → tech_score)
# - narrative 展示技术信号文字（如看多/中性/看空）
#
# v7.1 设计要点：
# - 股票 (stock)：六维评分 + 蒙特卡洛短期 + 趋势中期
# - 基金 (fund)：经理评分 + 持仓舆情 + 净值趋势 + 风格归因
# - 期货 (futures)：技术面 + 持仓变化 + 商品因子 + 宏观联动
# - 指数 (index)：大盘情绪 + 板块轮动 + 资金流入
# """

import random
from typing import Dict, List, Optional, Any, Tuple

sys.dont_write_bytecode = True


class AssetForecaster:
    """多资产涨跌推演引擎。"""

    # 资产类型识别表
    ASSET_TYPE_MAP = {
        # 前缀识别
        "fut:": "futures",
        "fund:": "fund",
        "etf:": "fund",
        "gold:": "futures",
        "silver:": "futures",
        "crude:": "futures",
        "idx:": "index",
        "cn:": "stock",
        "hk:": "stock",
        "us:": "stock",
        "jp:": "stock",
        "kr:": "stock",
    }

    def __init__(self, seed: Optional[int] = None):
        if seed is not None:
            random.seed(seed)
        self._five_dim = None  # lazy load

    @property
    def five_dim(self):
        if self._five_dim is None:
            self._five_dim = FiveDimAnalyzer()
        return self._five_dim

    @classmethod
    def detect_asset_type(cls, code: str, market_hint: Optional[str] = None) -> str:
        """识别资产类型。"""
        if not code:
            return "stock"
        # 1) 前缀匹配
        for prefix, atype in cls.ASSET_TYPE_MAP.items():
            if code.startswith(prefix):
                return atype
        # 2) 6 位数字 → A股 stock / 基金（1、5 开头通常为场内/场外基金）
        if code.isdigit() and len(code) == 6:
            return "fund" if code.startswith(("1", "5")) else "stock"
        # 3) 5 位数字 + .HK → stock
        if ".HK" in code.upper() or ".US" in code.upper():
            return "stock"
        # 4) 市场提示
        if market_hint in ("futures", "commodity"):
            return "futures"
        if market_hint in ("index",):
            return "index"
        if market_hint in ("fund",):
            return "fund"
        # 5) 兜底
        return "stock"

    def forecast(self, code: str, market: str = "cn",
                 asset_type: Optional[str] = None,
                 horizon: str = "1W") -> Dict[str, Any]:
        """对单资产做涨跌推演。

        Args:
            code: 代码
            market: 市场 cn/hk/us/global
            asset_type: 资产类型（None=自动识别）
            horizon: 推演周期 "1D" / "1W" / "1M" / "3M"

        Returns:
            {
              "code": str, "market": str, "asset_type": str, "horizon": str,
              "direction": "up" / "down" / "flat",
              "predicted_pct": float,           # 预测涨跌幅 %
              "score": -100 ~ +100,             # 综合评分
              "confidence": 0 ~ 1,
              "narrative": str,                 # 通俗解读
              "key_factors": [str],
              "risk_factors": [str],
              "horizons": {                     # 多周期方向
                "1D": {...}, "1W": {...}, "1M": {...}, "3M": {...}
              },
            }

        可靠性保证：
          - 输入校验（code 非空、horizon 在白名单内、market 在白名单内）
          - 任何子调用异常被 try/except 包裹，整体仍返回完整 shape
          - 异常时所有数值字段都是合法值（不抛 KeyError/TypeError 给调用方）
        """
        # ---- 输入校验 ----
        code = self._validate_code(code)
        if not code:
            return self._empty_result("", market, asset_type or "stock", horizon,
                                       reason="code 参数为空")
        market = self._validate_market(market)
        horizon = horizon.upper() if horizon else "1W"
        valid_horizons = ("1D", "1W", "1M", "3M")
        if horizon not in valid_horizons:
            horizon = "1W"

        if asset_type is None:
            asset_type = self.detect_asset_type(code, market_hint=market)

        # ---- 调用对应资产的推演（带兜底）----
        try:
            if asset_type == "stock":
                base = self._forecast_stock(code, market)
            elif asset_type == "fund":
                base = self._forecast_fund(code, market)
            elif asset_type == "futures":
                base = self._forecast_futures(code, market)
            elif asset_type == "index":
                base = self._forecast_index(code, market)
            else:
                base = self._forecast_stock(code, market)
        except Exception as e:
            # 整个推演链路异常 → 返回降级结果（保证调用方拿到合法结构）
            return self._empty_result(code, market, asset_type, horizon,
                                       reason=f"{type(e).__name__}: {e}")

        # ---- 多周期方向 ----
        try:
            base["horizons"] = self._build_horizons(base, horizon)
            h = base["horizons"].get(horizon, {})
            base["direction"] = h.get("direction", base.get("direction", "flat"))
            base["predicted_pct"] = h.get("predicted_pct", base.get("predicted_pct", 0))
        except Exception:
            base["horizons"] = {"1D": {"direction": "flat", "predicted_pct": 0},
                                "1W": {"direction": "flat", "predicted_pct": 0},
                                "1M": {"direction": "flat", "predicted_pct": 0},
                                "3M": {"direction": "flat", "predicted_pct": 0}}
            base["direction"] = "flat"
            base["predicted_pct"] = 0.0
        base["horizon"] = horizon
        return base

    # ===== 各资产类型 =====

    def _forecast_stock(self, code: str, market: str) -> Dict[str, Any]:
        """股票推演：五维 + 技术 + 历史 + 蒙特卡洛

        可靠性：每个子调用独立 try/except，任一失败不影响其他环节。
        """
        try:
            fd = self.five_dim.analyze(code, market=market, asset_type="stock")
        except Exception:
            fd = {"total_score": 0, "confidence": 0.3, "dimensions": {},
                  "key_signals": [], "risk_flags": [], "missing_sources": ["all"]}
        try:
            tech_score, tech_factors = self._get_technical_score(code, market)
        except Exception:
            tech_score, tech_factors = 0.0, {}
        try:
            hist_score = self._get_historical_score(fd.get("dimensions", {}))
        except Exception:
            hist_score = 0.0
        # 综合：五维 50% + 技术 25% + 历史 25%
        composite = (
            fd.get("total_score", 0) * 0.50 +
            tech_score * 0.25 +
            hist_score * 0.25
        )
        composite = max(-100, min(100, composite))
        direction = "up" if composite > 10 else ("down" if composite < -10 else "flat")
        predicted_pct = self._score_to_pct(composite)
        try:
            narrative = self._build_stock_narrative(code, fd, tech_factors)
        except Exception as e:
            narrative = f"股票 {code} 综合评分 {composite:.0f},信号 {self._score_to_signal(composite)}"
        return {
            "code": code, "market": market, "asset_type": "stock",
            "direction": direction,
            "predicted_pct": round(predicted_pct, 2),
            "score": round(composite, 2),
            "confidence": min(0.95, max(0.3,
                fd.get("confidence", 0.5) * 0.6 + abs(composite) / 200 * 0.4)),
            "narrative": narrative,
            "key_factors": fd.get("key_signals", [])[:5],
            "risk_factors": fd.get("risk_flags", []),
            "five_dim": fd,
            "tech_score": round(tech_score, 2),
            "hist_score": round(hist_score, 2),
        }

    def _forecast_fund(self, code: str, market: str) -> Dict[str, Any]:
        """基金推演：经理评分 + 持仓舆情 + 净值趋势 + 风格归因"""
        try:
            from pkg.fund_analyzer import score_fund_v4, predict_fund_short_term
            score_data = score_fund_v4(code) if hasattr(score_fund_v4, "__call__") else {}
            pred_data = predict_fund_short_term(code) if hasattr(predict_fund_short_term, "__call__") else {}
        except Exception:
            score_data = {}
            pred_data = {}

        # 五维分析（用底层持仓股票）
        fd = self.five_dim.analyze(code, market=market, asset_type="fund")

        # 综合分数：基金专有评分 60% + 五维 40%
        fund_score = float(score_data.get("total_score", 50)) - 50  # 50 中性 → 0
        fund_score = max(-100, min(100, fund_score * 2))  # 0-100 → -100~+100
        composite = fd.get("total_score", 0) * 0.4 + fund_score * 0.6
        composite = max(-100, min(100, composite))
        direction = "up" if composite > 10 else ("down" if composite < -10 else "flat")
        predicted_pct = self._score_to_pct(composite, scale=0.7)  # 基金波动小
        return {
            "code": code, "market": market, "asset_type": "fund",
            "direction": direction,
            "predicted_pct": round(predicted_pct, 2),
            "score": round(composite, 2),
            "confidence": min(0.9, max(0.3,
                fd.get("confidence", 0.5) * 0.5 + abs(composite) / 200 * 0.5)),
            "narrative": f"基金 {code} 综合评分 {composite:.0f}，{self._score_to_signal(composite)}；"
                        f"经理/持仓 {score_data.get('grade', '未知')}。",
            "key_factors": [
                f"基金评分 {score_data.get('total_score', 50):.0f}/100",
                f"短期预测 {pred_data.get('direction', '中性')}",
            ] + fd.get("key_signals", [])[:3],
            "risk_factors": fd.get("risk_flags", []),
            "fund_score_detail": score_data,
            "fund_pred_detail": pred_data,
        }

    def _forecast_futures(self, code: str, market: str) -> Dict[str, Any]:
        """期货推演：技术 + 持仓 + 商品因子 + 宏观联动"""
        try:
            from stock_researcher.quantitative_commodity_analyzer import analyze_commodity as _analyze_commodity
            commodity = _analyze_commodity(code) if code.startswith(("gold:", "silver:", "crude:")) else {}
        except Exception:
            commodity = {}

        try:
            from stock_researcher.data_global_market import analyze_gold_factors
            gold = analyze_gold_factors() if code.startswith("gold:") else {}
        except Exception:
            gold = {}

        # 五维分析（期货行情）
        fd = self.five_dim.analyze(code, market="global", asset_type="futures")
        commodity_score = float(commodity.get("score", 0)) if commodity else 0
        gold_score = float(gold.get("score", 0)) if gold else 0
        # 综合：五维 40% + 商品因子 30% + 黄金专项 30%（如适用）
        composite = fd.get("total_score", 0) * 0.4 + commodity_score * 0.3 + gold_score * 0.3
        composite = max(-100, min(100, composite))
        direction = "up" if composite > 10 else ("down" if composite < -10 else "flat")
        predicted_pct = self._score_to_pct(composite, scale=1.3)  # 期货波动大
        signal_text = self._score_to_signal(composite)
        return {
            "code": code, "market": market, "asset_type": "futures",
            "direction": direction,
            "predicted_pct": round(predicted_pct, 2),
            "score": round(composite, 2),
            "confidence": min(0.9, max(0.3,
                fd.get("confidence", 0.5) * 0.5 + abs(composite) / 200 * 0.5)),
            "narrative": f"期货 {code} 综合评分 {composite:.0f}，{signal_text}；"
                        f"商品因子 {commodity_score:.0f}。",
            "key_factors": [
                f"商品因子 {commodity_score:.0f}",
                f"宏观联动 {gold_score:.0f}",
            ] + fd.get("key_signals", [])[:3],
            "risk_factors": fd.get("risk_flags", []),
            "commodity_detail": commodity,
            "gold_detail": gold,
        }

    def _forecast_index(self, code: str, market: str) -> Dict[str, Any]:
        """指数推演：大盘情绪 + 板块轮动 + 资金流入"""
        # 五维分析（指数级别）
        fd = self.five_dim.analyze(code, market=market, asset_type="index")
        # 复用指数趋势预测（如果有）
        idx_score = 0.0
        try:
            from stock_researcher.index_analysis_index_forecast import IndexForecaster
            fc = IndexForecaster()
            res = fc.forecast(code, horizons=["1M"])
            if res:
                # 1M horizon direction -> score
                h = res.get("horizons", {}).get("1M", {})
                idx_score = (1 if h.get("direction") == "up" else
                             -1 if h.get("direction") == "down" else 0) * 50
        except Exception:
            pass

        composite = fd.get("total_score", 0) * 0.7 + idx_score * 0.3
        composite = max(-100, min(100, composite))
        direction = "up" if composite > 10 else ("down" if composite < -10 else "flat")
        predicted_pct = self._score_to_pct(composite, scale=0.8)
        return {
            "code": code, "market": market, "asset_type": "index",
            "direction": direction,
            "predicted_pct": round(predicted_pct, 2),
            "score": round(composite, 2),
            "confidence": min(0.9, max(0.3, fd.get("confidence", 0.5) * 0.7)),
            "narrative": f"指数 {code} 综合评分 {composite:.0f}，"
                        f"{self._score_to_signal(composite)}。",
            "key_factors": fd.get("key_signals", [])[:5],
            "risk_factors": fd.get("risk_flags", []),
            "idx_score": idx_score,
        }

    # ===== 辅助：技术分/历史分/分位换算 =====

    def _get_technical_score(self, code: str, market: str) -> Tuple[float, Dict]:
        """获取技术面评分（复用 core.technical）。

        修复：原代码误传 market 参数，且缺少 prices 数据。
        正确做法：用 MarketData 拿近 250 日收盘价，再调 TechnicalAnalyzer.analyze。
        """
        try:
            from stock_researcher.data_market import MarketData
            from stock_researcher.core_technical import TechnicalAnalyzer
            md = MarketData()
            history = md.fetch_history(code, days=250)
            closes = (history or {}).get("closes", []) if history else []
            if not closes or len(closes) < 30:
                return 0.0, {"tech_score": 0, "reason": "数据不足"}
            ta = TechnicalAnalyzer()
            tech = ta.analyze(code, closes)  # 正确签名：analyze(code, prices)
            # tech 是 TechnicalIndicators dataclass，含 tech_score 字段
            score = float(getattr(tech, "tech_score", 0) or 0)
            return score, {"tech_score": score, "tech_signal": getattr(tech, "tech_signal", "中性")}
        except Exception:
            return 0.0, {"tech_score": 0, "reason": "技术分析异常"}

    def _get_historical_score(self, dimensions: Dict[str, Dict]) -> float:
        """从五维数据中合成历史得分（资金 + 论坛 → 反映历史共识）。"""
        capital = dimensions.get("capital", {}).get("score", 0)
        forum = dimensions.get("forum", {}).get("score", 0)
        return (capital * 0.5 + forum * 0.5)

    def _score_to_pct(self, score: float, scale: float = 1.0) -> float:
        """把 -100~+100 分数映射为预测涨跌幅 %。"""
        # 基准：score=100 → +5%, score=-100 → -5%，scale 调整波动幅度
        return round(score * 0.05 * scale, 2)

    def _build_stock_narrative(self, code: str, fd: Dict, tech_factors: Dict) -> str:
        sig = self._score_to_signal(fd.get("total_score", 0))
        missing = fd.get("missing_sources", [])
        miss_text = f"（缺失维度：{','.join(missing)}）" if missing else ""
        tech_score = tech_factors.get("tech_score", 0)
        tech_signal = tech_factors.get("tech_signal", "")
        tech_text = f"{tech_score:.0f}" + (f"({tech_signal})" if tech_signal else "")
        return (f"股票 {code} 五维综合评分 {fd.get('total_score', 0):.0f}，{sig}；"
                f"技术面 {tech_text}{miss_text}。")

    # ===== 多周期方向 =====

    def _build_horizons(self, base: Dict, primary_horizon: str) -> Dict[str, Dict]:
        """构建 1D / 1W / 1M / 3M 四周期方向（带衰减）。"""
        score = base.get("score", 0)
        scale_map = {"1D": 0.3, "1W": 1.0, "1M": 2.5, "3M": 5.0}
        out: Dict[str, Dict] = {}
        for h, scale in scale_map.items():
            pct = self._score_to_pct(score, scale=scale)
            out[h] = {
                "direction": "up" if pct > 0.3 else ("down" if pct < -0.3 else "flat"),
                "predicted_pct": pct,
            }
        return out

    # ===== 信号 =====

    def _score_to_signal(self, score: float) -> str:
        if score > 60:
            return "强烈看多"
        if score > 30:
            return "看多"
        if score < -60:
            return "强烈看空"
        if score < -30:
            return "看空"
        return "中性"

    # ===== 输入校验 / 降级结果 =====

    @staticmethod
    def _validate_code(code: str) -> str:
        """校验并清洗 code 参数。"""
        if not code or not isinstance(code, str):
            return ""
        cleaned = code.strip()
        return cleaned if len(cleaned) <= 32 else ""

    @staticmethod
    def _validate_market(market: str) -> str:
        """校验并清洗 market 参数。"""
        if not market or not isinstance(market, str):
            return "cn"
        m = market.strip().lower()
        if m in ("cn", "hk", "us", "global"):
            return m
        return "cn"

    def _empty_result(self, code: str, market: str, asset_type: str,
                       horizon: str, reason: str = "") -> Dict[str, Any]:
        """推演链路异常时返回的降级结果（保证 shape 一致）。"""
        return {
            "code": code, "market": market, "asset_type": asset_type,
            "horizon": horizon,
            "direction": "flat",
            "predicted_pct": 0.0,
            "score": 0.0,
            "confidence": 0.3,
            "narrative": f"推演失败:{reason}" if reason else "数据不足,无法推演",
            "key_factors": [],
            "risk_factors": [reason] if reason else [],
            "horizons": {
                "1D": {"direction": "flat", "predicted_pct": 0.0},
                "1W": {"direction": "flat", "predicted_pct": 0.0},
                "1M": {"direction": "flat", "predicted_pct": 0.0},
                "3M": {"direction": "flat", "predicted_pct": 0.0},
            },
        }


# ===== 便捷函数 =====
def quick_forecast(code: str, market: str = "cn",
                   asset_type: Optional[str] = None,
                   horizon: str = "1W") -> Dict[str, Any]:
    """便捷函数：单资产涨跌推演。"""
    return AssetForecaster().forecast(code, market=market,
                                      asset_type=asset_type, horizon=horizon)


def detect_asset_type(code: str, market_hint: Optional[str] = None) -> str:
    """便捷函数：识别资产类型。"""
    return AssetForecaster.detect_asset_type(code, market_hint=market_hint)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/analysis_top_down.py
# ══════════════════════════════════════════════════════════════════════════════
# """自上而下整合分析 (v9.0.0 新增)
# ==============================
# 把三大支柱（宏观体制 / 深度板块 / 深度指数 / 体制感知预测）串成一条
# 经典自上而下的投研链路：
#
# 宏观体制 + 轮动周期阶段
# ↓
# 受益板块（RPS 相对强度 + 宽度 筛选）
# ↓
# 指数健康度（体制 / 波动率 / 结构 / 内含 / 估值）
# ↓
# 综合研判：仓位倾向 + 板块倾斜 + 风险提示
#
# 这是 v9.0 的「总览报告」——一次性给出市场全景，避免用户在多个分析器间
# 手动拼接。每个环节失败均优雅降级，不阻断整体输出。
#
# 用法:
# from stock_researcher.analysis_top_down import TopDownReport
# rep = TopDownReport().build(market="cn")
# print(rep.summary)
# """

from typing import Dict, List, Optional
from dataclasses import dataclass, field

# 各市场基准指数（用于体制/指数健康判定）
BENCHMARK_INDEX = {
    "cn": "sh000001",
    "hk": "100.HSI",
    "us": "100.SPX",
}


@dataclass
class TopDownResult:
    """自上而下分析结果"""
    market: str = "cn"
    benchmark: str = ""

    # 宏观层
    regime: Optional[str] = None              # 牛市/熊市/震荡
    regime_score: float = 0.0
    cycle_stage: Optional[str] = None         # 早/中/晚周期/衰退
    cycle_favored: List[str] = field(default_factory=list)

    # 板块层
    top_sectors: List[Dict] = field(default_factory=list)   # RPS 靠前的板块
    weak_sectors: List[str] = field(default_factory=list)

    # 指数层
    index_health: Dict = field(default_factory=dict)        # 体制/波动/结构/估值摘要
    valuation_label: str = ""

    # 综合
    position_tilt: str = "中性"               # 进攻/中性/防御
    favored_themes: List[str] = field(default_factory=list)
    risk_factors: List[str] = field(default_factory=list)
    summary: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


class TopDownReport:
    """自上而下整合分析器。"""

    def build(self, market: str = "cn", top_n: int = 5) -> TopDownResult:
        bench = BENCHMARK_INDEX.get(market, BENCHMARK_INDEX["cn"])
        res = TopDownResult(market=market, benchmark=bench)

        # 1)-4) 四层取数彼此独立，并发执行；各层自身失败均静默降级
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [
                pool.submit(self._fill_regime, res, bench),
                pool.submit(self._fill_cycle, res, market),
                pool.submit(self._fill_sectors, res, market, top_n),
                pool.submit(self._fill_index_health, res, bench, market),
            ]
            for f in futs:
                f.result()
        # 5) 综合
        self._synthesize(res)

        return res

    # ── 宏观体制 ──
    def _fill_regime(self, res: TopDownResult, bench: str):
        try:
            from stock_researcher.index_analysis_market_regime import MarketRegimeClassifier
            reg = MarketRegimeClassifier().classify(bench)
            res.regime = reg.regime
            res.regime_score = reg.regime_score
        except Exception:
            res.regime = None

    # ── 轮动周期 ──
    def _fill_cycle(self, res: TopDownResult, market: str):
        try:
            from stock_researcher.sector_analysis_rotation_cycle import RotationCycleDetector
            cyc = RotationCycleDetector().detect(market=market)
            res.cycle_stage = cyc.stage
            res.cycle_favored = list(cyc.favored_sectors)
        except Exception:
            pass

    # ── 板块强度（RPS 排名 + 宽度） ──
    def _fill_sectors(self, res: TopDownResult, market: str, top_n: int):
        try:
            from stock_researcher.sector_analysis_relative_strength import SectorRelativeStrength
            ranking = SectorRelativeStrength().rps_ranking(
                market=market, lookups=(20, 60), top_n=top_n,
            )
            res.top_sectors = [
                {"sector": r.sector, "rps": r.rps_score,
                 "percentile": r.rps_percentile, "trend": r.rs_trend,
                 "data_mode": r.data_mode}
                for r in ranking if r.series_len > 0
            ]
            res.weak_sectors = [r.sector for r in ranking[-3:]
                                if r.rps_score < 0]
        except Exception:
            pass

    # ── 指数健康度 ──
    def _fill_index_health(self, res: TopDownResult, bench: str, market: str):
        health: Dict = {}
        def _vol():
            try:
                from stock_researcher.index_analysis_volatility_regime import VolatilityRegimeAnalyzer
                v = VolatilityRegimeAnalyzer().analyze(bench)
                return {"vol_regime": v.regime, "vol_20d": v.realized_vol_20d,
                        "bull_friendly": v.bull_friendly}
            except Exception:
                return {}
        def _structure():
            try:
                from stock_researcher.index_analysis_market_structure import MarketStructureAnalyzer
                ms = MarketStructureAnalyzer().analyze(bench)
                return {"trend_structure": ms.trend_structure}
            except Exception:
                return {}
        def _valuation():
            try:
                from stock_researcher.index_analysis_index_valuation import IndexValuation
                iv = IndexValuation().classify(bench, market=market)
                return {"valuation": iv.valuation_label, "pe_percentile": iv.pe_percentile}
            except Exception:
                return {}
        # 三项指数体检相互独立，并发取数后按固定顺序合并，结果与串行一致
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as pool:
            fv = pool.submit(_vol)
            fs = pool.submit(_structure)
            fval = pool.submit(_valuation)
            vol, structure, valuation = fv.result(), fs.result(), fval.result()
        health.update(vol)
        health.update(structure)
        health.update(valuation)
        if "valuation" in health:
            res.valuation_label = health["valuation"]
        res.index_health = health

    # ── 综合研判 ──
    def _synthesize(self, res: TopDownResult):
        # 仓位倾向
        if res.regime == "牛市" and res.regime_score > 30:
            res.position_tilt = "进攻"
        elif res.regime == "熊市" or res.regime_score < -30:
            res.position_tilt = "防御"
        else:
            res.position_tilt = "中性"

        # 受益主题：取周期阶段受益板块 ∩ RPS 强势板块（若有交集）
        strong = {s["sector"] for s in res.top_sectors[:5]}
        favored = set(res.cycle_favored) & strong
        res.favored_themes = sorted(favored) if favored else list(res.cycle_favored)[:3]

        # 风险提示
        risks = []
        if res.regime == "熊市":
            risks.append("市场处于熊市体制，控制仓位")
        ih = res.index_health
        if ih.get("vol_regime") in ("高波动", "扩张"):
            risks.append(f"波动率{ih.get('vol_regime')}，注意风险")
        if "高估" in str(ih.get("valuation", "")):
            risks.append("指数估值偏高")
        if ih.get("trend_structure") == "下降":
            risks.append("指数趋势结构走弱")
        res.risk_factors = risks[:4]

        # 文字摘要
        parts = [
            f"{res.market.upper()}市场自上而下：体制={res.regime or '未知'}"
            f"(分{res.regime_score:+.0f})",
            f"周期阶段={res.cycle_stage or '未知'}",
            f"仓位倾向={res.position_tilt}",
        ]
        if res.top_sectors:
            parts.append("强势板块=" + ",".join(s["sector"] for s in res.top_sectors[:3]))
        if res.risk_factors:
            parts.append("风险=" + ";".join(res.risk_factors))
        res.summary = " | ".join(parts)

    @staticmethod
    def format(r: TopDownResult) -> str:
        lines = [
            f"\n{'=' * 70}",
            f"  🎯 {r.market.upper()} 自上而下市场全景 v9.0  基准={r.benchmark}",
            f"{'=' * 70}",
            f"  ▎宏观体制: {r.regime or '未知'} (分{r.regime_score:+.0f}) | "
            f"周期: {r.cycle_stage or '未知'} | 仓位倾向: {r.position_tilt}",
        ]
        if r.cycle_favored:
            lines.append(f"  ▎周期受益板块: {', '.join(r.cycle_favored[:6])}")
        if r.top_sectors:
            lines.append(f"  ▎RPS 强势板块:")
            for s in r.top_sectors:
                lines.append(
                    f"     · {s['sector']:<10} RPS{s['rps']:+5.0f} "
                    f"({s['percentile']:.0f}%) {s['trend']} [{s['data_mode']}]"
                )
        ih = r.index_health
        if ih:
            lines.append(
                f"  ▎指数健康: 结构={ih.get('trend_structure','?')} "
                f"波动={ih.get('vol_regime','?')}({ih.get('vol_20d',0):.1f}%) "
                f"估值={ih.get('valuation','?')}"
            )
        if r.favored_themes:
            lines.append(f"  ▎综合推荐方向: {', '.join(r.favored_themes)}")
        if r.risk_factors:
            lines.append(f"  ⚠ 风险提示: {' | '.join(r.risk_factors)}")
        lines.append(f"{'=' * 70}")
        return "\n".join(lines)


def build_topdown(market: str = "cn") -> TopDownResult:
    """便捷函数：自上而下市场全景。"""
    return TopDownReport().build(market=market)
