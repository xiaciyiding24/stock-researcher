"""指数与市场状态：指数技术面、市场体制、波动率体制、市场结构、市场内含、指数估值分位、指数预测与全球趋势。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""

from __future__ import annotations


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_indices.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 指数分析
# Index Analysis
# 上证指数、沪深300、创业板指、科创50
# """

import re
import ssl
import urllib.request
import time
from typing import Dict, List, Optional
from dataclasses import dataclass
from stock_researcher.data_market import MarketData
from stock_researcher.core_technical import TechnicalAnalyzer


@dataclass
class IndexResult:
    """指数分析结果"""
    code: str = ""
    name: str = ""
    price: float = 0
    change_pct: float = 0

    # 均线
    ma5: float = 0
    ma10: float = 0
    ma20: float = 0
    ma60: float = 0

    # 技术指标
    rsi: float = 50
    macd_hist: float = 0
    adx: float = 0

    # 均线多空
    ma_status: str = "混乱"  # 多头排列/空头排列/混乱

    # 情绪
    market_sentiment: str = "中性"  # 积极/中性/谨慎

    # 综合评分
    score: float = 0
    signal: str = "中性"

    # v9.0 深度指数增量字段（默认空，向后兼容；由体制/结构/波动/估值分析器填充）
    regime: str = ""              # 牛市/熊市/震荡
    vol_regime: str = ""          # 低波动/扩张/高波动/压缩
    trend_structure: str = ""     # 上升/下降/震荡
    valuation_percentile: Optional[float] = None  # PE 历史分位 0-100

    def get(self, key, default=None):
        """兼容dict.get()的接口"""
        return getattr(self, key, default)

    def to_dict(self):
        return {k: getattr(self, k) for k in dir(self) if not k.startswith('_')}


class IndexAnalyzer:
    """
    指数分析器

    分析四大指数：
    - 上证指数: sh000001
    - 沪深300: sh000300
    - 创业板指: sz399006
    - 科创50: sh000688
    """

    INDEX_CODES = {
        "sh000001": "上证指数",
        "sh000300": "沪深300",
        "sz399006": "创业板指",
        "sh000688": "科创50"
    }

    def __init__(self):
        self.market = MarketData()
        self.tech_analyzer = TechnicalAnalyzer()

    def analyze_index(self, index_code: str) -> IndexResult:
        """
        分析单个指数

        Args:
            index_code: 指数代码，如 "sh000001"

        Returns:
            IndexResult
        """
        prefix = "sh" if index_code.startswith("sh") else "sz"
        stripped_code = index_code.replace("sh", "").replace("sz", "")

        # 直接请求腾讯行情 —— 用正确的前缀构造，避免 fetch_realtime 的前缀逻辑错误
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ts_code = f"{prefix}{stripped_code}"
        url = f"https://qt.gtimg.cn/q={ts_code}&_={int(time.time()*1000)}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
        try:
            with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                raw = resp.read()
            text = raw.decode("gbk", errors="replace")
        except Exception as e:
            return IndexResult(code=index_code, name=self.INDEX_CODES.get(index_code, index_code))

        # 解析行情
        m = re.search(rf'v_{ts_code}="(.+?)"', text)
        if not m:
            return IndexResult(code=index_code, name=self.INDEX_CODES.get(index_code, index_code))

        fields = m.group(1).split("~")
        data = {
            "name": fields[1] if len(fields) > 1 else "",
            "price": float(fields[3]) if len(fields) > 3 and fields[3].replace(".", "").isdigit() else 0,
            "change_pct": float(fields[32]) if len(fields) > 32 and fields[32].replace(".", "-").replace("-", "").isdigit() else 0
        }

        name = self.INDEX_CODES.get(index_code, stripped_code)

        # 获取历史数据用于技术分析
        kline = self.market.fetch_history(stripped_code, days=120, prefix=prefix)
        closes = kline.get("closes", []) if kline else []

        # 计算技术指标
        tech = None
        if len(closes) >= 20:
            try:
                tech = self.tech_analyzer.analyze(stripped_code, closes)
            except Exception:
                pass

        # 构建结果
        result = IndexResult(
            code=index_code,
            name=name,
            price=data.get("price", 0),
            change_pct=data.get("change_pct", 0)
        )

        if tech:
            result.ma5 = tech.ma5
            result.ma10 = tech.ma10
            result.ma20 = tech.ma20
            result.ma60 = tech.ma60
            result.rsi = tech.rsi14
            result.macd_hist = tech.macd_hist
            result.adx = tech.adx
            result.ma_status = tech.ma_arrangement
            result.score = tech.tech_score
            result.signal = tech.tech_signal

            # 市场情绪判断
            result.market_sentiment = self._judge_sentiment(result)

        return result


    def _judge_sentiment(self, result: IndexResult) -> str:
        """判断市场情绪"""
        positive = 0
        negative = 0

        # 涨跌
        if result.change_pct > 1:
            positive += 1
        elif result.change_pct < -1:
            negative += 1

        # RSI
        if result.rsi < 40:
            positive += 1
        elif result.rsi > 70:
            negative += 1

        # 均线
        if result.ma_status == "多头排列":
            positive += 2
        elif result.ma_status == "空头排列":
            negative += 2

        # MACD
        if result.macd_hist > 0:
            positive += 1
        else:
            negative += 1

        if positive > negative + 2:
            return "积极"
        elif negative > positive + 2:
            return "谨慎"
        else:
            return "中性"

    def analyze_all(self) -> List[IndexResult]:
        """
        分析所有指数

        Returns:
            List[IndexResult]
        """
        results = []
        for code in self.INDEX_CODES.keys():
            result = self.analyze_index(code)
            results.append(result)
            time.sleep(0.3)
        return results

    def get_market_summary(self) -> Dict:
        """
        获取市场整体摘要

        Returns:
            Dict: 市场摘要
        """
        results = self.analyze_all()

        # 统计
        up_count = sum(1 for r in results if r.change_pct > 0)
        down_count = len(results) - up_count

        # 加权评分
        avg_score = sum(r.score for r in results) / len(results) if results else 0

        # 整体情绪
        sentiments = [r.market_sentiment for r in results]
        positive_count = sentiments.count("积极")
        negative_count = sentiments.count("谨慎")

        if positive_count >= 3:
            overall = "积极"
        elif negative_count >= 3:
            overall = "谨慎"
        else:
            overall = "中性"

        return {
            "date": time.strftime("%Y-%m-%d"),
            "indexes": [
                {
                    "code": r.code,
                    "name": r.name,
                    "price": r.price,
                    "change_pct": r.change_pct,
                    "ma_status": r.ma_status,
                    "rsi": r.rsi,
                    "signal": r.signal,
                    "sentiment": r.market_sentiment
                }
                for r in results
            ],
            "summary": {
                "up_count": up_count,
                "down_count": down_count,
                "avg_score": round(avg_score, 1),
                "overall_sentiment": overall
            }
        }

    def print_analysis(self, results: List[IndexResult] = None):
        """打印指数分析结果"""
        if results is None:
            results = self.analyze_all()

        print(f"\n{'='*70}")
        print(f"  指数分析报告  {time.strftime('%Y-%m-%d %H:%M')}")
        print(f"{'='*70}")
        print(f"{'指数':<12} {'价格':>10} {'涨跌幅':>8} {'MA状态':<10} {'RSI':>6} {'信号':<6} {'情绪'}")
        print(f"{'-'*70}")

        for r in results:
            arrow = "▲" if r.change_pct > 0 else "▼" if r.change_pct < 0 else "-"
            print(f"{r.name:<12} {r.price:>10.2f} {arrow}{abs(r.change_pct):>6.2f}% {r.ma_status:<10} {r.rsi:>6.1f} {r.signal:<6} {r.market_sentiment}")

        print(f"{'='*70}")

        # 市场情绪
        sentiments = [r.market_sentiment for r in results]
        pos = sentiments.count("积极")
        neg = sentiments.count("谨慎")

        if pos >= 3:
            print(f"市场情绪: 积极 ({pos}个指数看多)")
        elif neg >= 3:
            print(f"市场情绪: 谨慎 ({neg}个指数看空)")
        else:
            print(f"市场情绪: 中性")


# 便捷函数
def analyze_index_snapshot(index_code: str) -> IndexResult:
    """分析单个指数"""
    analyzer = IndexAnalyzer()
    return analyzer.analyze_index(index_code)


def analyze_all_indexes() -> List[IndexResult]:
    """分析所有指数"""
    analyzer = IndexAnalyzer()
    return analyzer.analyze_all()


def get_market_summary() -> Dict:
    """获取市场摘要"""
    analyzer = IndexAnalyzer()
    return analyzer.get_market_summary()


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_market_regime.py
# ══════════════════════════════════════════════════════════════════════════════
# """市场体制分类器 (v9.0.0 新增)
# ============================
# 识别指数所处的市场体制：牛市 / 熊市 / 震荡，并给出概率。
#
# 体制是所有技术信号解读的「背景」—— 同一个 RSI 超买，在牛市是强势延续，
# 在熊市是反弹卖点。本模块把体制检测从「散落在各处」收口为单一可信源，
# 供预测融合层（regime overlay）与自上而下报告复用。
#
# 分类依据（纯价格 + 可选 VIX）：
# - 价格相对 MA200（200 日均线是牛熊分水岭）
# - MA200 斜率（上升=多头基底）
# - 自高点回撤（drawdown）：小回撤=多头；深回撤=空头
# - 距 52 周高/低的位置
# - 可选：已实现波动率体制、VIX
#
# 输出 regime_score(-100..+100) + 三体制概率 + 切换信号。
#
# 注意：基于公开价格信号的启发式综合，非精确预测。
#
# 用法:
# from stock_researcher.index_analysis_market_regime import MarketRegimeClassifier
# reg = MarketRegimeClassifier().classify("sh000001")
# print(reg.regime, reg.probability)
# """

import math
from typing import Dict, List, Optional, Sequence
from dataclasses import dataclass, field


@dataclass
class RegimeResult:
    """市场体制分类结果"""
    code: str = ""
    regime: str = "震荡"            # 牛市/熊市/震荡
    probability: float = 0.0        # 主体制概率 0-1
    probabilities: Dict[str, float] = field(default_factory=dict)
    regime_score: float = 0.0       # -100(极熊)..+100(极牛)
    drawdown_from_high: float = 0.0  # 自高点回撤(小数, 0.2=20%)
    price_vs_ma200: str = "数据不足" # 上方/下方/数据不足
    ma200_slope: str = "未知"        # 上升/下降/走平
    distance_52w_high: float = 0.0   # 距52周高(% 负值)
    distance_52w_low: float = 0.0    # 距52周低(% 正值)
    signals: Dict = field(default_factory=dict)
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


# ════════════════════════════════════════════════════════════
# 纯函数层
# ════════════════════════════════════════════════════════════
def _clean(values: Sequence[float]) -> List[float]:
    out = []
    for v in values:
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f) and f > 0:
            out.append(f)
    return out


def sma(values: Sequence[float], n: int) -> Optional[float]:
    s = _clean(values)
    if n <= 0 or len(s) < n:
        return None
    return sum(s[-n:]) / n


def sma_series(values: Sequence[float], n: int) -> List[float]:
    """逐点 SMA（从第 n 个点起）。"""
    s = _clean(values)
    if len(s) < n or n <= 0:
        return []
    out = []
    for i in range(n, len(s) + 1):
        out.append(sum(s[i - n:i]) / n)
    return out


def max_drawdown(prices: Sequence[float]) -> float:
    """自历史最高点的最大回撤（小数，0.25=25%）。"""
    s = _clean(prices)
    if len(s) < 2:
        return 0.0
    peak = s[0]
    max_dd = 0.0
    for p in s:
        if p > peak:
            peak = p
        if peak > 0:
            dd = 1.0 - p / peak
            if dd > max_dd:
                max_dd = dd
    return max_dd


def drawdown_from_high(prices: Sequence[float]) -> float:
    """当前价相对历史最高的回撤（小数）。"""
    s = _clean(prices)
    if not s:
        return 0.0
    peak = max(s)
    if peak <= 0:
        return 0.0
    return max(0.0, 1.0 - s[-1] / peak)


def slope_pct(series: Sequence[float], n: int = 20) -> float:
    """末段 n 期的日均斜率百分比（>0 上升）。用首末线性近似。"""
    s = _clean(series)
    if n < 2 or len(s) < 2:
        return 0.0
    seg = s[-min(n, len(s)):]
    if len(seg) < 2 or seg[0] <= 0:
        return 0.0
    return (seg[-1] / seg[0] - 1.0) / (len(seg) - 1)  # 每期变化率


def classify_from_prices(
    prices: Sequence[float],
    ma_n: int = 200,
    dd_threshold_bull: float = 0.10,
    dd_threshold_bear: float = 0.20,
) -> Dict:
    """从价格序列推断体制（纯函数，离线可测）。

    返回 dict(regime, probability, probabilities, regime_score, drawdown_from_high,
              price_vs_ma200, ma200_slope, distance_52w_high, distance_52w_low, signals)
    """
    s = _clean(prices)
    if len(s) < max(ma_n, 60):
        return _neutral_result("数据不足（序列过短）")

    last = s[-1]
    ma = sma(s, ma_n)
    ma_series = sma_series(s, ma_n)
    dd = drawdown_from_high(s)

    # 1) 价格 vs MA200
    if ma is None or ma <= 0:
        return _neutral_result("MA 计算失败")
    above_ma = last > ma
    price_vs = "上方" if above_ma else "下方"

    # 2) MA200 斜率（上升/下降/走平）
    ma_slope = slope_pct(ma_series, n=min(20, len(ma_series))) if ma_series else 0.0
    if ma_slope > 1e-5:
        ma_slope_label = "上升"
    elif ma_slope < -1e-5:
        ma_slope_label = "下降"
    else:
        ma_slope_label = "走平"

    # 3) 距 52 周（约 252 日）高/低
    window = s[-min(252, len(s)):]
    high52, low52 = max(window), min(window)
    dist_high = (last / high52 - 1.0) * 100 if high52 > 0 else 0.0   # 负值
    dist_low = (last / low52 - 1.0) * 100 if low52 > 0 else 0.0      # 正值

    # ── 综合 regime_score（-100..+100）──
    score = 0.0
    # 价格 vs MA：±35
    score += 35 if above_ma else -35
    # MA 斜率：±25（走平 0）
    score += 25 if ma_slope > 1e-5 else (-25 if ma_slope < -1e-5 else 0)
    # 回撤：回撤越小越偏多。0 回撤→+30；回撤≥40%→-30
    dd_score = (0.40 - min(dd, 0.40)) / 0.40 * 60 - 30   # 映射到 -30..+30
    score += dd_score
    # 距 52 周高：贴近高点(+10)，贴近低点(-10)
    if dist_high > -5:
        score += 10
    if dist_low < 5:
        score -= 10

    score = max(-100.0, min(100.0, score))

    # ── 三体制概率 ──
    # 以 score 为中心，牛市=score>0 的强度，熊市=score<0，震荡=中间
    bull = max(0.0, score) / 100.0
    bear = max(0.0, -score) / 100.0
    sideways = 1.0 - bull - bear
    # 归一（保证和为 1，且各有最低 0.05）
    raw = {"牛市": bull + 0.05, "熊市": bear + 0.05, "震荡": sideways + 0.10}
    tot = sum(raw.values())
    probs = {k: round(v / tot, 3) for k, v in raw.items()}

    if score > 25:
        regime = "牛市"
    elif score < -25:
        regime = "熊市"
    else:
        regime = "震荡"

    return {
        "regime": regime,
        "probability": probs[regime],
        "probabilities": probs,
        "regime_score": round(score, 1),
        "drawdown_from_high": round(dd, 4),
        "price_vs_ma200": price_vs,
        "ma200_slope": ma_slope_label,
        "ma200_slope_value": round(ma_slope, 6),
        "distance_52w_high": round(dist_high, 2),
        "distance_52w_low": round(dist_low, 2),
        "signals": {"above_ma": above_ma, "ma": round(ma, 2), "last": round(last, 2)},
        "note": f"基于MA{ma_n}+回撤+52周位置综合",
    }


def _neutral_result(note: str) -> Dict:
    return {
        "regime": "震荡", "probability": 0.34,
        "probabilities": {"牛市": 0.33, "熊市": 0.33, "震荡": 0.34},
        "regime_score": 0.0, "drawdown_from_high": 0.0,
        "price_vs_ma200": "数据不足", "ma200_slope": "未知",
        "distance_52w_high": 0.0, "distance_52w_low": 0.0,
        "signals": {}, "note": note,
    }


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class MarketRegimeClassifier:
    """市场体制分类器（统一牛熊判定的可信源）。"""

    def classify(self, code: str, days: int = 280) -> RegimeResult:
        """对指数/标的做体制分类。

        Args:
            code: 指数代码（sh000001 / 100.SPX 等）或股票代码
            days: 拉取历史天数（需 ≥ MA200 + 余量）
        """
        prices = self._fetch_prices(code, days)
        if not prices:
            return RegimeResult(code=code, note="行情获取失败")
        d = classify_from_prices(prices)
        return RegimeResult(
            code=code,
            regime=d["regime"],
            probability=d["probability"],
            probabilities=d["probabilities"],
            regime_score=d["regime_score"],
            drawdown_from_high=d["drawdown_from_high"],
            price_vs_ma200=d["price_vs_ma200"],
            ma200_slope=d["ma200_slope"],
            distance_52w_high=d["distance_52w_high"],
            distance_52w_low=d["distance_52w_low"],
            signals=d["signals"],
            note=d["note"],
        )

    def _fetch_prices(self, code: str, days: int) -> List[float]:
        """A 股指数/股票走腾讯日K；全球指数走 global kline。"""
        try:
            c = str(code).lower()
            if c.startswith(("100.", "idx:")) or c in ("100.spx", "100.hsi"):
                from stock_researcher.data_global_market import fetch_global_kline
                kl = fetch_global_kline(f"idx:{code}", days=days) or []
                return [float(k.get("close", 0)) for k in kl
                        if isinstance(k, dict) and k.get("close")]
            # A 股：sh/sz 前缀或纯数字
            from stock_researcher.data_market import MarketData
            md = MarketData()
            if c.startswith("sh") or c.startswith("sz"):
                prefix = c[:2]
                num = c[2:]
                k = md.fetch_history(num, days=days, prefix=prefix) or {}
            else:
                k = md.fetch_history(code, days=days) or {}
            return [float(p) for p in k.get("closes", []) if p is not None]
        except Exception:
            return []

    @staticmethod
    def format(r: RegimeResult) -> str:
        probs = " ".join(f"{k}:{v:.0%}" for k, v in r.probabilities.items())
        return (
            f"市场体制: {r.regime} (置信{r.probability:.0%}) | {probs}\n"
            f"  体制分{r.regime_score:+.0f} | 价格在MA200{r.price_vs_ma200} "
            f"(MA斜率{r.ma200_slope}) | 回撤{r.drawdown_from_high:.1%}\n"
            f"  距52周高{r.distance_52w_high:+.1f}% 距52周低{r.distance_52w_low:+.1f}%"
        )


def classify_market_regime(code: str) -> RegimeResult:
    """便捷函数：市场体制分类。"""
    return MarketRegimeClassifier().classify(code)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_volatility_regime.py
# ══════════════════════════════════════════════════════════════════════════════
# """波动率体制分析 (v9.0.0 新增)
# ============================
# 波动率体制（Volatility Regime）—— 衡量市场恐慌/平静程度。
#
# 波动率本身有「聚集」与「均值回归」特性：低波动后常延续平静（多头友好），
# 波动率急剧扩张往往伴随下跌/恐慌。识别当前波动体制对择时与仓位至关重要。
#
# 本模块计算：
# - 已实现波动率（20d/60d 年化）
# - 体制标签：低波动 / 扩张 / 高波动 / 压缩
# - 波动率的波动（vol-of-vol）
# - 当前波动率相对历史的分位
# - 可选：接线 GarchForecaster 做波动率预测
#
# 纯函数离线可测 + 优雅降级。
#
# 用法:
# from stock_researcher.index_analysis_volatility_regime import VolatilityRegimeAnalyzer
# v = VolatilityRegimeAnalyzer().analyze("sh000001")
# print(v.regime, v.realized_vol_20d)
# """


@dataclass
class VolatilityResult:
    """波动率体制结果"""
    code: str = ""
    realized_vol_20d: float = 0.0    # 年化已实现波动率(%)
    realized_vol_60d: float = 0.0
    vol_of_vol: float = 0.0         # 波动率的波动（20d vol 序列标准差）
    vol_percentile: float = 50.0     # 当前20d vol 在历史中的百分位 0-100
    regime: str = "未知"             # 低波动/扩张/高波动/压缩/未知
    bull_friendly: bool = False      # 低波动+未扩张 → 多头友好
    forecast_vol: Optional[float] = None  # GARCH 预测（可选）
    signals: Dict = field(default_factory=dict)
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


def log_returns(prices: Sequence[float]) -> List[float]:
    """日对数收益。"""
    s = _clean(prices)
    if len(s) < 2:
        return []
    return [math.log(s[i] / s[i - 1]) for i in range(1, len(s)) if s[i - 1] > 0]


def realized_vol(prices: Sequence[float], n: int = 20, annualize: int = 252) -> float:
    """末段 n 期日收益年化波动率（小数，如 0.18=18%）。"""
    r = log_returns(prices)
    if len(r) < n or n < 2:
        # 不足 n 时用全部可用
        if len(r) < 5:
            return 0.0
        window = r
    else:
        window = r[-n:]
    m = sum(window) / len(window)
    var = sum((x - m) ** 2 for x in window) / (len(window) - 1)
    return math.sqrt(var) * math.sqrt(annualize)


def vol_percentile(prices: Sequence[float], n: int = 20, anchor_n: int = 20) -> float:
    """当前 n 期已实现 vol 在「过去各滚动窗口 vol」中的百分位（0-100）。

    anchor_n: 用于历史比较的滚动 vol 序列长度（约近一年）。
    """
    r = log_returns(prices)
    if len(r) < n + anchor_n:
        return 50.0
    # 滚动 n 期 vol（年化）
    annual = math.sqrt(252)
    rolling = []
    for i in range(n, len(r) + 1):
        w = r[i - n:i]
        if len(w) >= 2:
            m = sum(w) / len(w)
            var = sum((x - m) ** 2 for x in w) / (len(w) - 1)
            rolling.append(math.sqrt(var) * annual)
    if len(rolling) < 5:
        return 50.0
    current = rolling[-1]
    history = rolling[-min(anchor_n * 5, len(rolling)):]
    less = sum(1 for v in history if v < current)
    equal = sum(1 for v in history if v == current)
    nn = len(history)
    if nn <= 1:
        return 50.0
    avg_pos = less + (equal - 1) / 2.0
    return avg_pos / (nn - 1) * 100.0


def vol_regime_label(
    rv20: float, rv60: float,
    low_threshold: float = 0.12, high_threshold: float = 0.25,
) -> str:
    """波动率体制标签。

    判定顺序（优先级）：
      1. 高波动：20d vol ≥ 25%（绝对高位优先）
      2. 压缩：20d 相对 60d 显著回落（ratio ≤ 0.70，波动收敛中）
      3. 扩张：20d 相对 60d 显著放大（ratio ≥ 1.30，波动放大中，常伴下跌）
      4. 低波动：20d vol ≤ 12%
      5. 中性

    「扩张/压缩」需强相对变化才触发，避免微小波动误判为体制转换。
    """
    if rv20 <= 0 or rv60 <= 0:
        return "未知"
    if rv20 >= high_threshold:
        return "高波动"
    ratio = rv20 / rv60
    if ratio <= 0.70:
        return "压缩"
    if ratio >= 1.30:
        return "扩张"
    if rv20 <= low_threshold:
        return "低波动"
    return "中性"


def is_bull_friendly(rv20: float, rv60: float, regime: str) -> bool:
    """低波动且未扩张 → 多头友好（趋势延续概率高）。"""
    return regime in ("低波动", "压缩") and rv20 > 0 and rv20 < 0.20


def rolling_vol_series(prices: Sequence[float], n: int = 20) -> List[float]:
    """滚动 n 期年化波动率序列（用于 vol-of-vol）。"""
    r = log_returns(prices)
    annual = math.sqrt(252)
    out = []
    for i in range(n, len(r) + 1):
        w = r[i - n:i]
        if len(w) >= 2:
            m = sum(w) / len(w)
            var = sum((x - m) ** 2 for x in w) / (len(w) - 1)
            out.append(math.sqrt(var) * annual)
    return out


def vol_of_vol(prices: Sequence[float], n: int = 20) -> float:
    """波动率的波动（滚动 vol 序列的标准差）。"""
    series = rolling_vol_series(prices, n)
    if len(series) < 2:
        return 0.0
    m = sum(series) / len(series)
    var = sum((x - m) ** 2 for x in series) / (len(series) - 1)
    return math.sqrt(var)


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class VolatilityRegimeAnalyzer:
    """波动率体制分析器。"""

    def analyze(self, code: str, days: int = 260) -> VolatilityResult:
        prices = self._fetch_prices(code, days)
        if not prices or len(prices) < 30:
            return VolatilityResult(code=code, note="行情数据不足")
        return self.analyze_from_prices(code, prices)

    def analyze_from_prices(self, code: str, prices: Sequence[float]) -> VolatilityResult:
        """从已有价格序列分析（便于复用 / 测试）。"""
        rv20 = realized_vol(prices, 20)
        rv60 = realized_vol(prices, 60)
        vov = vol_of_vol(prices, 20)
        pct = vol_percentile(prices, 20)
        regime = vol_regime_label(rv20, rv60)
        bull = is_bull_friendly(rv20, rv60, regime)

        # 可选 GARCH 预测（缺失自动跳过）
        forecast = None
        try:
            from stock_researcher.quantitative_garch_model import GarchForecaster
            gf = GarchForecaster()
            res = gf.analyze_volatility_regime(list(prices))
            # 不同实现返回字段不一，尽力取
            if isinstance(res, dict):
                forecast = res.get("forecast_vol") or res.get("next_vol")
        except Exception:
            pass

        return VolatilityResult(
            code=code,
            realized_vol_20d=round(rv20 * 100, 2),
            realized_vol_60d=round(rv60 * 100, 2),
            vol_of_vol=round(vov * 100, 4),
            vol_percentile=round(pct, 1),
            regime=regime,
            bull_friendly=bull,
            forecast_vol=round(forecast * 100, 2) if forecast else None,
            signals={"rv20": round(rv20, 4), "rv60": round(rv60, 4),
                     "ratio_20_60": round(rv20 / rv60, 3) if rv60 else 0},
            note="基于20/60日已实现波动率",
        )

    def _fetch_prices(self, code: str, days: int) -> List[float]:
        try:
            c = str(code).lower()
            if c.startswith(("100.", "idx:")):
                from stock_researcher.data_global_market import fetch_global_kline
                kl = fetch_global_kline(f"idx:{code}", days=days) or []
                return [float(k.get("close", 0)) for k in kl
                        if isinstance(k, dict) and k.get("close")]
            from stock_researcher.data_market import MarketData
            md = MarketData()
            if c.startswith("sh") or c.startswith("sz"):
                k = md.fetch_history(c[2:], days=days, prefix=c[:2]) or {}
            else:
                k = md.fetch_history(code, days=days) or {}
            return [float(p) for p in k.get("closes", []) if p is not None]
        except Exception:
            return []

    @staticmethod
    def format(v: VolatilityResult) -> str:
        fc = f" 预测{v.forecast_vol:.1f}%" if v.forecast_vol else ""
        return (
            f"波动率体制: {v.regime}{'(多头友好)' if v.bull_friendly else ''} | "
            f"20d年化{v.realized_vol_20d:.1f}% 60d{v.realized_vol_60d:.1f}% "
            f"历史分位{v.vol_percentile:.0f}% vol-of-vol{v.vol_of_vol:.2f}{fc}"
        )


def analyze_volatility(code: str) -> VolatilityResult:
    """便捷函数：波动率体制。"""
    return VolatilityRegimeAnalyzer().analyze(code)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_market_structure.py
# ══════════════════════════════════════════════════════════════════════════════
# """市场结构分析 (v9.0.0 新增)
# ==========================
# 市场结构（Market Structure）—— 用「高低点序列」客观判定趋势。
#
# 均线、RSI 等滞后且易震荡；而「更高的高点 HH + 更高的低点 HL」是趋势最纯粹的定义。
# 本模块用摆动点（swing pivots）识别结构，避免主观画线。
#
# 计算：
# - 摆动高点/低点（枢轴）
# - 趋势结构：HH-HL（上升）/ LH-LL（下降）/ 纠缠（震荡）
# - 关键位：近期枢轴阻力/支撑、ATR、距 MA200/52 周高低
# - 结构破位信号：最近低点被跌破（上升结构转弱）
#
# 纯函数离线可测 + 优雅降级。
#
# 用法:
# from stock_researcher.index_analysis_market_structure import MarketStructureAnalyzer
# ms = MarketStructureAnalyzer().analyze("sh000001")
# print(ms.trend_structure, ms.support, ms.resistance)
# """

from typing import List, Optional, Sequence, Tuple


@dataclass
class StructureResult:
    """市场结构结果"""
    code: str = ""
    trend_structure: str = "未知"     # 上升/下降/震荡/未知
    structure_strength: float = 0.0   # -100..+100（>0 上升结构强度）
    swing_highs: List[float] = field(default_factory=list)
    swing_lows: List[float] = field(default_factory=list)
    resistance: float = 0.0           # 近期枢轴阻力
    support: float = 0.0              # 近期枢轴支撑
    atr: float = 0.0                  # 14 期 ATR（价格量级）
    distance_to_resistance: float = 0.0   # 距阻力(%)
    distance_to_support: float = 0.0       # 距支撑(%)
    broken_down: bool = False         # 最近低点被跌破（上升结构转弱）
    broken_up: bool = False           # 最近高点被突破（下降结构转强）
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


def find_swing_highs(prices: Sequence[float], k: int = 3) -> List[float]:
    """摆动高点：局部窗口(2k+1)内最高的点。k 为左右各看几期。"""
    s = _clean(prices)
    if len(s) < 2 * k + 1:
        return []
    highs = []
    for i in range(k, len(s) - k):
        window = s[i - k:i + k + 1]
        if s[i] == max(window) and s[i] > s[i - 1] and s[i] > s[i + 1]:
            highs.append(s[i])
    return highs


def find_swing_lows(prices: Sequence[float], k: int = 3) -> List[float]:
    """摆动低点。"""
    s = _clean(prices)
    if len(s) < 2 * k + 1:
        return []
    lows = []
    for i in range(k, len(s) - k):
        window = s[i - k:i + k + 1]
        if s[i] == min(window) and s[i] < s[i - 1] and s[i] < s[i + 1]:
            lows.append(s[i])
    return lows


def trend_structure_from_swings(
    highs: Sequence[float], lows: Sequence[float],
) -> Tuple[str, float]:
    """由最近几个摆动高低点判定结构。

    HH（更高高点）+ HL（更高低点）→ 上升
    LH（更低高点）+ LL（更低低点）→ 下降
    混合/不足 → 震荡
    返回 (结构标签, 强度 -100..+100)。
    """
    h = [float(x) for x in highs if x is not None]
    l = [float(x) for x in lows if x is not None]
    if len(h) < 2 or len(l) < 2:
        return "震荡", 0.0

    # 取最近 N 个比较方向
    hh_count = sum(1 for i in range(1, min(len(h), 4)) if h[-i] > h[-i - 1])   # 高点抬高
    lh_count = sum(1 for i in range(1, min(len(h), 4)) if h[-i] < h[-i - 1])
    hl_count = sum(1 for i in range(1, min(len(l), 4)) if l[-i] > l[-i - 1])   # 低点抬高
    ll_count = sum(1 for i in range(1, min(len(l), 4)) if l[-i] < l[-i - 1])

    bull = hh_count + hl_count
    bear = lh_count + ll_count
    total = bull + bear
    if total == 0:
        return "震荡", 0.0
    score = (bull - bear) / total * 100.0
    if score > 34:
        return "上升", score
    if score < -34:
        return "下降", score
    return "震荡", score


def atr(prices: Sequence[float], n: int = 14) -> float:
    """简化 ATR：用日收益绝对值的 n 期均值近似（无 high/low 时）。

    真 ATR 需 (high-low) 与前收；这里价格序列只有 close，用 |Δclose| 均值近似 True Range。
    """
    s = _clean(prices)
    if len(s) < n + 1 or n <= 0:
        return 0.0
    trs = [abs(s[i] - s[i - 1]) for i in range(len(s) - n, len(s)) if s[i - 1] > 0]
    if not trs:
        return 0.0
    return sum(trs) / len(trs)


def nearest_levels(
    prices: Sequence[float],
    swing_highs: Sequence[float],
    swing_lows: Sequence[float],
) -> Tuple[float, float]:
    """最近的上方阻力（≤现价的最高摆动高 / 否则 52w 高）与下方支撑。"""
    s = _clean(prices)
    if not s:
        return 0.0, 0.0
    last = s[-1]
    highs_below = [h for h in swing_highs if h >= last]
    lows_below = [l for l in swing_lows if l <= last]
    resistance = min(highs_below) if highs_below else max(s)
    support = max(lows_below) if lows_below else min(s)
    return resistance, support


def break_signals(
    prices: Sequence[float],
    swing_highs: Sequence[float],
    swing_lows: Sequence[float],
) -> Tuple[bool, bool]:
    """最近摆动低点被跌破(broken_down)；最近摆动高点被突破(broken_up)。"""
    s = _clean(prices)
    if not s:
        return False, False
    last = s[-1]
    broken_down = bool(swing_lows) and last < swing_lows[-1] * 0.995
    broken_up = bool(swing_highs) and last > swing_highs[-1] * 1.005
    return broken_down, broken_up


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class MarketStructureAnalyzer:
    """市场结构分析器。"""

    def analyze(self, code: str, days: int = 160) -> StructureResult:
        prices = self._fetch_prices(code, days)
        if not prices or len(prices) < 30:
            return StructureResult(code=code, note="行情数据不足")
        return self.analyze_from_prices(code, prices)

    def analyze_from_prices(self, code: str, prices: Sequence[float]) -> StructureResult:
        s = _clean(prices)
        sh = find_swing_highs(s, k=3)
        sl = find_swing_lows(s, k=3)
        structure, strength = trend_structure_from_swings(sh, sl)
        res, sup = nearest_levels(s, sh, sl)
        a = atr(s, 14)
        last = s[-1]
        bdown, bup = break_signals(s, sh, sl)

        dist_res = (last / res - 1.0) * 100 if res > 0 else 0.0
        dist_sup = (last / sup - 1.0) * 100 if sup > 0 else 0.0

        return StructureResult(
            code=code,
            trend_structure=structure,
            structure_strength=round(strength, 1),
            swing_highs=[round(x, 2) for x in sh[-6:]],
            swing_lows=[round(x, 2) for x in sl[-6:]],
            resistance=round(res, 2),
            support=round(sup, 2),
            atr=round(a, 4),
            distance_to_resistance=round(dist_res, 2),
            distance_to_support=round(dist_sup, 2),
            broken_down=bdown,
            broken_up=bup,
            note=f"基于{len(s)}日摆动点(k=3)",
        )

    def _fetch_prices(self, code: str, days: int) -> List[float]:
        try:
            c = str(code).lower()
            if c.startswith(("100.", "idx:")):
                from stock_researcher.data_global_market import fetch_global_kline
                kl = fetch_global_kline(f"idx:{code}", days=days) or []
                return [float(k.get("close", 0)) for k in kl
                        if isinstance(k, dict) and k.get("close")]
            from stock_researcher.data_market import MarketData
            md = MarketData()
            if c.startswith("sh") or c.startswith("sz"):
                k = md.fetch_history(c[2:], days=days, prefix=c[:2]) or {}
            else:
                k = md.fetch_history(code, days=days) or {}
            return [float(p) for p in k.get("closes", []) if p is not None]
        except Exception:
            return []

    @staticmethod
    def format(ms: StructureResult) -> str:
        brk = []
        if ms.broken_down:
            brk.append("⚠低点破位")
        if ms.broken_up:
            brk.append("高点突破")
        brk_s = (" ".join(brk)) if brk else "无破位"
        return (
            f"市场结构: {ms.trend_structure}(强度{ms.structure_strength:+.0f}) | "
            f"阻力{ms.resistance}({ms.distance_to_resistance:+.1f}%) "
            f"支撑{ms.support}({ms.distance_to_support:+.1f}%) ATR{ms.atr:.2f} | {brk_s}"
        )


def analyze_market_structure(code: str) -> StructureResult:
    """便捷函数：市场结构。"""
    return MarketStructureAnalyzer().analyze(code)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_market_internals.py
# ══════════════════════════════════════════════════════════════════════════════
# """市场内含分析 (v9.0.0 新增)
# ==========================
# 市场内含（Market Internals）—— 指数「内部」的广度健康度。
#
# 指数点位可能被少数权重股操纵，但「全市场多少股票在涨」无法伪装。
# 内含指标是识别真假牛市、顶/底的领先信号：
# - 涨跌家数（A/D）与涨跌比
# - 新高/新低家数
# - McClellan 震荡子（EMA(19) - EMA(39) of (advancers - decliners)）
# - 宽度超买/超卖
#
# 混合数据策略：头部指数（沪深300/创业板/科创50）用真实成分股全量历史；
# 其余用代表股篮子代理。每条结果标注 data_mode。
#
# 纯函数离线可测 + 真实成分股收盘价 + 优雅降级。
#
# 用法:
# from stock_researcher.index_analysis_market_internals import MarketInternalsAnalyzer
# mi = MarketInternalsAnalyzer().analyze("sh000300")
# """

# 头部指数 → 真实成分股清单（混合策略中的「full」档；此处给精简权威篮子，
# 完整 300/100 成分股可经 data/index_constituents 注入更大清单）
INDEX_BASKET = {
    "sh000300": ["600519", "601318", "600036", "000858", "600276", "601012",
                 "300750", "000333", "600900", "601166", "002594", "601398"],
    "sz399006": ["300750", "300059", "300015", "300760", "300124", "300498",
                 "300142", "300760", "300033", "300012"],
    "sh000688": ["688981", "688041", "688256", "688111", "688599", "688036",
                 "688012", "688169"],
    "100.SPX": ["AAPL", "MSFT", "AMZN", "NVDA", "GOOGL", "META", "TSLA", "BRK"],
    "100.NDX": ["AAPL", "MSFT", "AMZN", "NVDA", "GOOGL", "META", "TSLA", "AVGO"],
    "100.HSI": ["00700", "09988", "00005", "00939", "01299", "03690", "00388", "00002"],
}


@dataclass
class InternalsResult:
    """市场内含结果"""
    code: str = ""
    data_mode: str = "proxy"
    n_stocks: int = 0
    advancers: int = 0
    decliners: int = 0
    unchanged: int = 0
    ad_ratio: float = 0.0          # 涨跌比
    net_ad: int = 0                # adv - decl（净上涨家数）
    new_highs_20: int = 0
    new_lows_20: int = 0
    mcclellan: float = 0.0         # McClellan 震荡子
    breadth_status: str = "中性"    # 超买/超卖/中性
    health: str = "中性"            # 健康/偏弱/过热/冰点/中性
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


def daily_ad_series(closes_by_code: Dict[str, Sequence[float]]) -> List[int]:
    """逐日净上涨家数序列（adv - decl）。按最短公共窗口末端对齐。

    每日：对每只股票比较当日 vs 前日涨跌。
    """
    cleaned = {c: _clean(v) for c, v in closes_by_code.items() if len(_clean(v)) >= 2}
    if not cleaned:
        return []
    min_len = min(len(v) for v in cleaned.values())
    if min_len < 2:
        return []
    codes = list(cleaned.keys())
    series = []
    for i in range(1, min_len):
        adv = dec = 0
        for c in codes:
            v = cleaned[c]
            if v[i] > v[i - 1] * 1.0005:
                adv += 1
            elif v[i] < v[i - 1] * 0.9995:
                dec += 1
        series.append(adv - dec)
    return series


def ema(values: Sequence[float], period: int) -> List[float]:
    """指数移动平均序列（长度与输入一致，前 period-1 用逐步展开）。"""
    v = [float(x) for x in values if x is not None]
    if not v or period <= 0:
        return []
    k = 2.0 / (period + 1)
    out = [v[0]]
    for x in v[1:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def mcclellan_oscillator(net_ad_series: Sequence[int],
                         fast: int = 19, slow: int = 39) -> float:
    """McClellan 震荡子 = EMA(net_ad,19) - EMA(net_ad,39)。末值。"""
    v = [float(x) for x in net_ad_series if x is not None]
    if len(v) < slow + 5:
        return 0.0
    e_fast = ema(v, fast)
    e_slow = ema(v, slow)
    if not e_fast or not e_slow:
        return 0.0
    return e_fast[-1] - e_slow[-1]


def breadth_status_from_mcclellan(mcc: float, total_stocks: int) -> str:
    """McClellan 相对规模 → 超买/超卖/中性。阈值随总家数缩放。"""
    if total_stocks <= 0:
        return "中性"
    norm = mcc / total_stocks
    if norm > 0.3:
        return "超买"
    if norm < -0.3:
        return "超卖"
    return "中性"


def new_highs_lows(closes_by_code: Dict[str, Sequence[float]], window: int) -> tuple:
    hi = lo = 0
    for vals in closes_by_code.values():
        s = _clean(vals)
        if len(s) < window or window < 2:
            continue
        win = s[-window:]
        if abs(s[-1] - max(win)) < 1e-6:
            hi += 1
        if abs(s[-1] - min(win)) < 1e-6:
            lo += 1
    return hi, lo


def health_from_internals(pct_above_ma20: float, new_hi: int, new_lo: int) -> str:
    if pct_above_ma20 >= 80:
        return "过热"
    if pct_above_ma20 <= 20:
        return "冰点"
    if new_hi >= 2 * max(new_lo, 1):
        return "健康"
    if new_lo >= 2 * max(new_hi, 1):
        return "偏弱"
    return "中性"


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class MarketInternalsAnalyzer:
    """市场内含分析器（混合数据策略）。"""

    def __init__(self, constituents_provider=None):
        self._provider = constituents_provider

    def _resolve(self, code: str):
        """返回 (codes, data_mode)。优先 provider → 头部篮子 → 空。"""
        if self._provider:
            try:
                codes = list(self._provider(code) or [])
                if codes:
                    return codes, "full"
            except Exception:
                pass
        if code in INDEX_BASKET:
            return list(INDEX_BASKET[code]), "full"
        return [], "proxy"

    def _fetch_closes(self, codes, days=60):
        if not codes:
            return {}
        try:
            from stock_researcher.data_batch import fetch_batch_concurrent
            from stock_researcher.data_market import MarketData
            md = MarketData()
            raw = fetch_batch_concurrent(
                md.fetch_history, codes, max_workers=5,
                sleep_between=0.2, days=days,
            )
            out = {}
            for c, v in raw.items():
                cl = (v or {}).get("closes", []) if isinstance(v, dict) else []
                if cl:
                    out[c] = [float(p) for p in cl if p is not None]
            return out
        except Exception:
            return {}

    def analyze(self, code: str, days: int = 60) -> InternalsResult:
        codes, data_mode = self._resolve(code)
        if not codes:
            return InternalsResult(code=code, note="无成分股清单（可用 constituents_provider 注入）")

        closes = self._fetch_closes(codes, days)
        if not closes:
            return InternalsResult(code=code, data_mode=data_mode, note="行情获取失败")

        # 涨跌家数（最后一日）
        adv = dec = unch = 0
        for vals in closes.values():
            s = _clean(vals)
            if len(s) < 2:
                continue
            r = s[-1] / s[-2] - 1.0
            if r > 0.0005:
                adv += 1
            elif r < -0.0005:
                dec += 1
            else:
                unch += 1

        # McClellan
        net_series = daily_ad_series(closes)
        mcc = mcclellan_oscillator(net_series) if len(net_series) >= 44 else 0.0
        status = breadth_status_from_mcclellan(mcc, len(closes))

        # 新高新低 + %above MA20
        hi20, lo20 = new_highs_lows(closes, 20)
        try:
            from stock_researcher.sector_analysis_breadth import pct_above_ma
            p20 = pct_above_ma(closes, 20)
        except Exception:
            p20 = 50.0
        health = health_from_internals(p20, hi20, lo20)

        return InternalsResult(
            code=code, data_mode=data_mode, n_stocks=len(closes),
            advancers=adv, decliners=dec, unchanged=unch,
            ad_ratio=round(adv / dec, 2) if dec > 0 else float(adv),
            net_ad=adv - dec,
            new_highs_20=hi20, new_lows_20=lo20,
            mcclellan=round(mcc, 1),
            breadth_status=status,
            health=health,
            note=f"基于{len(closes)}只成分股/{data_mode}",
        )

    @staticmethod
    def format(mi: InternalsResult) -> str:
        return (
            f"[{mi.code}] 内含: 涨跌 {mi.advancers}/{mi.decliners}"
            f"(比{mi.ad_ratio:.1f}) 净{mi.net_ad:+d} | "
            f"新高/低 {mi.new_highs_20}/{mi.new_lows_20} | "
            f"McClellan{mi.mcclellan:+.0f} {mi.breadth_status} | "
            f"健康:{mi.health} ({mi.data_mode})"
        )


def analyze_market_internals(code: str) -> InternalsResult:
    """便捷函数：市场内含。"""
    return MarketInternalsAnalyzer().analyze(code)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_index_valuation.py
# ══════════════════════════════════════════════════════════════════════════════
# """指数估值分析 (v9.0.0 新增)
# ============================
# 指数级 PE/PB 估值与历史分位。
#
# v8.0 已为「个股」做了真实 PE/PB 历史分位（fundamental.get_valuation），
# 但「指数」估值仍用粗阈值（PE<15 算低）。本模块补齐指数级真实估值：
#
# 数据获取（多级降级，绝不编造分位）：
# 1. 东财数据中心「指数估值」报表 → 真实 PE/PB 历史序列 → 真实分位
# 2. 指数实时行情中的 pe/pb 字段 → 真实快照（分位标注 unavailable）
# 3. 成分股 PE 聚合（加权/中位）→ 真实代理（data_mode="aggregate"）
#
# 每条结果标注 data_mode：index_report | quote_snapshot | aggregate | unavailable。
# 分位仅在确有历史序列时计算，否则为 None（诚实优于编造）。
#
# 纯函数离线可测 + 优雅降级。
#
# 用法:
# from stock_researcher.index_analysis_index_valuation import IndexValuation
# v = IndexValuation().classify("sh000300")
# print(v.pe, v.pe_percentile, v.valuation_label)
# """

import json
import urllib.parse
from typing import List, Optional, Sequence


@dataclass
class IndexValuationResult:
    """指数估值结果"""
    code: str = ""
    pe: Optional[float] = None
    pb: Optional[float] = None
    pe_percentile: Optional[float] = None    # 0-100，无历史时 None（不编造）
    pb_percentile: Optional[float] = None
    history_len: int = 0
    data_mode: str = "unavailable"           # index_report|quote_snapshot|aggregate|unavailable
    valuation_score: float = 0.0             # -100(极便宜)..+100(极贵)
    valuation_label: str = "未知"            # 极度低估/低估/合理/高估/极度高估/未知
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


# ════════════════════════════════════════════════════════════
# 纯函数层
# ════════════════════════════════════════════════════════════
def percentile_of(value: float, history: Sequence[float]) -> Optional[float]:
    """value 在 history 中的百分位（竞争法，min→0/max→100）。数据不足返回 None。"""
    h = [float(x) for x in history if x is not None and math.isfinite(float(x)) and float(x) > 0]
    n = len(h)
    if n < 5 or value <= 0:
        return None
    less = sum(1 for v in h if v < value)
    equal = sum(1 for v in h if v == value)
    avg_pos = less + (equal - 1) / 2.0
    return avg_pos / (n - 1) * 100.0


def valuation_score_from_percentile(percentile: Optional[float]) -> float:
    """分位 → 估值分：分位越高越贵（+100），50 为合理。无分位返回 0。"""
    if percentile is None:
        return 0.0
    # percentile 0→-100(便宜), 50→0, 100→+100(贵)
    return (percentile - 50.0) * 2.0


def valuation_score_from_pe(pe: float, market: str = "cn") -> float:
    """无分位时，用市场特定 PE 阈值近似估值分（粗略，仅作 fallback）。"""
    if pe <= 0:
        return 0.0
    if market in ("us", "jp"):
        cheap, expensive = 15, 25
    elif market in ("hk", "uk", "de", "fr"):
        cheap, expensive = 9, 18
    else:
        cheap, expensive = 11, 22
    mid = (cheap + expensive) / 2.0
    # pe=cheap → -40, mid → 0, expensive → +40，外推封顶 ±60
    if pe <= mid:
        score = (pe - mid) / (mid - cheap) * 40 if mid > cheap else 0
    else:
        score = (pe - mid) / (expensive - mid) * 40 if expensive > mid else 0
    return max(-60.0, min(60.0, score))


def valuation_label_from_score(score: float) -> str:
    if score <= -60:
        return "极度低估"
    if score <= -25:
        return "低估"
    if score < 25:
        return "合理"
    if score < 60:
        return "高估"
    return "极度高估"


def aggregate_pe(pe_list: Sequence[float]) -> Optional[float]:
    """成分股 PE 中位数（剔除负值/None）。"""
    vals = sorted(float(x) for x in pe_list if x and float(x) > 0)
    if not vals:
        return None
    n = len(vals)
    return vals[n // 2] if n % 2 == 1 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class IndexValuation:
    """指数估值分析器（多级真实数据降级）。"""

    # 东财指数估值报表（best-effort；reportName 失败则降级）
    _DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"

    def classify(self, code: str, market: str = "cn") -> IndexValuationResult:
        # 1) 尝试真实历史序列
        series = self._fetch_index_valuation_series(code)
        if series and series.get("pe_history"):
            pe_hist = series["pe_history"]
            pb_hist = series.get("pb_history", [])
            pe = pe_hist[-1] if pe_hist else None
            pb = pb_hist[-1] if pb_hist else None
            pe_pct = percentile_of(pe, pe_hist) if pe else None
            pb_pct = percentile_of(pb, pb_hist) if pb and pb_hist else None
            score = valuation_score_from_percentile(pe_pct) if pe_pct is not None else 0.0
            return IndexValuationResult(
                code=code, pe=round(pe, 2) if pe else None,
                pb=round(pb, 2) if pb else None,
                pe_percentile=round(pe_pct, 1) if pe_pct is not None else None,
                pb_percentile=round(pb_pct, 1) if pb_pct is not None else None,
                history_len=len(pe_hist), data_mode="index_report",
                valuation_score=round(score, 1),
                valuation_label=valuation_label_from_score(score),
                note=f"真实历史分位(东财报表,{len(pe_hist)}期)",
            )

        # 2) 实时快照 PE/PB
        snap = self._fetch_quote_pe(code)
        if snap and (snap.get("pe") or snap.get("pb")):
            pe = snap.get("pe")
            pb = snap.get("pb")
            score = valuation_score_from_pe(pe or 0, market)
            return IndexValuationResult(
                code=code,
                pe=round(pe, 2) if pe else None,
                pb=round(pb, 2) if pb else None,
                pe_percentile=None,
                history_len=0, data_mode="quote_snapshot",
                valuation_score=round(score, 1),
                valuation_label=valuation_label_from_score(score) + "(无分位)",
                note="仅快照PE/PB，历史分位unavailable",
            )

        # 3) 成分股聚合
        agg_pe = self._aggregate_constituent_pe(code)
        if agg_pe:
            score = valuation_score_from_pe(agg_pe, market)
            return IndexValuationResult(
                code=code, pe=round(agg_pe, 2),
                pe_percentile=None, history_len=0, data_mode="aggregate",
                valuation_score=round(score, 1),
                valuation_label=valuation_label_from_score(score) + "(成分聚合)",
                note="成分股PE中位数代理，非指数官方PE",
            )

        return IndexValuationResult(
            code=code, data_mode="unavailable",
            note="指数估值数据不可用",
        )

    # ── 东财指数估值历史序列（best-effort） ──
    def _fetch_index_valuation_series(self, code: str) -> dict:
        secid = self._to_secid(code)
        if not secid:
            return {}
        params = {
            "sortColumns": "TRADE_DATE", "sortTypes": "-1",
            "pageSize": "250", "pageNumber": "1",
            "reportName": "RPT_INDEX_VALUATION",
            "filter": f'(SECURITY_CODE="{secid}")',
        }
        url = self._DC_URL + "?" + urllib.parse.urlencode(params)
        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
            data = json.loads(raw)
            rows = (data.get("result") or {}).get("data") or []
            if not rows:
                return {}
            rows = list(reversed(rows))  # 升序
            pe_hist = [float(r.get("PE", 0) or 0) for r in rows]
            pb_hist = [float(r.get("PB", 0) or 0) for r in rows]
            return {"pe_history": pe_hist, "pb_history": pb_hist}
        except Exception:
            return {}

    # ── 实时快照 pe/pb ──
    def _fetch_quote_pe(self, code: str) -> dict:
        try:
            from stock_researcher.data_global_market import _CLIENT
            secid = self._to_secid(code)
            if not secid:
                return {}
            q = _CLIENT.get_quote(secid) or {}
            pe = q.get("pe")
            pb = q.get("pb")
            if pe or pb:
                return {"pe": pe, "pb": pb}
        except Exception:
            pass
        return {}

    # ── 成分股 PE 聚合（真实个股 PE） ──
    def _aggregate_constituent_pe(self, code: str) -> Optional[float]:
        try:
            from stock_researcher.data_fundamental import FundamentalData
            basket = INDEX_BASKET.get(code, [])
            if not basket:
                return None
            fd = FundamentalData()
            pes = []
            for c in basket:
                v = fd.get_valuation(c, history_len=1) or {}
                pe = v.get("pe")
                if pe and float(pe) > 0:
                    pes.append(float(pe))
            return aggregate_pe(pes)
        except Exception:
            return None

    @staticmethod
    def _to_secid(code: str) -> str:
        c = str(code)
        if c.startswith("sh"):
            return "1." + c[2:]
        if c.startswith("sz"):
            return "0." + c[2:]
        if c.startswith("100."):
            return c
        return c

    @staticmethod
    def format(v: IndexValuationResult) -> str:
        pe_s = f"PE{v.pe:.1f}" if v.pe else "PE-"
        pct_s = f"(分位{v.pe_percentile:.0f}%)" if v.pe_percentile is not None else "(无分位)"
        return f"[{v.code}] {pe_s}{pct_s} {v.valuation_label} 分{v.valuation_score:+.0f} ({v.data_mode})"


def classify_index_valuation(code: str, market: str = "cn") -> IndexValuationResult:
    """便捷函数：指数估值。"""
    return IndexValuation().classify(code, market=market)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_index_forecast.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 全球指数趋势预测 (v7.0.0)
# ===========================
# 多周期（1M/3M/6M）全球主要股指趋势预测。
# 融合技术面、估值面、政策面、宏观面、全球联动五大维度。
#
# 纯 Python 标准库，零依赖。
# 数据源：东方财富 push2（免费、无 Key）。
#
# 用法:
# from stock_researcher.index_analysis_index_forecast import IndexForecaster
# fc = IndexForecaster()
# result = fc.forecast("sh000001", horizons=["1M", "3M", "6M"])
# print(fc.format_report(result))
# """

from datetime import datetime
from pathlib import Path
import sys

SKILL_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(SKILL_DIR / "scripts"))

# ── 全球指数配置 ──────────────────────────────
# 指数代码 → {名称, 市场, 币种, 东财secid}
GLOBAL_INDEX_CONFIG = {
    # A股
    "sh000001": {"name": "上证指数", "market": "cn", "currency": "CNY", "secid": "1.000001"},
    "sz399001": {"name": "深证成指", "market": "cn", "currency": "CNY", "secid": "0.399001"},
    "sz399006": {"name": "创业板指", "market": "cn", "currency": "CNY", "secid": "0.399006"},
    "sh000688": {"name": "科创50", "market": "cn", "currency": "CNY", "secid": "1.000688"},
    # 港股
    "100.HSI": {"name": "恒生指数", "market": "hk", "currency": "HKD", "secid": "100.HSI"},
    "100.HSCEI": {"name": "国企指数", "market": "hk", "currency": "HKD", "secid": "100.HSCEI"},
    # 美股
    "100.SPX": {"name": "标普500", "market": "us", "currency": "USD", "secid": "100.SPX"},
    "100.NDX": {"name": "纳斯达克", "market": "us", "currency": "USD", "secid": "100.NDX"},
    "100.DJIA": {"name": "道琼斯", "market": "us", "currency": "USD", "secid": "100.DJIA"},
    # 亚太
    "100.N225": {"name": "日经225", "market": "jp", "currency": "JPY", "secid": "100.N225"},
    "100.KS11": {"name": "韩国KOSPI", "market": "kr", "currency": "KRW", "secid": "100.KS11"},
    "100.AS51": {"name": "澳洲ASX200", "market": "au", "currency": "AUD", "secid": "100.AS51"},
    "100.SENSEX": {"name": "印度SENSEX", "market": "in", "currency": "INR", "secid": "100.SENSEX"},
    "100.TWII": {"name": "台湾加权", "market": "tw", "currency": "TWD", "secid": "100.TWII"},
    # 欧洲
    "100.FTSE": {"name": "英国富时100", "market": "uk", "currency": "GBP", "secid": "100.FTSE"},
    "100.GDAXI": {"name": "德国DAX", "market": "de", "currency": "EUR", "secid": "100.GDAXI"},
    "100.FCHI": {"name": "法国CAC40", "market": "fr", "currency": "EUR", "secid": "100.FCHI"},
    # 北美其他
    "100.TSX": {"name": "加拿大TSX", "market": "ca", "currency": "CAD", "secid": "100.TSX"},
}


@dataclass
class IndexForecastResult:
    """指数预测结果"""
    code: str
    name: str
    market: str
    currency: str
    timestamp: str
    current_price: float = 0
    change_pct: float = 0

    # 各周期预测
    horizons: Dict[str, dict] = field(default_factory=dict)

    # 综合指标
    tech_score: float = 0        # 技术面得分 -100~+100
    valuation_score: float = 0   # 估值面得分 -100~+100
    policy_score: float = 0      # 政策面得分 -100~+100
    macro_score: float = 0       # 宏观面得分 -100~+100
    global_linkage: float = 0    # 全球联动强度 0~100

    # 跨市场相关性
    correlations: List[dict] = field(default_factory=list)

    # 风险提示
    risk_factors: List[str] = field(default_factory=list)
    summary: str = ""


class IndexForecaster:
    """
    全球指数多周期趋势预测器。

    分析维度：
      1. 技术面 (30%): 均线排列、RSI、MACD、ADX 趋势强度
      2. 估值面 (20%): PE 历史分位、股息率
      3. 政策面 (20%): 对该市场影响最大的政策信号
      4. 宏观面 (20%): 全球风险偏好、VIX、汇率
      5. 全球联动 (10%): 与标普500/恒生/日经的相关性

    预测周期：1M(22日) / 3M(63日) / 6M(126日)
    """

    HORIZON_DAYS = {"1M": 22, "3M": 63, "6M": 126}
    HORIZON_LABELS = {"1M": "未来一个月", "3M": "未来三个月", "6M": "未来半年"}

    def __init__(self):
        self._market_data = MarketData()
        self._tech_analyzer = TechnicalAnalyzer()

    def forecast(
        self, index_code: str, horizons: List[str] = None
    ) -> IndexForecastResult:
        """
        预测单个指数多周期走势。

        Args:
            index_code: 指数代码，如 "sh000001"、"100.N225"、"100.SPX"
            horizons: 预测周期列表，默认 ["1M", "3M", "6M"]

        Returns:
            IndexForecastResult
        """
        horizons = horizons or list(self.HORIZON_DAYS.keys())
        self._current_code = index_code   # v9.0：供 _analyze_valuation 取真实指数 PE
        cfg = GLOBAL_INDEX_CONFIG.get(index_code, {
            "name": index_code, "market": "cn", "currency": "CNY",
            "secid": index_code,
        })

        # 1) 获取行情数据
        quote = self._get_index_quote(index_code, cfg)
        current_price = quote.get("price", 0)
        change_pct = quote.get("chg_pct", 0)

        # 2) 技术分析
        tech = self._analyze_technical(index_code, cfg)

        # 3) 估值分析
        valuation = self._analyze_valuation(quote, cfg)

        # 4) 政策分析
        policy = self._analyze_policy(cfg)

        # 5) 宏观分析
        macro = self._analyze_macro()

        # 6) 全球联动
        global_link = self._analyze_global_linkage(index_code, cfg)

        # 7) 各周期预测
        horizon_results = {}
        risk_factors = []

        for h in horizons:
            days = self.HORIZON_DAYS[h]
            h_result = self._predict_horizon(
                tech, valuation, policy, macro, global_link, days, h, cfg
            )
            horizon_results[h] = h_result
            risk_factors.extend(h_result.get("risks", []))

        # 去重风险因素
        risk_factors = list(dict.fromkeys(risk_factors))[:5]

        # 生成摘要
        summary = self._generate_summary(horizon_results, cfg, change_pct)

        return IndexForecastResult(
            code=index_code,
            name=cfg["name"],
            market=cfg["market"],
            currency=cfg["currency"],
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            current_price=current_price,
            change_pct=change_pct,
            horizons=horizon_results,
            tech_score=tech["score"],
            valuation_score=valuation["score"],
            policy_score=policy["score"],
            macro_score=macro["score"],
            global_linkage=global_link["strength"],
            correlations=global_link.get("correlations", []),
            risk_factors=risk_factors,
            summary=summary,
        )

    def _get_index_quote(self, code: str, cfg: dict) -> dict:
        """获取指数实时行情"""
        if cfg["market"] == "cn":
            try:
                result = IndexAnalyzer().analyze_index(code)
                return {"price": result.price, "chg_pct": result.change_pct,
                        "pe": 0, "name": result.name}
            except Exception:
                pass

        # 全球指数走东财数据源
        try:
            from stock_researcher.data_global_market import fetch_global_quote, _CLIENT
            secid = cfg.get("secid", code)
            q = _CLIENT.get_quote(secid)
            if q:
                return {"price": q.get("price", 0), "chg_pct": q.get("chg_pct", 0),
                        "pe": q.get("pe", 0), "name": q.get("name", cfg["name"])}
            result = fetch_global_quote(f"idx:{code}")
            if result and "error" not in result:
                return result
        except Exception:
            pass

        return {"price": 0, "chg_pct": 0, "pe": 0, "name": cfg["name"]}

    def _analyze_technical(self, code: str, cfg: dict) -> dict:
        """技术面分析"""
        prices = []
        try:
            if cfg["market"] == "cn":
                kline = self._market_data.fetch_history(code, days=120)
                prices = kline.get("closes", []) if kline else []
            else:
                from stock_researcher.data_global_market import fetch_global_kline
                kline = fetch_global_kline(f"idx:{code}", days=120)
                prices = [k["close"] for k in kline] if kline else []
        except Exception:
            pass

        if len(prices) < 20:
            return {"score": 0, "ma_status": "data_insufficient", "rsi": 50}

        try:
            tech = self._tech_analyzer.analyze(code, prices)
        except Exception:
            return {"score": 0, "ma_status": "error", "rsi": 50}

        return {
            "score": tech.tech_score if hasattr(tech, 'tech_score') else 0,
            "ma_status": tech.ma_arrangement if hasattr(tech, 'ma_arrangement') else "",
            "rsi": tech.rsi14 if hasattr(tech, 'rsi14') else 50,
            "macd_hist": tech.macd_hist if hasattr(tech, 'macd_hist') else 0,
        }

    def _analyze_valuation(self, quote: dict, cfg: dict) -> dict:
        """估值面分析（v9.0：优先真实指数 PE 历史分位，失败降级粗阈值）。"""
        # v9.0 主路径：真实指数 PE 分位
        try:
            iv = IndexValuation().classify(
                getattr(self, "_current_code", ""), market=cfg["market"],
            )
            if iv.pe_percentile is not None:
                # 分位→score：低分位(便宜)→正分，高分位(贵)→负分
                score = (50.0 - iv.pe_percentile) * 0.6   # 0分位→+30, 100分位→-30
                return {
                    "score": round(max(-30, min(30, score)), 1),
                    "pe": iv.pe, "percentile": iv.pe_percentile,
                    "data_mode": iv.data_mode,
                    "note": f"真实PE分位{iv.pe_percentile:.0f}%({iv.data_mode})",
                }
            # 有 PE 无分位：用 PE 走下方阈值
            if iv.pe:
                quote = dict(quote, pe=iv.pe)
        except Exception:
            pass

        # 降级：原粗阈值逻辑（PE 分位估算）
        pe = quote.get("pe", 0) or 0
        if pe <= 0:
            return {"score": 0, "pe": 0, "note": "估值数据不可用"}

        # 粗略 PE 分位映射（按市场调整阈值）
        market = cfg["market"]
        if market in ("us", "jp"):
            cheap, expensive = 15, 25
        elif market in ("hk", "uk", "de", "fr"):
            cheap, expensive = 10, 20
        else:
            cheap, expensive = 12, 22

        if pe < cheap:
            score = 30
            note = f"PE={pe:.1f}，处于历史低位区间"
        elif pe < (cheap + expensive) / 2:
            score = 10
            note = f"PE={pe:.1f}，估值合理偏低"
        elif pe < expensive:
            score = -10
            note = f"PE={pe:.1f}，估值合理偏高"
        else:
            score = -30
            note = f"PE={pe:.1f}，处于历史高位区间"

        return {"score": score, "pe": pe, "note": note}

    def _analyze_policy(self, cfg: dict) -> dict:
        """政策面分析（集成 policy_analyzer）"""
        try:
            from stock_researcher.policy_policy_analyzer import PolicyAnalyzer
            pa = PolicyAnalyzer()
            impact = pa.analyze_market_impact(cfg["market"])
            return {
                "score": impact.get("score", 0),
                "direction": impact.get("direction", "中性"),
                "top_policies": impact.get("top_policies", []),
                "affected_sectors": impact.get("affected_sectors", []),
            }
        except Exception:
            pass
        return {"score": 0, "direction": "中性", "top_policies": [], "note": "政策数据暂不可用"}

    def _analyze_macro(self) -> dict:
        """宏观面分析（全球风险偏好）"""
        try:
            from stock_researcher.data_global_market import get_global_risk_appetite
            risk = get_global_risk_appetite()
            return {
                "score": risk.get("score", 0),
                "label": risk.get("label", "neutral"),
                "vix": risk.get("vix"),
                "signals": risk.get("signals", []),
            }
        except Exception:
            pass
        return {"score": 0, "label": "neutral", "vix": None}

    def _analyze_global_linkage(self, code: str, cfg: dict) -> dict:
        """全球联动分析"""
        correlations = []
        # 只对标普500和恒生做相关性（最关键的跨市场参考）
        try:
            from stock_researcher.data_global_market import get_market_correlation
            for ref_code, ref_name in [("100.SPX", "标普500"), ("100.HSI", "恒生指数")]:
                if ref_code != code:
                    corr = get_market_correlation(code, ref_code, days=60)
                    if corr.get("sample_days", 0) >= 10:
                        correlations.append({
                            "reference": ref_name,
                            "correlation": corr["correlation"],
                            "strength": corr["strength"],
                        })
        except Exception:
            pass

        # 计算联动强度
        avg_corr = sum(abs(c["correlation"]) for c in correlations) / max(len(correlations), 1)
        strength = avg_corr * 100  # 0-100

        return {"strength": round(strength, 1), "correlations": correlations}

    def _predict_horizon(
        self, tech: dict, valuation: dict, policy: dict,
        macro: dict, global_link: dict, days: int, horizon: str, cfg: dict
    ) -> dict:
        """单周期预测"""
        # 权重分配（按周期）
        if days <= 22:  # 1M
            w_tech, w_val, w_policy, w_macro, w_global = 0.30, 0.15, 0.20, 0.20, 0.15
        elif days <= 63:  # 3M
            w_tech, w_val, w_policy, w_macro, w_global = 0.20, 0.20, 0.25, 0.20, 0.15
        else:  # 6M
            w_tech, w_val, w_policy, w_macro, w_global = 0.10, 0.25, 0.30, 0.25, 0.10

        composite = (
            tech["score"] * w_tech +
            valuation["score"] * w_val +
            policy["score"] * w_policy +
            macro["score"] * w_macro +
            (global_link["strength"] - 50) / 50 * 20 * w_global  # 映射到-20~+20
        )

        # 方向判定
        if composite > 20:
            direction = "看多"
        elif composite > 5:
            direction = "偏多"
        elif composite > -5:
            direction = "震荡"
        elif composite > -20:
            direction = "偏空"
        else:
            direction = "看空"

        # 置信度
        confidence = min(0.9, 0.4 + abs(composite) / 100 * 0.5)

        # 风险因素
        risks = []
        if tech["score"] < -30:
            risks.append(f"技术面走弱({tech.get('ma_status', '')})")
        if valuation["score"] < -20:
            risks.append(f"估值偏高({valuation.get('pe', 0):.1f})")
        if macro.get("label") in ("risk_off", "mild_risk_off"):
            risks.append("全球风险偏好低迷")
        if composite < -15:
            risks.append("综合信号偏空，注意控制风险")

        return {
            "horizon": horizon,
            "horizon_label": self.HORIZON_LABELS.get(horizon, horizon),
            "days": days,
            "direction": direction,
            "composite_score": round(composite, 1),
            "confidence": round(confidence, 2),
            "drivers": {
                "tech": round(tech["score"] * w_tech, 1),
                "valuation": round(valuation["score"] * w_val, 1),
                "policy": round(policy["score"] * w_policy, 1),
                "macro": round(macro["score"] * w_macro, 1),
            },
            "risks": risks,
        }

    def _generate_summary(
        self, results: dict, cfg: dict, chg_pct: float
    ) -> str:
        """生成综合摘要"""
        parts = [f"{cfg['name']}今日{'涨' if chg_pct > 0 else '跌'}{abs(chg_pct):.2f}%。"]

        for h in ["1M", "3M", "6M"]:
            r = results.get(h)
            if r:
                dir_label = {"看多": "📈", "偏多": "↗", "震荡": "→",
                            "偏空": "↘", "看空": "📉"}.get(r["direction"], "")
                parts.append(
                    f"{self.HORIZON_LABELS.get(h, h)}{dir_label}{r['direction']}"
                    f"(得分{r['composite_score']:+.0f})"
                )

        return "；".join(parts)

    def format_report(self, result: IndexForecastResult) -> str:
        """格式化指数预测报告"""
        lines = [
            f"\n{'='*65}",
            f"  📊 {result.name}({result.code}) 指数趋势预测 v7.0",
            f"  {result.timestamp}",
            f"{'='*65}",
            f"  现价: {_fmt_currency(result.currency)}{result.current_price:.2f}  "
            f"涨跌: {result.change_pct:+.2f}%",
            f"",
            f"  ── 五维评分 ──",
            f"  技术面: {result.tech_score:+5.0f}  │  估值面: {result.valuation_score:+5.0f}  │  "
            f"政策面: {result.policy_score:+5.0f}",
            f"  宏观面: {result.macro_score:+5.0f}  │  全球联动: {result.global_linkage:.0f}/100",
            f"",
            f"  ── 多周期预测 ──",
        ]

        for h in ["1M", "3M", "6M"]:
            r = result.horizons.get(h)
            if r:
                lines.append(
                    f"  {r['horizon_label']:<12} {r['direction']:<6}  "
                    f"得分{r['composite_score']:+.0f}  置信度{r['confidence']:.0%}"
                )

        if result.risk_factors:
            lines.append(f"\n  ⚠ 风险提示: {' | '.join(result.risk_factors[:3])}")

        if result.correlations:
            lines.append(f"\n  ── 跨市场相关性 ──")
            for c in result.correlations:
                lines.append(f"  · {c['reference']}: {c['strength']}(r={c['correlation']:.2f})")

        lines.append(f"\n  {result.summary}")
        lines.append(f"{'='*65}")
        return "\n".join(lines)


# ── 便捷函数 ──
def _fmt_currency(ccy: str) -> str:
    return {"CNY": "¥", "HKD": "HK$", "USD": "$", "JPY": "JP¥",
            "GBP": "£", "EUR": "€", "INR": "₹", "KRW": "₩",
            "TWD": "NT$", "AUD": "A$", "CAD": "C$"}.get(ccy, "")


def forecast_index(code: str, horizons: List[str] = None) -> IndexForecastResult:
    """便捷函数：预测指数多周期走势"""
    return IndexForecaster().forecast(code, horizons)


def list_global_indices() -> List[dict]:
    """列出所有支持的全球指数"""
    return [
        {"code": code, "name": cfg["name"], "market": cfg["market"],
         "currency": cfg["currency"]}
        for code, cfg in GLOBAL_INDEX_CONFIG.items()
    ]


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/index_analysis_global_trends.py
# ══════════════════════════════════════════════════════════════════════════════
# """全球指数与商品趋势分析 (v6.1 新增)
#
# 覆盖 A股/港股/美股/亚太/欧洲主要指数 + 黄金白银原油期货 + 美元指数，
# 基于东方财富免费接口（国内直连、无需 API Key）：
#
# - fetch_index_data:     quote + kline（东财，节流>=1.5s + 退避重试<=3次 + 镜像主机轮换）
# - analyze_index:        单指数趋势（12项技术指标复用 scripts/stock_predict.py 的 calc_*，
# 均线多空排列、动量、近5/20日涨跌幅、波动率、关键位）
# - global_market_outlook: 全球全景（强弱排名 + 近60日收益相关性提示，逐个节流，失败跳过）
# - index_forecast:       T+1/T+3/T+5 蒙特卡洛预判（借鉴 fusion/multi_horizon_forecaster 思路，自包含实现）
# - sector_trend_report:  板块趋势报告（调用现有 sector_analysis，叠加政策受益板块）
#
# 实测网络结论（2026-07）：
# - 东财限流激进：连续快速请求会临时封 IP 数分钟，务必节流 + 退避。
# - kline 主站 push2his.eastmoney.com 被封时轮换镜像 push2hisdelay.eastmoney.com
# （镜像响应带 UTF-8 BOM；被 WAF 拦截时返回 HTML 首页而非 JSON，需校验）。
# - quote 批量接口 push2delay.eastmoney.com ulist.np/get 稳定，
# fltt=2 时价格已按小数位缩放，无需 f59 处理。
# """

import random
import statistics
from typing import Dict, List, Optional, Tuple

try:
    from stock_predict import calc_rsi, calc_macd, calc_boll, calc_kdj, calc_wr, calc_cci, calc_mfi, calc_atr, calc_adx, calc_obv
    _HAS_STOCK_PREDICT = True
except ImportError:   # 内置简化实现兜底
    _HAS_STOCK_PREDICT = False

    def calc_rsi(closes, period=14):
        if len(closes) < period + 1:
            return 50.0
        g = l = 0.0
        for i in range(len(closes) - period, len(closes)):
            d = closes[i] - closes[i - 1]
            if d > 0:
                g += d
            else:
                l += abs(d)
        if l == 0:
            return 50.0 if g == 0 else 100.0
        return 100 - 100 / (1 + g / l)

    def calc_macd(closes, fast=12, slow=26, sig=9):
        if len(closes) < slow + sig:
            return {"dif": 0, "dea": 0, "hist": 0}
        def ema(d, p):
            r = [sum(d[:p]) / p]; m = 2 / (p + 1)
            for i in range(p, len(d)):
                r.append(d[i] * m + r[-1] * (1 - m))
            return r
        ef = ema(closes, fast); es = ema(closes, slow)
        n = min(len(ef), len(es))
        dif = [ef[-n + i] - es[-n + i] for i in range(n)]
        dea = ema(dif, sig)
        return {"dif": round(dif[-1], 4), "dea": round(dea[-1], 4),
                "hist": round((dif[-1] - dea[-1]) * 2, 4)}

    def calc_boll(closes, period=20):
        if len(closes) < period:
            return {"up": 0, "mid": 0, "lo": 0, "w": 0, "pos": 50}
        r = closes[-period:]; mid = sum(r) / period
        std = math.sqrt(sum((x - mid) ** 2 for x in r) / period)
        up = mid + 2 * std; lo = mid - 2 * std
        pos = (closes[-1] - lo) / (up - lo) * 100 if up != lo else 50
        return {"up": round(up, 2), "mid": round(mid, 2), "lo": round(lo, 2),
                "w": round((up - lo) / mid * 100, 2) if mid else 0,
                "pos": round(pos, 1)}

    def calc_kdj(highs, lows, closes, period=9):
        return {"k": 50, "d": 50, "j": 50} if len(closes) < period else \
            {"k": 50.0, "d": 50.0, "j": 50.0}

    def calc_wr(highs, lows, closes, period=14):
        return -50.0

    def calc_cci(highs, lows, closes, period=20):
        return 0.0

    def calc_mfi(highs, lows, closes, volumes, period=14):
        return 50.0

    def calc_atr(highs, lows, closes, period=14):
        return 0.0

    def calc_adx(highs, lows, closes, period=14):
        return {"adx": 0, "pdi": 0, "ndi": 0}

    def calc_obv(closes, volumes):
        return [0.0]

# ── 全球指数/商品全表：别名 -> (secid, 市场, 中文名) ─────────
# secid 均经 push2delay 批量报价实测（2026-07-27）；
# HSTECH 未实测返回，保留并依赖优雅降级。
GLOBAL_INDEX_UNIVERSE: Dict[str, Tuple[str, str, str]] = {
    # A股
    "SHCOMP":  ("1.000001",  "cn", "上证指数"),
    "SZCOMP":  ("0.399001",  "cn", "深证成指"),
    "CHINEXT": ("0.399006",  "cn", "创业板指"),
    "CSI300":  ("1.000300",  "cn", "沪深300"),
    # 港股
    "HSI":     ("100.HSI",   "hk", "恒生指数"),
    "HSCEI":   ("100.HSCEI", "hk", "国企指数"),
    "HSTECH":  ("100.HSTECH", "hk", "恒生科技"),
    # 美股
    "DJIA":    ("100.DJIA",  "us", "道琼斯"),
    "SPX":     ("100.SPX",   "us", "标普500"),
    "NDX":     ("100.NDX",   "us", "纳斯达克"),
    # 亚太
    "N225":    ("100.N225",  "jp", "日经225"),
    "KS11":    ("100.KS11",  "kr", "韩国KOSPI"),
    "TWII":    ("100.TWII",  "tw", "台湾加权"),
    "AS51":    ("100.AS51",  "au", "澳洲标普200"),
    "SENSEX":  ("100.SENSEX", "in", "印度SENSEX"),
    # 欧洲
    "FTSE":    ("100.FTSE",  "uk", "英国富时100"),
    "GDAXI":   ("100.GDAXI", "de", "德国DAX30"),
    "FCHI":    ("100.FCHI",  "fr", "法国CAC40"),
    # 商品期货
    "GOLD":    ("101.GC00Y", "comex", "COMEX黄金"),
    "GOLDCN":  ("113.aum",   "shfe", "沪金主连"),
    "SILVER":  ("101.SI00Y", "comex", "COMEX白银"),
    "OIL":     ("102.CL00Y", "nymex", "NYMEX原油"),
    # 汇率
    "UDI":     ("100.UDI",   "fx", "美元指数"),
}

# 黄金白银原油专题别名
COMMODITY_ALIASES = ["GOLD", "GOLDCN", "SILVER", "OIL"]

# 相关性提示的常用配对（近60日收益相关系数）
CORRELATION_PAIRS = [
    ("NDX", "HSTECH", "纳指 vs 恒生科技（科技联动）"),
    ("HSI", "SHCOMP", "恒生 vs 上证（港股A股联动）"),
    ("GOLD", "UDI", "黄金 vs 美元指数（通常反向）"),
    ("SPX", "N225", "标普 vs 日经（亚太跟随）"),
    ("OIL", "SENSEX", "原油 vs 印度（输入性通胀敏感）"),
]

# ── 东财请求基础设施（节流 + 退避重试 + 镜像主机轮换）───────
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/120.0.0.0 Safari/537.36")

_UT = "fa5fd1943c7b386f172d6893dbfba10b"   # 东财公开 token

_MIN_INTERVAL = 1.6

KLINE_HOSTS = ["push2his.eastmoney.com", "push2hisdelay.eastmoney.com"]

QUOTE_HOSTS = ["push2delay.eastmoney.com", "push2.eastmoney.com"]

_last_req = 0.0


def _throttle(interval: float = _MIN_INTERVAL):
    """请求节流：距上次请求至少 interval 秒（东财限流激进）"""
    global _last_req
    wait = interval - (time.time() - _last_req)
    if wait > 0:
        time.sleep(wait)
    _last_req = time.time()


def _http_json(url: str, timeout: int = 10, retries: int = 3,
               interval: float = _MIN_INTERVAL) -> Optional[dict]:
    """GET 并解析 JSON；被 WAF 拦截返回 HTML 时视为失败；全部失败返回 None"""
    for attempt in range(retries):
        try:
            _throttle(interval)
            req = urllib.request.Request(url, headers={
                "User-Agent": _UA,
                "Referer": "https://quote.eastmoney.com/",
                "Accept": "*/*",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            text = raw.decode("utf-8-sig", errors="replace").lstrip()
            if not text.startswith("{"):
                # WAF 拦截会返回 HTML 首页
                raise ValueError("non-JSON response (blocked?)")
            return json.loads(text)
        except Exception:
            if attempt < retries - 1:
                time.sleep(2.0 * (attempt + 1))
    return None


def _to_float(v, default=None):
    try:
        if v in (None, "", "-", "N/A", "null"):
            return default
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


# ── 行情与K线获取 ──────────────────────────────────────────
def fetch_batch_quotes(secids: List[str]) -> Dict[str, Dict]:
    """批量实时报价（一次请求，东财 ulist.np/get，fltt=2 价格已缩放）。

    Returns:
        {secid: {name, price, change_pct, prev_close}}
    """
    if not secids:
        return {}
    out: Dict[str, Dict] = {}
    fields = "f12,f13,f14,f2,f3,f4,f59"
    for host in QUOTE_HOSTS:
        url = (f"https://{host}/api/qt/ulist.np/get?"
               f"secids={','.join(secids)}&fields={fields}&fltt=2&invt=2")
        data = _http_json(url)
        diff = ((data or {}).get("data") or {}).get("diff") or []
        if not diff:
            continue
        for it in diff:
            f13, f12 = it.get("f13"), it.get("f12")
            if f13 is None or not f12:
                continue
            secid = f"{f13}.{f12}"
            price = _to_float(it.get("f2"))
            if price is None:
                continue
            out[secid] = {
                "name": it.get("f14", "") or "",
                "price": price,
                "change_pct": _to_float(it.get("f3")),
                "prev_close": _to_float(it.get("f4")),
            }
        if out:
            break
    return out


def fetch_quote(secid: str) -> Optional[Dict]:
    """单只实时报价；失败时尝试 f59 缩放口径"""
    batch = fetch_batch_quotes([secid])
    if secid in batch:
        return batch[secid]
    # 回退：stock/get 单只接口 + f59 小数位缩放
    fields = "f43,f57,f58,f44,f45,f46,f60,f59,f170"
    for host in QUOTE_HOSTS:
        url = f"https://{host}/api/qt/stock/get?secid={secid}&fields={fields}"
        data = _http_json(url)
        d = (data or {}).get("data")
        if not d:
            continue
        f59 = _to_float(d.get("f59"), 2)
        scale = 10 ** int(f59) if f59 is not None else 100
        price = _to_float(d.get("f43"))
        if price is None:
            continue
        price = price / scale
        return {
            "name": d.get("f58", "") or "",
            "price": round(price, 4),
            "change_pct": (_to_float(d.get("f170")) or 0) / 100,
            "prev_close": (_to_float(d.get("f60")) or 0) / scale,
        }
    return None


def fetch_kline(secid: str, days: int = 120,
                interval: float = _MIN_INTERVAL) -> List[Dict]:
    """日K线（前复权），主站/镜像主机轮换。失败返回 []。

    Args:
        secid: 东财 secid
        days: 天数
        interval: 请求节流间隔（全景批量场景传 2.0）

    Returns:
        [{date, open, close, high, low, vol}, ...] 按日期升序
    """
    fields1, fields2 = "f1,f2,f3", "f51,f52,f53,f54,f55,f56"
    for host in KLINE_HOSTS:
        url = (f"https://{host}/api/qt/stock/kline/get?secid={secid}"
               f"&ut={_UT}&fields1={fields1}&fields2={fields2}"
               f"&klt=101&fqt=1&end=20500101&lmt={days}")
        data = _http_json(url, interval=interval)
        d = (data or {}).get("data")
        klines = (d or {}).get("klines") or []
        if not klines:
            continue
        out = []
        for row in klines:
            parts = row.split(",")
            if len(parts) < 6:
                continue
            out.append({
                "date": parts[0],
                "open": _to_float(parts[1], 0),
                "close": _to_float(parts[2], 0),
                "high": _to_float(parts[3], 0),
                "low": _to_float(parts[4], 0),
                "vol": _to_float(parts[5], 0),
            })
        if out:
            return out[-days:]
    return []


def fetch_index_data(secid: str, days: int = 120) -> Dict:
    """quote + kline 合并获取；任一失败优雅降级并标注 source_status"""
    quote = fetch_quote(secid) or {}
    kline = fetch_kline(secid, days=days)
    return {
        "secid": secid,
        "name": quote.get("name", ""),
        "price": quote.get("price", 0),
        "change_pct": quote.get("change_pct"),
        "prev_close": quote.get("prev_close"),
        "kline": kline,
        "source_status": {
            "quote": "ok" if quote else "empty",
            "kline": "ok" if kline else "empty",
        },
    }


def _resolve(alias_or_secid: str) -> Tuple[str, str, str, str]:
    """别名或 secid → (alias, secid, market, name)"""
    key = str(alias_or_secid).strip().upper()
    if key in GLOBAL_INDEX_UNIVERSE:
        secid, market, name = GLOBAL_INDEX_UNIVERSE[key]
        return key, secid, market, name
    # 直接传 secid
    for alias, (secid, market, name) in GLOBAL_INDEX_UNIVERSE.items():
        if str(alias_or_secid).strip() == secid:
            return alias, secid, market, name
    return key, str(alias_or_secid).strip(), "unknown", str(alias_or_secid)


def _ma(data: List[float], period: int) -> Optional[float]:
    if len(data) < period:
        return None
    return sum(data[-period:]) / period


# ── 单指数趋势分析 ─────────────────────────────────────────
def analyze_index(alias_or_secid: str, days: int = 120,
                  data: Optional[Dict] = None) -> Dict:
    """单指数趋势分析：12项技术指标 + 均线多空 + 动量 + 波动率 + 关键位。

    Args:
        alias_or_secid: GLOBAL_INDEX_UNIVERSE 别名或东财 secid
        days: K线天数
        data: 可选，预取的 fetch_index_data 结果（避免重复请求）

    Returns:
        {alias, secid, name, market, price, change_pct,
         trend(强势上涨/上涨/震荡/下跌/强势下跌), score(-100~+100),
         technical{...}, key_levels{支撑,压力}, signals[...],
         degraded(K线缺失时True), source_status}
    """
    alias, secid, market, name = _resolve(alias_or_secid)
    if data is None:
        data = fetch_index_data(secid, days=days)
    if data.get("name"):
        name = data["name"]
    kline = data.get("kline") or []
    price = data.get("price") or 0
    change_pct = data.get("change_pct")

    result = {
        "alias": alias, "secid": secid, "name": name, "market": market,
        "price": price, "change_pct": change_pct,
        "trend": "震荡", "score": 0.0,
        "technical": {}, "key_levels": {}, "signals": [],
        "degraded": False, "source_status": data.get("source_status", {}),
    }

    if not kline:
        # K线缺失：仅用当日涨跌粗略打分，标注降级
        result["degraded"] = True
        if change_pct is not None:
            score = max(-60.0, min(60.0, change_pct * 20))
            result["score"] = round(score, 1)
            result["trend"] = _trend_label(score)
            result["signals"].append("K线数据暂缺，仅基于当日涨跌粗略评估")
        else:
            result["signals"].append("数据暂缺")
        return result

    closes = [k["close"] for k in kline]
    highs = [k["high"] for k in kline]
    lows = [k["low"] for k in kline]
    vols = [k["vol"] for k in kline]
    last = price or closes[-1]

    # 均线
    ma5, ma10, ma20, ma60 = (_ma(closes, 5), _ma(closes, 10),
                             _ma(closes, 20), _ma(closes, 60))
    if ma5 and ma10 and ma20:
        if ma5 > ma10 > ma20:
            ma_status = "多头排列"
        elif ma5 < ma10 < ma20:
            ma_status = "空头排列"
        else:
            ma_status = "混乱"
    else:
        ma_status = "数据不足"

    # 12 项技术指标（复用 stock_predict.calc_*）
    macd = calc_macd(closes)
    boll = calc_boll(closes)
    kdj = calc_kdj(highs, lows, closes)
    adx = calc_adx(highs, lows, closes)
    tech = {
        "ma5": round(ma5, 2) if ma5 else None,
        "ma10": round(ma10, 2) if ma10 else None,
        "ma20": round(ma20, 2) if ma20 else None,
        "ma60": round(ma60, 2) if ma60 else None,
        "ma_status": ma_status,
        "rsi": round(calc_rsi(closes), 1),
        "macd": macd,
        "boll": boll,
        "kdj": kdj,
        "wr": calc_wr(highs, lows, closes),
        "cci": calc_cci(highs, lows, closes),
        "mfi": calc_mfi(highs, lows, closes, vols),
        "atr": calc_atr(highs, lows, closes),
        "adx": adx,
        "obv": round(calc_obv(closes, vols)[-1], 0) if vols else 0,
    }

    # 动量：近5/20日涨跌幅
    pct5 = (closes[-1] / closes[-6] - 1) * 100 if len(closes) >= 6 else None
    pct20 = (closes[-1] / closes[-21] - 1) * 100 if len(closes) >= 21 else None

    # 波动率：近20日日收益标准差（%）
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    vol20 = statistics.stdev(rets[-20:]) * 100 if len(rets) >= 20 else None

    tech["pct5"] = round(pct5, 2) if pct5 is not None else None
    tech["pct20"] = round(pct20, 2) if pct20 is not None else None
    tech["volatility20"] = round(vol20, 2) if vol20 is not None else None

    # ── 综合评分 (-100~+100) ──
    score = 0.0
    signals: List[str] = []

    # 均线多空 ±30
    if ma_status == "多头排列":
        score += 30
        signals.append("均线多头排列，趋势向上")
    elif ma_status == "空头排列":
        score -= 30
        signals.append("均线空头排列，趋势向下")

    # 价格与 MA20 关系 ±10
    if ma20:
        if last > ma20:
            score += 10
        else:
            score -= 10
            signals.append("指数位于MA20下方，中短期偏弱")

    # RSI ±15
    rsi = tech["rsi"]
    if rsi >= 75:
        score -= 10
        signals.append(f"RSI {rsi:.0f} 超买，谨防回调")
    elif rsi >= 55:
        score += 12
    elif rsi <= 25:
        score += 8
        signals.append(f"RSI {rsi:.0f} 超卖，或有反弹")
    elif rsi <= 45:
        score -= 12

    # MACD ±15
    if macd.get("hist", 0) > 0:
        score += 15
    else:
        score -= 15
        signals.append("MACD柱线为负，动能偏空")

    # ADX 趋势强度 ±10
    adx_v = adx.get("adx", 0) if isinstance(adx, dict) else 0
    if adx_v > 25:
        score += 10 if score > 0 else -10
        signals.append(f"ADX {adx_v:.0f}，趋势强度较高")

    # 动量 ±20
    if pct20 is not None:
        if pct20 > 5:
            score += 15
            signals.append(f"近20日上涨{pct20:.1f}%，动量强劲")
        elif pct20 < -5:
            score -= 15
            signals.append(f"近20日下跌{pct20:.1f}%，动量疲弱")
    if pct5 is not None:
        if pct5 > 2:
            score += 5
        elif pct5 < -2:
            score -= 5

    # 布林位置 ±10
    bpos = boll.get("pos", 50)
    if bpos > 90:
        score -= 5
        signals.append("接近布林上轨，短线偏热")
    elif bpos < 10:
        score += 5
        signals.append("接近布林下轨，短线超卖")

    score = max(-100.0, min(100.0, score))
    result["score"] = round(score, 1)
    result["trend"] = _trend_label(score)
    result["technical"] = tech
    result["signals"] = signals
    result["key_levels"] = {
        "支撑": round(min(lows[-20:]), 2) if len(lows) >= 5 else None,
        "压力": round(max(highs[-20:]), 2) if len(highs) >= 5 else None,
        "MA20": round(ma20, 2) if ma20 else None,
        "布林上轨": boll.get("up"),
        "布林下轨": boll.get("lo"),
    }
    return result


def _trend_label(score: float) -> str:
    if score >= 60:
        return "强势上涨"
    if score >= 20:
        return "上涨"
    if score > -20:
        return "震荡"
    if score > -60:
        return "下跌"
    return "强势下跌"


# ── 相关性 ────────────────────────────────────────────────
def _returns(closes: List[float], n: int = 60) -> List[float]:
    tail = closes[-(n + 1):] if len(closes) > n else closes
    return [tail[i] / tail[i - 1] - 1 for i in range(1, len(tail))]


def _pearson(a: List[float], b: List[float]) -> Optional[float]:
    n = min(len(a), len(b))
    if n < 20:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    return cov / math.sqrt(va * vb)


# ── 全球市场全景 ───────────────────────────────────────────
def global_market_outlook(include_correlation: bool = True,
                          days: int = 120) -> Dict:
    """批量分析全部指数，输出全球市场全景。

    节流策略：先用一次批量报价拿全部当日涨跌，再逐个抓K线（间隔>=2s），
    失败的跳过并在输出标注"数据暂缺"。

    Returns:
        {timestamp, indices[{alias,name,price,change_pct,trend,score,degraded}],
         ranking{top,bottom}, correlations[{pair,label,corr,note}],
         missing[alias], source_status}
    """
    aliases = list(GLOBAL_INDEX_UNIVERSE.keys())
    secid_map = {a: GLOBAL_INDEX_UNIVERSE[a][0] for a in aliases}

    # 一次批量报价（最省请求）
    quotes = fetch_batch_quotes(list(secid_map.values()))

    indices: List[Dict] = []
    closes_map: Dict[str, List[float]] = {}
    missing: List[str] = []
    status: Dict[str, str] = {}

    for i, alias in enumerate(aliases):
        secid, market, name = GLOBAL_INDEX_UNIVERSE[alias]
        quote = quotes.get(secid)
        # 逐个抓K线，节流间隔 >=2s（全景批量场景，防限流）
        kline = fetch_kline(secid, days=days, interval=2.0)
        if kline:
            closes_map[alias] = [k["close"] for k in kline]
        if quote is None and not kline:
            missing.append(alias)
            indices.append({
                "alias": alias, "name": name, "market": market,
                "price": None, "change_pct": None,
                "trend": "数据暂缺", "score": None, "degraded": True,
            })
            status[alias] = "empty"
            continue

        # 有K线则完整分析；否则仅报价降级
        if kline:
            # 复用 analyze_index 的评分逻辑，但避免重复请求：内联计算
            entry = _analyze_from_kline(alias, secid, market,
                                        (quote or {}).get("name") or name,
                                        quote, kline)
        else:
            chg = (quote or {}).get("change_pct")
            score = max(-60.0, min(60.0, (chg or 0) * 20))
            entry = {
                "alias": alias, "name": (quote or {}).get("name") or name,
                "market": market,
                "price": (quote or {}).get("price"),
                "change_pct": chg,
                "trend": _trend_label(score) if chg is not None else "数据暂缺",
                "score": round(score, 1) if chg is not None else None,
                "degraded": True,
            }
        indices.append(entry)
        status[alias] = "ok" if kline else "partial"

    # 强弱排名（只看有评分的）
    scored = [x for x in indices if x.get("score") is not None]
    ranked = sorted(scored, key=lambda x: x["score"], reverse=True)

    # 相关性提示（近60日收益相关系数）
    correlations = []
    if include_correlation:
        for a, b, label in CORRELATION_PAIRS:
            ca, cb = closes_map.get(a), closes_map.get(b)
            if not ca or not cb:
                correlations.append({"pair": f"{a}/{b}", "label": label,
                                     "corr": None, "note": "数据暂缺"})
                continue
            corr = _pearson(_returns(ca), _returns(cb))
            if corr is None:
                note = "数据不足"
            elif corr > 0.6:
                note = "强正相关，联动明显"
            elif corr > 0.3:
                note = "中等正相关"
            elif corr < -0.4:
                note = "明显负相关（反向）"
            elif corr < -0.15:
                note = "弱负相关"
            else:
                note = "相关性弱"
            correlations.append({
                "pair": f"{a}/{b}", "label": label,
                "corr": round(corr, 2) if corr is not None else None,
                "note": note,
            })

    return {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "indices": indices,
        "ranking": {
            "top": [{"alias": x["alias"], "name": x["name"],
                     "score": x["score"]} for x in ranked[:5]],
            "bottom": [{"alias": x["alias"], "name": x["name"],
                        "score": x["score"]} for x in ranked[-5:]],
        },
        "correlations": correlations,
        "missing": missing,
        "source_status": status,
    }


def _analyze_from_kline(alias: str, secid: str, market: str, name: str,
                        quote: Optional[Dict], kline: List[Dict]) -> Dict:
    """从已有 quote+kline 计算趋势评分（global_market_outlook 内联版，
    与 analyze_index 同一套规则，避免重复网络请求）"""
    closes = [k["close"] for k in kline]
    highs = [k["high"] for k in kline]
    lows = [k["low"] for k in kline]
    last = (quote or {}).get("price") or closes[-1]

    ma5, ma10, ma20 = _ma(closes, 5), _ma(closes, 10), _ma(closes, 20)
    if ma5 and ma10 and ma20 and ma5 > ma10 > ma20:
        ma_status = "多头排列"
    elif ma5 and ma10 and ma20 and ma5 < ma10 < ma20:
        ma_status = "空头排列"
    else:
        ma_status = "混乱"

    score = 0.0
    if ma_status == "多头排列":
        score += 30
    elif ma_status == "空头排列":
        score -= 30
    if ma20:
        score += 10 if last > ma20 else -10
    rsi = calc_rsi(closes)
    if rsi >= 75:
        score -= 10
    elif rsi >= 55:
        score += 12
    elif rsi <= 25:
        score += 8
    elif rsi <= 45:
        score -= 12
    macd = calc_macd(closes)
    score += 15 if macd.get("hist", 0) > 0 else -15
    adx = calc_adx(highs, lows, closes)
    if isinstance(adx, dict) and adx.get("adx", 0) > 25:
        score += 10 if score > 0 else -10
    pct20 = (closes[-1] / closes[-21] - 1) * 100 if len(closes) >= 21 else 0
    if pct20 > 5:
        score += 15
    elif pct20 < -5:
        score -= 15
    pct5 = (closes[-1] / closes[-6] - 1) * 100 if len(closes) >= 6 else 0
    if pct5 > 2:
        score += 5
    elif pct5 < -2:
        score -= 5
    boll = calc_boll(closes)
    if boll.get("pos", 50) > 90:
        score -= 5
    elif boll.get("pos", 50) < 10:
        score += 5
    score = max(-100.0, min(100.0, score))

    return {
        "alias": alias, "name": name, "market": market,
        "price": last,
        "change_pct": (quote or {}).get("change_pct"),
        "trend": _trend_label(score),
        "score": round(score, 1),
        "ma_status": ma_status,
        "rsi": round(rsi, 1),
        "pct5": round(pct5, 2),
        "pct20": round(pct20, 2),
        "degraded": False,
    }


# ── T+1/T+3/T+5 蒙特卡洛预判 ───────────────────────────────
def index_forecast(alias_or_secid: str, sims: int = 500,
                   seed: Optional[int] = None,
                   data: Optional[Dict] = None) -> Dict:
    """指数 T+1/T+3/T+5 预判：技术打分 + 近120日蒙特卡洛模拟。

    借鉴 fusion/multi_horizon_forecaster._monte_carlo 思路（自包含实现）：
    综合评分 score(-100~+100) 映射为日收益 μ 调整项，封上限 ±0.25σ/日。

    Args:
        data: 可选，预取的 fetch_index_data 结果（避免重复请求）

    Returns:
        {alias, name, price, score, trend,
         "1d"/"3d"/"5d": {direction, predicted_pct, prob_up, p10, p90}}
    """
    alias, secid, _, _ = _resolve(alias_or_secid)
    # quote+kline 一次抓取，分析与 MC 共用（避免重复请求触发限流）
    if data is None:
        data = fetch_index_data(secid, days=120)
    analysis = analyze_index(alias_or_secid, data=data)
    kline = data.get("kline") or []
    closes = [k["close"] for k in kline] if kline else []
    price = analysis.get("price") or (closes[-1] if closes else 0)
    score = analysis.get("score") or 0.0

    rng = random.Random(seed if seed is not None else f"{alias}-{time.strftime('%Y%m%d')}")
    out = {
        "alias": alias, "name": analysis.get("name", alias),
        "price": price, "score": score, "trend": analysis.get("trend"),
        "degraded": analysis.get("degraded", False),
    }

    for horizon, hdays in (("1d", 1), ("3d", 3), ("5d", 5)):
        if len(closes) >= 30 and price > 0:
            rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
            mu = sum(rets) / len(rets)
            variance = sum((r - mu) ** 2 for r in rets) / len(rets)
            sigma = math.sqrt(max(variance, 1e-12))
            # 技术评分 → μ 调整（封 ±0.25σ）
            adj = max(-0.25, min(0.25, score / 100 * 0.5))
            mu_adj = mu + adj * sigma
            results = []
            for _ in range(sims):
                p = 1.0
                for _ in range(hdays):
                    p *= (1 + rng.gauss(mu_adj, sigma))
                results.append(p - 1.0)
            results.sort()
            n = len(results)
            predicted_pct = sum(results) / n * 100
            p10 = results[int(n * 0.1)] * 100
            p90 = results[int(n * 0.9)] * 100
            prob_up = sum(1 for r in results if r > 0) / n * 100
        else:
            # 数据不足：仅用评分粗略推断
            predicted_pct = score * 0.05 * math.sqrt(hdays)
            lo, hi = sorted((predicted_pct - 1.5 * math.sqrt(hdays),
                             predicted_pct + 1.5 * math.sqrt(hdays)))
            p10, p90 = lo, hi
            prob_up = 50 + score / 4
            prob_up = max(5, min(95, prob_up))

        if prob_up > 55:
            direction = "看多"
        elif prob_up < 45:
            direction = "看空"
        else:
            direction = "震荡"
        out[horizon] = {
            "direction": direction,
            "predicted_pct": round(predicted_pct, 2),
            "prob_up": round(prob_up, 1),
            "p10": round(p10, 2),
            "p90": round(p90, 2),
        }
    return out


# ── 板块趋势报告（叠加政策受益板块）────────────────────────
def sector_trend_report(market: str = "cn") -> Dict:
    """板块趋势报告：领涨/领跌、轮动信号、政策受益板块叠加。

    调用现有 sector_analysis 模块；政策面来自 policy.macro_policy。
    """
    from stock_researcher.sector_analysis_sectors import SectorAnalyzer
    from stock_researcher.policy_macro_policy import policy_score, fetch_policy_news, \
        analyze_policy_impact

    analyzer = SectorAnalyzer()
    sector_map = analyzer.get_sector_map(market)

    sectors_out: List[Dict] = []
    for sector_name, codes in sector_map.items():
        try:
            if market == "cn":
                r = analyzer.analyze_sector(sector_name)
                sectors_out.append({
                    "name": r.name, "avg_change_pct": r.avg_change_pct,
                    "up_count": r.up_count, "down_count": r.down_count,
                    "total_net_flow": r.total_net_flow,
                    "score": r.score, "signal": r.signal,
                    "rotation": r.rotation_signal,
                })
            else:
                # hk/us：用对应板块映射做轻量统计
                rt = analyzer.market.fetch_realtime(codes)
                if not rt:
                    sectors_out.append({"name": sector_name, "avg_change_pct": None,
                                        "signal": "数据暂缺"})
                    continue
                chgs = [d.get("change_pct", 0) for d in rt.values()
                        if d.get("price", 0) > 0]
                avg_chg = sum(chgs) / len(chgs) if chgs else 0
                flow = sum(d.get("main_net_flow", 0) for d in rt.values())
                sectors_out.append({
                    "name": sector_name, "avg_change_pct": round(avg_chg, 2),
                    "up_count": sum(1 for c in chgs if c > 0),
                    "down_count": sum(1 for c in chgs if c < 0),
                    "total_net_flow": round(flow, 2),
                    "score": round(avg_chg * 10, 1),
                    "signal": "强于大盘" if avg_chg > 1 else
                              ("弱于大盘" if avg_chg < -1 else "中性"),
                    "rotation": "流入" if flow > 0 else "流出" if flow < 0 else "中性",
                })
        except Exception:
            sectors_out.append({"name": sector_name, "avg_change_pct": None,
                                "signal": "数据暂缺"})
        time.sleep(0.3)

    ranked = sorted(
        [s for s in sectors_out if s.get("avg_change_pct") is not None],
        key=lambda x: x["avg_change_pct"], reverse=True)

    # 政策受益板块叠加
    policy = policy_score(market=market if market in ("cn", "hk", "us") else "cn")
    news = fetch_policy_news(days=7)
    analysis = analyze_policy_impact(news)
    benefited: Dict[str, str] = {}
    for ev in analysis:
        if ev["direction"] != "利多":
            continue
        for s in ev.get("affected_sectors", []):
            if s not in benefited:
                benefited[s] = ev["category"]

    for s in sectors_out:
        if s["name"] in benefited:
            s["policy_boost"] = benefited[s["name"]]

    # 轮动信号
    inflow = [s["name"] for s in sectors_out
              if s.get("total_net_flow", 0) and s["total_net_flow"] > 10000]
    rotation_note = ""
    if ranked:
        top_names = "、".join(s["name"] for s in ranked[:3])
        bottom_names = "、".join(s["name"] for s in ranked[-3:])
        rotation_note = f"领涨: {top_names}；领跌: {bottom_names}"

    return {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "market": market,
        "sectors": sectors_out,
        "top": ranked[:3],
        "bottom": ranked[-3:] if len(ranked) >= 3 else [],
        "rotation_note": rotation_note,
        "policy_score": policy,
        "policy_benefited_sectors": benefited,
    }
