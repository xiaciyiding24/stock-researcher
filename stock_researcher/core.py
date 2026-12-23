"""核心计算原语：估值 ValuationAnalyzer、技术指标 TechnicalAnalyzer、三维预测引擎。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/core_valuation.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 估值分析引擎
# Valuation Analysis Engine
# 包含：PE/PB/PCF/PS历史分位、估值中枢、Graham Number、DCF内在价值
# """

import math
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass


@dataclass
class ValuationMetrics:
    """估值指标数据"""
    # 当前估值
    pe: float = 0
    pb: float = 0
    pcf: float = 0  # 市现率
    ps: float = 0    # 市销率

    # 历史分位 (0-100)
    pe_percentile: float = 50
    pb_percentile: float = 50
    pcf_percentile: float = 50
    ps_percentile: float = 50

    # 估值信号
    val_signal: str = "中性"
    val_score: float = 0
    val_confidence: float = 0.5

    # 投资价值
    margin_of_safety: float = 0  # 安全边际
    graham_number: float = 0     # 格雷厄姆数值
    dcf_value: float = 0          # DCF内在价值

    # 估值状态
    valuation_state: str = "正常"  # 偏低/正常/偏高/泡沫


class ValuationAnalyzer:
    """估值分析指标计算器"""

    def __init__(self):
        self.industry_pe = {}  # 行业PE中位数

    @staticmethod
    def calc_percentile(values: List[float], current: float) -> float:
        """计算当前值在历史序列中的分位"""
        if not values or len(values) < 5:
            return 50

        valid_values = [v for v in values if v > 0 and v < 10000]  # 过滤异常值
        if not valid_values:
            return 50

        valid_values.sort()
        n = len(valid_values)

        # 线性插值
        rank = sum(1 for v in valid_values if v < current)
        percentile = (rank + 0.5) / n * 100

        return max(0, min(100, percentile))

    @staticmethod
    def calc_valuation_center(values: List[float]) -> Dict[str, float]:
        """计算估值中枢 (均值、中位数)"""
        if not values:
            return {"mean": 0, "median": 0, "std": 0}

        valid_values = [v for v in values if v > 0 and v < 10000]
        if not valid_values:
            return {"mean": 0, "median": 0, "std": 0}

        mean = sum(valid_values) / len(valid_values)
        sorted_vals = sorted(valid_values)
        n = len(sorted_vals)
        median = sorted_vals[n // 2] if n % 2 == 1 else (sorted_vals[n // 2 - 1] + sorted_vals[n // 2]) / 2

        variance = sum((v - mean) ** 2 for v in valid_values) / len(valid_values)
        std = math.sqrt(variance)

        return {"mean": round(mean, 2), "median": round(median, 2), "std": round(std, 2)}

    @staticmethod
    def calc_graham_number(eps: float, bvps: float) -> float:
        """
        格雷厄姆数值
        Graham Number = sqrt(22.5 * EPS * Book Value Per Share)
        """
        if eps <= 0 or bvps <= 0:
            return 0
        return math.sqrt(22.5 * eps * bvps)

    @staticmethod
    def calc_ncav(net_current_assets: float, total_liabilities: float) -> float:
        """
        NCAV (Net Current Asset Value) 流动资产净值
        NCAV = 流动资产 - 总负债
        格雷厄姆：市值为NCAV的2/3以下时有安全边际
        """
        return net_current_assets - total_liabilities

    @staticmethod
    def calc_dcf_intrinsic_value(
        fcf: float,           # 自由现金流
        growth_rate: float,    # 增长率
        years: int = 5,        # 预测年数
        discount_rate: float = 0.08,  # 折现率
        terminal_growth: float = 0.025  # 永续增长率
    ) -> float:
        """
        DCF三阶段内在价值计算
        """
        if fcf <= 0 or growth_rate < 0 or growth_rate > 0.5:
            return 0

        # 第一阶段：高增长期（前5年）
        pv_high = 0
        for i in range(1, years + 1):
            fcf_future = fcf * ((1 + growth_rate) ** i)
            pv = fcf_future / ((1 + discount_rate) ** i)
            pv_high += pv

        # 第二阶段：过渡期（6-10年，增长率线性衰减到永续增长率）
        pv_transition = 0
        for i in range(years + 1, years + 5 + 1):
            year_in_phase = i - years
            growth_in_phase = growth_rate * (1 - year_in_phase / 5) + terminal_growth * (year_in_phase / 5)
            if growth_in_phase < terminal_growth:
                growth_in_phase = terminal_growth
            fcf_future = fcf * ((1 + growth_rate) ** years) * ((1 + growth_in_phase) ** (i - years))
            pv = fcf_future / ((1 + discount_rate) ** i)
            pv_transition += pv

        # 第三阶段：永续价值
        fcf_at_year_10 = fcf * ((1 + growth_rate) ** years) * ((1 + terminal_growth) ** 5)
        terminal_value = fcf_at_year_10 * (1 + terminal_growth) / (discount_rate - terminal_growth)
        pv_terminal = terminal_value / ((1 + discount_rate) ** (years + 5))

        return pv_high + pv_transition + pv_terminal

    def analyze(
        self,
        pe: float = 0,
        pb: float = 0,
        pcf: float = 0,
        ps: float = 0,
        eps: float = 0,
        bvps: float = 0,
        fcf: float = 0,
        growth_rate: float = 0.15,
        price: float = 0,
        pe_history: List[float] = None,
        pb_history: List[float] = None,
        pcf_history: List[float] = None,
        ps_history: List[float] = None
    ) -> ValuationMetrics:
        """
        综合估值分析

        Args:
            pe: 市盈率
            pb: 市净率
            pcf: 市现率
            ps: 市销率
            eps: 每股收益
            bvps: 每股净资产
            fcf: 自由现金流
            growth_rate: 增长率
            price: 当前股价
            pe_history: PE历史序列
            pb_history: PB历史序列
            pcf_history: PCF历史序列
            ps_history: PS历史序列
        """
        pe_history = pe_history or []
        pb_history = pb_history or []
        pcf_history = pcf_history or []
        ps_history = ps_history or []

        # 计算历史分位
        pe_pct = self.calc_percentile(pe_history, pe) if pe_history else 50
        pb_pct = self.calc_percentile(pb_history, pb) if pb_history else 50
        pcf_pct = self.calc_percentile(pcf_history, pcf) if pcf_history else 50
        ps_pct = self.calc_percentile(ps_history, ps) if ps_history else 50

        # 计算格雷厄姆数值
        graham_num = self.calc_graham_number(eps, bvps)

        # 计算DCF内在价值
        dcf_value = self.calc_dcf_intrinsic_value(fcf, growth_rate) if fcf > 0 else 0

        # 安全边际
        margin_of_safety = 0
        if graham_num > 0 and price > 0:
            margin_of_safety = (graham_num - price) / price * 100
        elif dcf_value > 0 and price > 0:
            margin_of_safety = (dcf_value - price) / price * 100

        # 估值综合评分
        val_score = self._calc_valuation_score(pe_pct, pb_pct, pcf_pct, ps_pct)

        # 估值状态判断
        valuation_state = self._get_valuation_state(pe, pb, pe_pct, pb_pct)

        # 估值信号
        val_signal = "低估" if val_score > 20 else ("高估" if val_score < -20 else "中性")

        return ValuationMetrics(
            pe=round(pe, 2) if pe > 0 else 0,
            pb=round(pb, 2) if pb > 0 else 0,
            pcf=round(pcf, 2) if pcf > 0 else 0,
            ps=round(ps, 2) if ps > 0 else 0,
            pe_percentile=round(pe_pct, 1),
            pb_percentile=round(pb_pct, 1),
            pcf_percentile=round(pcf_pct, 1),
            ps_percentile=round(ps_pct, 1),
            val_signal=val_signal,
            val_score=round(val_score, 1),
            val_confidence=round(min(0.9, 0.5 + (len(pe_history) + len(pb_history)) / 400), 2),
            margin_of_safety=round(margin_of_safety, 1),
            graham_number=round(graham_num, 2),
            dcf_value=round(dcf_value, 2),
            valuation_state=valuation_state
        )

    def _calc_valuation_score(self, pe_pct: float, pb_pct: float, pcf_pct: float, ps_pct: float) -> float:
        """计算估值综合评分 (-100 ~ +100)"""
        # PE历史分位 (40%)
        score = 0
        if pe_pct < 20:
            score += 40  # 严重低估
        elif pe_pct < 40:
            score += 20
        elif pe_pct > 80:
            score -= 40  # 严重高估
        elif pe_pct > 60:
            score -= 20

        # PB历史分位 (30%)
        if pb_pct < 20:
            score += 30
        elif pb_pct < 40:
            score += 15
        elif pb_pct > 80:
            score -= 30
        elif pb_pct > 60:
            score -= 15

        # PCF和PS各占15%
        if pcf_pct < 30:
            score += 15
        elif pcf_pct > 70:
            score -= 15

        if ps_pct < 30:
            score += 15
        elif ps_pct > 70:
            score -= 15

        return max(-100, min(100, score))

    def _get_valuation_state(self, pe: float, pb: float, pe_pct: float, pb_pct: float) -> str:
        """判断估值状态"""
        if pe <= 0 or pb <= 0:
            return "无法判断"

        # PE和PB都处于历史高位
        if pe_pct > 80 and pb_pct > 80:
            return "泡沫"
        elif pe_pct > 60 and pb_pct > 60:
            return "偏高"

        # PE和PB都处于历史低位
        if pe_pct < 20 and pb_pct < 20:
            return "偏低"
        elif pe_pct < 40 or pb_pct < 40:
            return "偏低"

        # PE极高或极低（绝对值判断）
        if pe > 100:
            return "偏高"
        if pe < 0:
            return "亏损"

        return "正常"

    def get_investment_signal(self, val: ValuationMetrics, price: float = 0) -> Dict:
        """
        获取估值投资信号
        """
        signals = []
        confidence = 0.5

        # Graham Number信号
        if val.graham_number > 0 and price > 0:
            if price < val.graham_number * 0.7:
                signals.append(("强烈买入", 0.8))
            elif price < val.graham_number:
                signals.append(("买入", 0.6))
            elif price > val.graham_number * 1.3:
                signals.append(("卖出", 0.6))

        # 历史分位信号
        if val.pe_percentile < 20:
            signals.append(("低估", 0.7))
        elif val.pe_percentile > 80:
            signals.append(("高估", 0.7))

        if val.pb_percentile < 20:
            signals.append(("低估", 0.6))
        elif val.pb_percentile > 80:
            signals.append(("高估", 0.6))

        # 安全边际信号
        if val.margin_of_safety > 30:
            signals.append(("安全边际高", 0.7))
        elif val.margin_of_safety < -20:
            signals.append(("风险高", 0.6))

        # 综合判断
        buy_signals = [s for s, _ in signals if "买" in s]
        sell_signals = [s for s, _ in signals if "卖" in s or "高估" in s or "风险" in s]

        if buy_signals and not sell_signals:
            action = "买入"
            confidence = min(0.9, len(buy_signals) * 0.25)
        elif sell_signals and not buy_signals:
            action = "卖出"
            confidence = min(0.9, len(sell_signals) * 0.25)
        elif buy_signals and sell_signals:
            if len(buy_signals) > len(sell_signals):
                action = "中性偏买入"
                confidence = 0.5
            else:
                action = "中性偏卖出"
                confidence = 0.5
        else:
            action = "观望"
            confidence = 0.5

        return {
            "action": action,
            "signals": signals,
            "confidence": round(confidence, 2),
            "val_score": val.val_score,
            "val_signal": val.val_signal,
            "valuation_state": val.valuation_state,
            "margin_of_safety": val.margin_of_safety
        }


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/core_technical.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 技术分析引擎
# Technical Analysis Engine
# 包含：MA/EMA/MACD/RSI/KDJ/布林带/均线多头判断/ADX/Hurst指数
# """


@dataclass
class TechnicalIndicators:
    """技术指标数据"""
    # 均线
    ma5: float = 0
    ma10: float = 0
    ma20: float = 0
    ma60: float = 0
    ma120: float = 0
    ma250: float = 0

    # EMA
    ema12: float = 0
    ema26: float = 0

    # MACD
    macd_dif: float = 0
    macd_dea: float = 0
    macd_hist: float = 0

    # RSI
    rsi6: float = 50
    rsi14: float = 50
    rsi24: float = 50

    # KDJ
    k: float = 50
    d: float = 50
    j: float = 50

    # 布林带
    bb_upper: float = 0
    bb_mid: float = 0
    bb_lower: float = 0
    bb_position: float = 0  # 0-100, 当前价在布林带中的位置

    # ADX
    adx: float = 0

    # 均线状态
    ma_arrangement: str = "混乱"  # 多头排列/空头排列/混乱

    # 综合评分
    tech_score: float = 0
    tech_signal: str = "中性"


class TechnicalAnalyzer:
    """技术分析指标计算器"""

    @staticmethod
    def calc_ma(prices: List[float], period: int) -> float:
        """简单移动平均"""
        if len(prices) < period:
            return prices[-1] if prices else 0
        return sum(prices[-period:]) / period

    @staticmethod
    def calc_ema(prices: List[float], period: int) -> float:
        """指数移动平均"""
        if len(prices) < period:
            return prices[-1] if prices else 0
        k = 2.0 / (period + 1)
        ema = sum(prices[:period]) / period
        for v in prices[period:]:
            ema = v * k + ema * (1 - k)
        return ema

    @staticmethod
    def calc_macd(prices: List[float], fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[float, float, float]:
        """MACD计算 (DIF, DEA, MACD柱)

        正确实现：先计算完整的 DIF 序列（fast EMA - slow EMA），
        再对 DIF 序列做 signal 周期的 EMA 得到 DEA。
        """
        if len(prices) < slow + signal:
            return 0, 0, 0

        # 计算 fast EMA 序列
        k_fast = 2.0 / (fast + 1)
        ema_fast_series = []
        ema_f = sum(prices[:fast]) / fast
        ema_fast_series.append(ema_f)
        for v in prices[fast:]:
            ema_f = v * k_fast + ema_f * (1 - k_fast)
            ema_fast_series.append(ema_f)

        # 计算 slow EMA 序列
        k_slow = 2.0 / (slow + 1)
        ema_slow_series = []
        ema_s = sum(prices[:slow]) / slow
        ema_slow_series.append(ema_s)
        for v in prices[slow:]:
            ema_s = v * k_slow + ema_s * (1 - k_slow)
            ema_slow_series.append(ema_s)

        # DIF 序列：对齐两个 EMA 序列
        # ema_fast_series 从 index fast 开始，ema_slow_series 从 index slow 开始
        # DIF 从 index slow 开始有效
        offset = slow - fast
        dif_series = []
        for i in range(len(ema_slow_series)):
            fi = i + offset
            if 0 <= fi < len(ema_fast_series):
                dif_series.append(ema_fast_series[fi] - ema_slow_series[i])

        if len(dif_series) < signal:
            return 0, 0, 0

        # DEA = EMA(DIF, signal)
        k_signal = 2.0 / (signal + 1)
        dea = sum(dif_series[:signal]) / signal
        for v in dif_series[signal:]:
            dea = v * k_signal + dea * (1 - k_signal)

        dif = dif_series[-1]
        macd_hist = (dif - dea) * 2

        return dif, dea, macd_hist

    @staticmethod
    def calc_rsi(prices: List[float], period: int = 14) -> float:
        """RSI计算"""
        if len(prices) < period + 1:
            return 50

        gains, losses = [], []
        for i in range(1, len(prices)):
            diff = prices[i] - prices[i - 1]
            gains.append(max(diff, 0))
            losses.append(max(-diff, 0))

        avg_gain = sum(gains[-period:]) / period
        avg_loss = sum(losses[-period:]) / period

        if avg_loss == 0:
            return 100

        rs = avg_gain / avg_loss
        return 100 - 100 / (1 + rs)

    @staticmethod
    def calc_kdj(highs: List[float], lows: List[float], closes: List[float], period: int = 9) -> Tuple[float, float, float]:
        """KDJ计算（标准递推平滑，与行情软件口径一致）"""
        if len(closes) < period:
            return 50, 50, 50

        # 从序列起点逐日递推: K=(2/3)K_prev+(1/3)RSV, D=(2/3)D_prev+(1/3)K, 初值50
        k = d = 50.0
        n = len(closes)
        for i in range(n):
            s = max(0, i - period + 1)
            hh = max(highs[s:i + 1]) if len(highs) > i else closes[i]
            ll = min(lows[s:i + 1]) if len(lows) > i else closes[i]
            rsv = (closes[i] - ll) / (hh - ll) * 100 if hh != ll else 50
            k = 2 / 3 * k + 1 / 3 * rsv
            d = 2 / 3 * d + 1 / 3 * k
        j = 3 * k - 2 * d

        # 限制范围
        k = max(0, min(100, k))
        d = max(0, min(100, d))
        j = max(0, min(100, j))

        return k, d, j

    @staticmethod
    def calc_bollinger(prices: List[float], period: int = 20, std_mult: float = 2) -> Tuple[float, float, float]:
        """布林带计算 (上轨, 中轨, 下轨)"""
        if len(prices) < period:
            return 0, 0, 0

        recent = prices[-period:]
        mid = sum(recent) / period
        variance = sum((p - mid) ** 2 for p in recent) / period
        std = math.sqrt(variance)

        return mid + std_mult * std, mid, mid - std_mult * std

    @staticmethod
    def calc_hurst(returns: List[float], lookback: int = 100) -> float:
        """
        Hurst指数计算 - 区分趋势/均值回归/随机
        H < 0.5: 均值回归
        H = 0.5: 随机游走
        H > 0.5: 趋势延续
        """
        if len(returns) < lookback:
            lookback = len(returns)
        if lookback < 10:
            return 0.5

        data = returns[-lookback:]
        n = len(data)

        # R/S分析
        def range_over_std(n):
            if n > len(data):
                return 1
            subseries = [data[i:i+n] for i in range(0, len(data), n)]
            if len(subseries) < 2:
                return 1

            ranges = []
            for sub in subseries:
                if len(sub) < 2:
                    continue
                mean = sum(sub) / len(sub)
                cumsum = [0]
                for v in sub:
                    cumsum.append(cumsum[-1] + v - mean)
                r = max(cumsum) - min(cumsum)
                s = math.sqrt(sum((v - mean)**2 for v in sub) / len(sub)) if len(sub) > 1 else 1
                ranges.append(r / s if s > 0 else 1)

            return sum(ranges) / len(ranges) if ranges else 1

        # 计算不同窗口的R/S
        log_n = []
        log_rs = []

        for n_size in [5, 10, 20, 50]:
            if n_size <= len(data):
                rs = range_over_std(n_size)
                log_n.append(math.log(n_size))
                log_rs.append(math.log(rs) if rs > 0 else 0)

        if len(log_n) < 2:
            return 0.5

        # 线性回归
        n_mean = sum(log_n) / len(log_n)
        rs_mean = sum(log_rs) / len(log_rs)

        numerator = sum((x - n_mean) * (y - rs_mean) for x, y in zip(log_n, log_rs))
        denominator = sum((x - n_mean)**2 for x in log_n)

        if denominator == 0:
            return 0.5

        hurst = numerator / denominator
        return max(0, min(1, hurst))

    # ── v6.0 新增指标 ──

    @staticmethod
    def calc_obv(closes: List[float], volumes: List[float]) -> List[float]:
        """能量潮 OBV (On-Balance Volume)"""
        obv = [0.0]
        for i in range(1, min(len(closes), len(volumes))):
            if closes[i] > closes[i-1]:
                obv.append(obv[-1] + volumes[i])
            elif closes[i] < closes[i-1]:
                obv.append(obv[-1] - volumes[i])
            else:
                obv.append(obv[-1])
        return obv

    @staticmethod
    def calc_atr(highs: List[float], lows: List[float], closes: List[float],
                 period: int = 14) -> float:
        """真实波幅 ATR (Average True Range)"""
        n = min(len(highs), len(lows), len(closes))
        if n < period + 1:
            return 0.0
        tr_list = []
        for i in range(1, n):
            tr = max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i-1]),
                abs(lows[i] - closes[i-1]),
            )
            tr_list.append(tr)
        if not tr_list:
            return 0.0
        # Wilder's smoothing
        atr = sum(tr_list[:period]) / period
        for i in range(period, len(tr_list)):
            atr = (atr * (period - 1) + tr_list[i]) / period
        return round(atr, 4)

    @staticmethod
    def calc_adx(highs: List[float], lows: List[float], closes: List[float],
                 period: int = 14) -> dict:
        """平均趋向指标 ADX (Average Directional Index)
        返回: {adx, pdi, ndi}
        ADX > 25 强趋势, ADX < 20 弱趋势/震荡
        """
        n = min(len(highs), len(lows), len(closes))
        if n < period * 2:
            return {"adx": 0.0, "pdi": 0.0, "ndi": 0.0}

        tr_list, plus_dm, minus_dm = [], [], []
        for i in range(1, n):
            tr = max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i-1]),
                abs(lows[i] - closes[i-1]),
            )
            tr_list.append(tr)
            up = highs[i] - highs[i-1]
            down = lows[i-1] - lows[i]
            plus_dm.append(up if up > down and up > 0 else 0)
            minus_dm.append(down if down > up and down > 0 else 0)

        # Wilder's smoothing
        atr = sum(tr_list[:period])
        pdi_sum = sum(plus_dm[:period])
        ndi_sum = sum(minus_dm[:period])
        pdi_vals, ndi_vals, adx_vals = [], [], []
        for i in range(period, len(tr_list)):
            atr = atr - atr / period + tr_list[i]
            pdi_sum = pdi_sum - pdi_sum / period + plus_dm[i]
            ndi_sum = ndi_sum - ndi_sum / period + minus_dm[i]
            pdi = (pdi_sum / atr * 100) if atr > 0 else 0
            ndi = (ndi_sum / atr * 100) if atr > 0 else 0
            dx = abs(pdi - ndi) / (pdi + ndi) * 100 if (pdi + ndi) > 0 else 0
            pdi_vals.append(pdi)
            ndi_vals.append(ndi)
            adx_vals.append(dx)

        # ADX = smoothed DX
        if adx_vals:
            adx = sum(adx_vals[:period]) / period if len(adx_vals) >= period else sum(adx_vals) / len(adx_vals)
            for i in range(period, len(adx_vals)):
                adx = (adx * (period - 1) + adx_vals[i]) / period
            return {
                "adx": round(adx, 2),
                "pdi": round(pdi_vals[-1] if pdi_vals else 0, 2),
                "ndi": round(ndi_vals[-1] if ndi_vals else 0, 2),
            }
        return {"adx": 0.0, "pdi": 0.0, "ndi": 0.0}

    @staticmethod
    def calc_williams_r(highs: List[float], lows: List[float], closes: List[float],
                        period: int = 14) -> float:
        """威廉指标 WR (Williams %R)
        -100 到 0: -20 以上超买, -80 以下超卖
        """
        n = min(len(highs), len(lows), len(closes))
        if n < period:
            return -50.0
        hh = max(highs[-period:])
        ll = min(lows[-period:])
        if hh == ll:
            return -50.0
        wr = (hh - closes[-1]) / (hh - ll) * -100
        return round(wr, 2)

    @staticmethod
    def calc_cci(highs: List[float], lows: List[float], closes: List[float],
                 period: int = 20) -> float:
        """商品通道指数 CCI (Commodity Channel Index)
        CCI > +100 超买, CCI < -100 超卖
        """
        n = min(len(highs), len(lows), len(closes))
        if n < period:
            return 0.0
        tp_list = [(highs[i] + lows[i] + closes[i]) / 3 for i in range(n)]
        tp = tp_list[-period:]
        tp_avg = sum(tp) / len(tp)
        md = sum(abs(t - tp_avg) for t in tp) / len(tp)
        if md == 0:
            return 0.0
        cci = (tp[-1] - tp_avg) / (0.015 * md)
        return round(cci, 2)

    @staticmethod
    def calc_mfi(highs: List[float], lows: List[float], closes: List[float],
                 volumes: List[float], period: int = 14) -> float:
        """资金流量指标 MFI (Money Flow Index)
        0-100: > 80 超买, < 20 超卖
        """
        n = min(len(highs), len(lows), len(closes), len(volumes))
        if n < period + 1:
            return 50.0
        tp_list = [(highs[i] + lows[i] + closes[i]) / 3 for i in range(n)]
        pos_flow, neg_flow = 0.0, 0.0
        for i in range(n - period, n):
            mf = tp_list[i] * volumes[i]
            if i > 0 and tp_list[i] > tp_list[i-1]:
                pos_flow += mf
            else:
                neg_flow += mf
        if neg_flow == 0:
            return 100.0
        mfr = pos_flow / neg_flow
        mfi = 100 - (100 / (1 + mfr))
        return round(mfi, 2)

    @staticmethod
    def check_ma_arrangement(prices: List[float]) -> str:
        """判断均线多头/空头排列"""
        if len(prices) < 60:
            return "数据不足"

        ma5 = TechnicalAnalyzer.calc_ma(prices, 5)
        ma10 = TechnicalAnalyzer.calc_ma(prices, 10)
        ma20 = TechnicalAnalyzer.calc_ma(prices, 20)
        ma60 = TechnicalAnalyzer.calc_ma(prices, 60)

        if ma5 > ma10 > ma20 > ma60:
            return "多头排列"
        elif ma5 < ma10 < ma20 < ma60:
            return "空头排列"
        else:
            return "混乱"

    @staticmethod
    def calc_bb_position(price: float, upper: float, mid: float, lower: float) -> float:
        """计算价格在布林带中的位置 (0-100)"""
        if upper == lower or upper == 0:
            return 50
        return (price - lower) / (upper - lower) * 100

    def analyze(self, code: str, prices: List[float], highs: List[float] = None, lows: List[float] = None) -> TechnicalIndicators:
        """
        综合技术分析

        参数:
            code: 股票代码
            prices: 收盘价列表（至少20个数据点）
            highs: 最高价列表（可选）
            lows: 最低价列表（可选）

        返回:
            TechnicalIndicators 对象

        注意:
            - 数据不足时（<20个点）会抛出ValueError
            - KDJ指标因需要历史平滑值，短期内可能有误差
            - 均线多头判断需要至少60个数据点
        """
        if len(prices) < 20:
            raise ValueError(f"[数据不足] 需要至少20个数据点进行技术分析，当前只有{len(prices)}个数据点。请检查股票代码是否正确或获取更多历史数据。")

        # 如果没有提供highs/lows，使用closes模拟
        if highs is None or len(highs) == 0:
            highs = prices
        if lows is None or len(lows) == 0:
            lows = prices

        current = prices[-1]

        # 均线计算
        ma5 = self.calc_ma(prices, 5)
        ma10 = self.calc_ma(prices, 10)
        ma20 = self.calc_ma(prices, 20)
        ma60 = self.calc_ma(prices, 60)
        ma120 = self.calc_ma(prices, 120) if len(prices) >= 120 else current
        ma250 = self.calc_ma(prices, 250) if len(prices) >= 250 else current

        # EMA计算
        ema12 = self.calc_ema(prices, 12)
        ema26 = self.calc_ema(prices, 26)

        # MACD
        macd_dif, macd_dea, macd_hist = self.calc_macd(prices)

        # RSI
        rsi6 = self.calc_rsi(prices, 6)
        rsi14 = self.calc_rsi(prices, 14)
        rsi24 = self.calc_rsi(prices, 24)

        # KDJ
        k, d, j = self.calc_kdj(highs, lows, prices)

        # 布林带
        bb_upper, bb_mid, bb_lower = self.calc_bollinger(prices)
        bb_position = self.calc_bb_position(current, bb_upper, bb_mid, bb_lower)

        # ADX (v6.0: returns dict with adx/pdi/ndi)
        adx_dict = self.calc_adx(highs, lows, prices)
        adx_value = adx_dict.get("adx", 0) if isinstance(adx_dict, dict) else 0

        # 均线排列
        ma_arrangement = self.check_ma_arrangement(prices)

        # 综合技术评分
        tech_score = self._calc_tech_score(
            current=current,
            ma5=ma5, ma10=ma10, ma20=ma20, ma60=ma60,
            rsi14=rsi14,
            macd_hist=macd_hist,
            bb_position=bb_position,
            ma_arrangement=ma_arrangement
        )

        return TechnicalIndicators(
            ma5=round(ma5, 2), ma10=round(ma10, 2), ma20=round(ma20, 2),
            ma60=round(ma60, 2), ma120=round(ma120, 2), ma250=round(ma250, 2),
            ema12=round(ema12, 2), ema26=round(ema26, 2),
            macd_dif=round(macd_dif, 4), macd_dea=round(macd_dea, 4), macd_hist=round(macd_hist, 4),
            rsi6=round(rsi6, 1), rsi14=round(rsi14, 1), rsi24=round(rsi24, 1),
            k=round(k, 1), d=round(d, 1), j=round(j, 1),
            bb_upper=round(bb_upper, 2), bb_mid=round(bb_mid, 2), bb_lower=round(bb_lower, 2),
            bb_position=round(bb_position, 1),
            adx=round(adx_value, 1),
            ma_arrangement=ma_arrangement,
            tech_score=tech_score,
            tech_signal=self._get_tech_signal(tech_score)
        )

    def _calc_tech_score(self, current: float, ma5: float, ma10: float, ma20: float, ma60: float,
                         rsi14: float, macd_hist: float, bb_position: float, ma_arrangement: str) -> float:
        """计算技术综合评分 (-100 ~ +100)"""
        score = 0

        # 均线状态 (40分)
        if ma_arrangement == "多头排列":
            score += 40
        elif ma_arrangement == "空头排列":
            score -= 40
        else:
            # 部分多头
            if ma5 > ma20:
                score += 20
            else:
                score -= 20

        # RSI (30分)
        if rsi14 < 30:
            score += 15  # 超卖，看涨
        elif rsi14 > 70:
            score -= 15  # 超买，看跌
        else:
            # 中性区间
            if rsi14 > 50:
                score += 5
            else:
                score -= 5

        # MACD (20分)
        if macd_hist > 0:
            score += 20
        else:
            score -= 20

        # 布林带位置 (10分)
        if bb_position > 80:
            score -= 10  # 接近上轨，可能回调
        elif bb_position < 20:
            score += 10  # 接近下轨，可能反弹

        return score

    def _get_tech_signal(self, score: float) -> str:
        """根据评分给出信号"""
        if score > 20:
            return "买入"
        elif score > -10:
            return "观望"
        else:
            return "卖出"

    def get_trading_signal(self, tech: TechnicalIndicators) -> Dict:
        """
        获取交易信号
        返回: {"action": "buy/sell/hold", "reason": "...", "confidence": 0-1}
        """
        signals = []

        # 均线信号
        if tech.ma_arrangement == "多头排列":
            signals.append(("买入", 0.8))
        elif tech.ma_arrangement == "空头排列":
            signals.append(("卖出", 0.8))

        # RSI信号
        if tech.rsi14 < 30:
            signals.append(("买入", 0.7))
        elif tech.rsi14 > 70:
            signals.append(("卖出", 0.7))

        # MACD信号
        if tech.macd_hist > 0:
            signals.append(("买入", 0.6))
        else:
            signals.append(("卖出", 0.6))

        # 布林带信号
        if tech.bb_position < 20:
            signals.append(("买入", 0.5))
        elif tech.bb_position > 80:
            signals.append(("卖出", 0.5))

        # 统计
        buy_signals = sum(1 for s, _ in signals if s == "买入")
        sell_signals = sum(1 for s, _ in signals if s == "卖出")

        if buy_signals > sell_signals:
            action = "买入"
            confidence = buy_signals / len(signals)
        elif sell_signals > buy_signals:
            action = "卖出"
            confidence = sell_signals / len(signals)
        else:
            action = "观望"
            confidence = 0.5

        reasons = [r for r, _ in signals]

        return {
            "action": action,
            "reasons": reasons,
            "confidence": round(confidence, 2),
            "tech_score": tech.tech_score,
            "tech_signal": tech.tech_signal
        }


# ============================================================
# v3.1.0 增量 — ATR 自适应止损 / 趋势强度评分
# ============================================================
def atr_trailing_stop(prices, highs, lows, atr_period=14, atr_multiple=2.5):
    """基于 ATR 的移动止损价 — 返回当前应设的止损位。

    Args:
        prices, highs, lows: 等长的价格序列
        atr_period: ATR 计算窗口
        atr_multiple: 止损距离 = ATR × 倍数
    """
    import numpy as _np
    p = _np.array(prices, dtype=float)
    h = _np.array(highs, dtype=float)
    l = _np.array(lows, dtype=float)
    n = min(len(p), len(h), len(l))
    if n < atr_period + 1:
        return {'stop': None, 'atr': None, 'recommendation': '样本不足'}
    trs = []
    for i in range(-atr_period, 0):
        tr = max(h[i] - l[i],
                 abs(h[i] - p[i - 1]),
                 abs(l[i] - p[i - 1]))
        trs.append(tr)
    atr = float(_np.mean(trs))
    price = float(p[-1])
    stop = price - atr * atr_multiple
    if price < l[-atr_period:].min():
        rec = '当前价已近周期低点，建议重新评估入场'
    elif price > h[-atr_period:].max():
        rec = '当前价已近周期高点，注意回落风险'
    else:
        rec = f'ATR({atr_period})={atr:.2f}，建议将止损设为 {stop:.2f}'
    return {
        'stop': round(stop, 4),
        'atr': round(atr, 4),
        'price': round(price, 4),
        'recommendation': rec,
    }


def trend_strength(prices, short=20, long=60):
    """趋势强度评分 (-100 ~ +100)，结合均线斜率与价效比。"""
    import numpy as _np
    p = _np.array(prices, dtype=float)
    if len(p) < long:
        return {'score': 0, 'level': '数据不足'}
    ma_s = float(_np.mean(p[-short:]))
    ma_l = float(_np.mean(p[-long:]))
    diff = (ma_s - ma_l) / max(ma_l, 1e-9) * 100
    if len(p) >= 2 * short:
        prev_ma_s = float(_np.mean(p[-2 * short:-short]))
        slope = (ma_s - prev_ma_s) / max(prev_ma_s, 1e-9) * 100
    else:
        slope = diff
    tail = p[-short:]
    rng = float(_np.max(tail) - _np.min(tail))
    avg_close = float(_np.mean(tail))
    direction = abs(p[-1] - p[-short]) / max(avg_close, 1e-9) * 100
    efficiency = direction / (rng + 1e-9)
    efficiency = max(0, min(1, efficiency))
    score_raw = 0.5 * diff + 0.5 * slope
    score = max(-100, min(100, score_raw * efficiency * 5))
    if score > 60:
        level = '强上升趋势'
    elif score > 25:
        level = '温和上升'
    elif score < -60:
        level = '强下降趋势'
    elif score < -25:
        level = '温和下降'
    else:
        level = '震荡 / 无明显趋势'
    return {
        'score': round(score, 1),
        'level': level,
        'ma_slope_pct': round(slope, 3),
        'ma_gap_pct': round(diff, 3),
        'efficiency': round(efficiency, 4),
    }


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/core_prediction_engine.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 三维预测引擎
# Three-Dimension Prediction Engine
# 情绪面(25%) + 估值面(25%) + 历史案例(30%) + 技术面(20%)
# """

import random
from dataclasses import dataclass, field


@dataclass
class InvestmentHorizon:
    """投资周期分析结果"""
    period: str = ""  # "短期(1-5日)"/"中期(20-60日)"/"长期(120+日)"
    period_days: int = 0

    score: float = 0  # -100 ~ +100
    signal: str = "中性"  # 强烈看多/看多/中性/看空/强烈看空
    confidence: float = 0.5  # 0 ~ 1

    # 预测值
    predicted_return: float = 0  # 预测涨跌幅%
    p10: float = 0  # 10%分位数
    p50: float = 0  # 中位数
    p90: float = 0  # 90%分位数

    # 蒙特卡洛
    prob_up: float = 50  # 上涨概率%
    prob_down: float = 50  # 下跌概率%

    # 因素
    key_factors: List[str] = field(default_factory=list)
    risk_factors: List[str] = field(default_factory=list)
    suggestion: str = ""


@dataclass
class ThreeDimensionPrediction:
    """三维预测结果"""
    # 各维度评分
    sentiment_score: float = 0   # 情绪面
    valuation_score: float = 0   # 估值面
    historical_score: float = 0  # 历史案例
    technical_score: float = 0   # 技术面

    # 加权综合评分
    composite_score: float = 0

    # 最终信号
    final_signal: str = "中性"
    confidence: float = 0.5

    # 各周期预测
    short_term: InvestmentHorizon = None
    medium_term: InvestmentHorizon = None
    long_term: InvestmentHorizon = None

    def __post_init__(self):
        if self.short_term is None:
            self.short_term = InvestmentHorizon(period="短期(1-5日)", period_days=3)
        if self.medium_term is None:
            self.medium_term = InvestmentHorizon(period="中期(20-60日)", period_days=30)
        if self.long_term is None:
            self.long_term = InvestmentHorizon(period="长期(120+日)", period_days=120)


class ThreeDimensionPredictionEngine:
    """
    三维预测引擎

    权重分配（v7.0 优化：增强短期情绪和动量权重）：
    - 情绪面 (25%): 新闻舆情、资金流向、涨跌幅
    - 估值面 (25%): PE/PB历史分位、估值中枢、安全边际
    - 历史案例 (30%): 同类股票在相似估值/情绪下的走势
    - 技术面 (20%): 均线、MACD、RSI综合信号
    """

    WEIGHTS = {
        "sentiment": 0.25,
        "valuation": 0.25,
        "historical": 0.30,
        "technical": 0.20,
    }

    # v7.0 短期预测权重（1d/3d/5d 增强情绪+动量）
    SHORT_TERM_WEIGHTS = {
        "sentiment": 0.30,     # 情绪面：新闻+论坛情绪（增强）
        "technical": 0.25,     # 技术面：RSI+MACD+KDJ
        "historical": 0.25,    # 历史案例：近期动量
        "valuation": 0.20,     # 估值面：短期影响较小（减弱）
    }

    # 预测周期参数
    SHORT_DAYS = [1, 3, 5]
    MEDIUM_DAYS = [20, 30, 60]
    LONG_DAYS = [120, 180, 250]

    def __init__(self, seed: int = None):
        if seed is not None:
            random.seed(seed)
        # 不设固定种子，每次运行产生不同的蒙特卡洛模拟结果

    def predict(
        self,
        sentiment_score: float = 0,
        valuation_score: float = 0,
        historical_score: float = 0,
        technical_score: float = 0,
        prices: List[float] = None,
        returns: List[float] = None,
        sentiment_factors: Dict = None,
        valuation_factors: Dict = None,
        technical_factors: Dict = None
    ) -> ThreeDimensionPrediction:
        """
        执行三维预测

        Args:
            sentiment_score: 情绪面评分 (-100 ~ +100)
            valuation_score: 估值面评分 (-100 ~ +100)
            historical_score: 历史案例评分 (-100 ~ +100)
            technical_score: 技术面积分 (-100 ~ +100)
            prices: 历史价格序列（用于蒙特卡洛模拟）
            returns: 历史收益率序列
            sentiment_factors: 情绪面因素详情
            valuation_factors: 估值面因素详情
            technical_factors: 技术面因素详情

        Returns:
            ThreeDimensionPrediction: 三维预测结果
        """
        sentiment_factors = sentiment_factors or {}
        valuation_factors = valuation_factors or {}
        technical_factors = technical_factors or {}

        # 计算各维度得分
        s_score = max(-100, min(100, sentiment_score))
        v_score = max(-100, min(100, valuation_score))
        h_score = max(-100, min(100, historical_score))
        t_score = max(-100, min(100, technical_score))

        # 加权综合评分
        composite = (
            s_score * self.WEIGHTS["sentiment"] +
            v_score * self.WEIGHTS["valuation"] +
            h_score * self.WEIGHTS["historical"] +
            t_score * self.WEIGHTS["technical"]
        )

        # 综合评分归一化到 -100 ~ +100
        composite = max(-100, min(100, composite))

        # 生成最终信号
        final_signal = self._score_to_signal(composite)
        confidence = self._calc_confidence(composite, s_score, v_score, h_score, t_score)

        # 创建预测结果
        result = ThreeDimensionPrediction(
            sentiment_score=round(s_score, 1),
            valuation_score=round(v_score, 1),
            historical_score=round(h_score, 1),
            technical_score=round(t_score, 1),
            composite_score=round(composite, 1),
            final_signal=final_signal,
            confidence=round(confidence, 2)
        )

        # 如果有价格数据，执行蒙特卡洛模拟
        if prices and len(prices) >= 30:
            result = self._add_monte_carlo_predictions(result, prices, returns)

        # 生成各周期预测
        result = self._generate_horizon_predictions(result, s_score, v_score, h_score, t_score,
                                                    sentiment_factors, valuation_factors, technical_factors)

        return result

    def _score_to_signal(self, score: float) -> str:
        """根据评分生成信号"""
        if score > 60:
            return "强烈看多"
        elif score > 30:
            return "看多"
        elif score > -30:
            return "中性"
        elif score > -60:
            return "看空"
        else:
            return "强烈看空"

    def _calc_confidence(self, composite: float, s: float, v: float, h: float, t: float) -> float:
        """计算预测置信度"""
        # 各维度一致性
        scores = [abs(s), abs(v), abs(h), abs(t)]
        avg_signal = sum(scores) / len(scores)
        signal_consistency = min(1.0, avg_signal / 50)

        # 综合评分绝对值
        score_abs = abs(composite)

        # 置信度 = 信号一致性 * 0.5 + 评分强度 * 0.5
        confidence = signal_consistency * 0.5 + (score_abs / 100) * 0.5

        return min(0.95, max(0.3, confidence))

    def _add_monte_carlo_predictions(
        self,
        result: ThreeDimensionPrediction,
        prices: List[float],
        returns: List[float] = None
    ) -> ThreeDimensionPrediction:
        """添加蒙特卡洛模拟预测"""
        if returns is None:
            if len(prices) < 2:
                returns = []
            else:
                returns = [prices[i] / prices[i-1] - 1 for i in range(1, len(prices))]

        if len(returns) < 20:
            return result

        # 计算收益率统计
        mu = sum(returns) / len(returns)
        variance = sum((r - mu) ** 2 for r in returns) / len(returns)
        sigma = math.sqrt(variance) if variance > 0 else 0.1

        last_price = prices[-1]

        # v7.0: 计算动量调整因子（近期20日 vs 长期60日）
        momentum_adj = 0.0
        if len(returns) >= 60:
            recent_mu = sum(returns[-20:]) / 20 if len(returns) >= 20 else mu
            long_mu = sum(returns[-60:]) / 60
            momentum_adj = max(-1.0, min(1.0, (recent_mu - long_mu) / (sigma + 1e-12) * 2))
        elif len(returns) >= 20:
            recent_mu = sum(returns[-20:]) / 20
            if abs(mu) > 1e-12:
                momentum_adj = max(-1.0, min(1.0, (recent_mu - mu) / abs(mu) * 0.5))

        # 短期模拟 (500次)
        short_returns = self._simulate(sigma, mu, 3, 500, momentum_adj)
        result.short_term = self._create_horizon(
            "短期(1-5日)", 3,
            self._calc_score_from_simulation(short_returns, last_price),
            last_price, short_returns
        )

        # 中期模拟 (500次)
        medium_returns = self._simulate(sigma, mu, 30, 500, momentum_adj * 0.5)
        result.medium_term = self._create_horizon(
            "中期(20-60日)", 30,
            self._calc_score_from_simulation(medium_returns, last_price),
            last_price, medium_returns
        )

        # 长期模拟 (500次) — 动量影响减半
        long_returns = self._simulate(sigma, mu, 120, 500, momentum_adj * 0.2)
        result.long_term = self._create_horizon(
            "长期(120+日)", 120,
            self._calc_score_from_simulation(long_returns, last_price),
            last_price, long_returns
        )

        return result

    def _simulate(self, sigma: float, mu: float, days: int, sims: int,
                  momentum_adj: float = 0.0) -> List[float]:
        """蒙特卡洛模拟（v7.0: 支持动量调整因子）

        Args:
            sigma: 日波动率
            mu: 日均收益率
            days: 模拟天数
            sims: 模拟次数
            momentum_adj: 动量调整因子(-1~1)，短期增强信号敏感性
        """
        # v7.0: 信号驱动 μ 调整幅度从 0.25σ 扩大到 0.35σ
        adj = max(-0.35, min(0.35, momentum_adj * 0.35))
        mu_adj = mu + adj * sigma
        results = []
        for _ in range(sims):
            price = 1.0
            for _ in range(days):
                price *= (1 + random.gauss(mu_adj / 252, sigma))
            results.append(price - 1.0)  # 返回收益率
        return results

    def _calc_score_from_simulation(self, returns: List[float], last_price: float) -> float:
        """从模拟结果计算评分"""
        if not returns:
            return 0

        # 平均收益
        avg_return = sum(returns) / len(returns)

        # 上涨概率
        prob_up = sum(1 for r in returns if r > 0) / len(returns)

        # 综合评分：均值*50 + 上涨概率*50
        score = avg_return * 500 + prob_up * 50 - 50

        return max(-100, min(100, score))

    def _create_horizon(
        self,
        period: str,
        period_days: int,
        score: float,
        last_price: float,
        returns: List[float]
    ) -> InvestmentHorizon:
        """创建投资周期预测"""
        if not returns:
            return InvestmentHorizon(period=period, period_days=period_days)

        returns_sorted = sorted(returns)
        n = len(returns_sorted)

        p10 = returns_sorted[int(n * 0.1)]
        p50 = returns_sorted[n // 2]
        p90 = returns_sorted[int(n * 0.9)]

        prob_up = sum(1 for r in returns if r > 0) / len(returns) * 100
        prob_down = sum(1 for r in returns if r < 0) / len(returns) * 100

        predicted_return = sum(returns) / len(returns) * 100

        return InvestmentHorizon(
            period=period,
            period_days=period_days,
            score=round(score, 1),
            signal=self._score_to_signal(score),
            confidence=round(min(0.9, 0.5 + abs(score) / 200), 2),
            predicted_return=round(predicted_return, 2),
            p10=round(p10 * 100, 2),
            p50=round(p50 * 100, 2),
            p90=round(p90 * 100, 2),
            prob_up=round(prob_up, 1),
            prob_down=round(prob_down, 1)
        )

    def _generate_horizon_predictions(
        self,
        result: ThreeDimensionPrediction,
        s: float, v: float, h: float, t: float,
        sentiment_factors: Dict,
        valuation_factors: Dict,
        technical_factors: Dict
    ) -> ThreeDimensionPrediction:
        """生成各周期预测及建议"""

        # 短期预测因素
        short_factors = []
        if s > 30:
            short_factors.append("情绪面偏好")
        elif s < -30:
            short_factors.append("情绪面承压")

        if technical_factors.get("rsi"):
            if technical_factors["rsi"] < 30:
                short_factors.append("RSI超卖反弹")
            elif technical_factors["rsi"] > 70:
                short_factors.append("RSI超买回调")

        if technical_factors.get("macd_hist", 0) > 0:
            short_factors.append("MACD金叉")
        elif technical_factors.get("macd_hist", 0) < 0:
            short_factors.append("MACD死叉")

        result.short_term.key_factors = short_factors[:3]
        result.short_term.suggestion = self._generate_short_suggestion(result.short_term.score, short_factors)

        # 中期预测因素
        medium_factors = []
        if v > 20:
            medium_factors.append("估值偏低")
        elif v < -20:
            medium_factors.append("估值偏高")

        if technical_factors.get("ma_arrangement"):
            if technical_factors["ma_arrangement"] == "多头排列":
                medium_factors.append("均线多头")
            else:
                medium_factors.append("均线空头")

        result.medium_term.key_factors = medium_factors[:3]
        result.medium_term.suggestion = self._generate_medium_suggestion(result.medium_term.score, medium_factors)

        # 长期预测因素
        long_factors = []
        if h > 30:
            long_factors.append("历史同类走势强")
        elif h < -30:
            long_factors.append("历史同类走势弱")

        if valuation_factors.get("margin_of_safety"):
            ms = valuation_factors["margin_of_safety"]
            if ms > 20:
                long_factors.append(f"安全边际{ms:.0f}%")
            elif ms < -10:
                long_factors.append(f"溢价风险{-ms:.0f}%")

        result.long_term.key_factors = long_factors[:3]
        result.long_term.suggestion = self._generate_long_suggestion(result.long_term.score, long_factors)

        # 风险因素
        result.short_term.risk_factors = self._get_risk_factors(s, v, h, t, "short")
        result.medium_term.risk_factors = self._get_risk_factors(s, v, h, t, "medium")
        result.long_term.risk_factors = self._get_risk_factors(s, v, h, t, "long")

        return result

    def _get_risk_factors(self, s: float, v: float, h: float, t: float, period: str) -> List[str]:
        """获取风险因素"""
        risks = []

        if s > 70:
            risks.append("情绪过热可能回调")
        if s < -70:
            risks.append("情绪极度悲观")

        if v > 60:
            risks.append("估值偏高")
        if v < -60:
            risks.append("基本面可能恶化")

        if t < -40:
            risks.append("技术面走弱")
        if t > 40:
            risks.append("技术超买")

        if period == "short":
            if t < -20:
                risks.append("短期趋势向下")
        elif period == "medium":
            if v > 40:
                risks.append("中期估值压力")
        elif period == "long":
            if h < -20:
                risks.append("长期历史表现差")

        return risks[:3]

    def _generate_short_suggestion(self, score: float, factors: List[str]) -> str:
        """生成短期建议"""
        if score > 30:
            return "可适当参与，短线机会明确"
        elif score > 0:
            return "轻仓观望，等待确认信号"
        elif score > -30:
            return "谨慎操作，控制仓位"
        else:
            return "回避短期，等待底部确认"

    def _generate_medium_suggestion(self, score: float, factors: List[str]) -> str:
        """生成中期建议"""
        if score > 30:
            return "中期看好，可逢低布局"
        elif score > 0:
            return "中性偏多，择机配置"
        elif score > -30:
            return "谨慎对待，等待趋势明朗"
        else:
            return "中期承压，控制风险"

    def _generate_long_suggestion(self, score: float, factors: List[str]) -> str:
        """生成长期建议"""
        if score > 30:
            return "长期价值显现，适合定投"
        elif score > 0:
            return "长期布局，耐心持有"
        elif score > -30:
            return "长期中性，观望为主"
        else:
            return "长期谨慎，控制仓位"

    def predict_with_factors(
        self,
        news_sentiment: float = 0,    # 新闻情感 (-1 ~ 1)
        money_flow: float = 0,        # 资金流向 (-100 ~ +100)
        change_pct: float = 0,        # 当日涨跌幅 (-10 ~ +10)
        pe_percentile: float = 50,    # PE历史分位 (0-100)
        pb_percentile: float = 50,    # PB历史分位 (0-100)
        similar_returns: List[float] = None,  # 同类股票历史收益
        tech_score: float = 0,        # 技术综合评分 (-100 ~ +100)
        ma_status: str = "混乱",      # 均线状态
        rsi: float = 50,             # RSI值
        macd_hist: float = 0         # MACD柱
    ) -> ThreeDimensionPrediction:
        """
        使用因子直接预测（简化接口）

        Args:
            news_sentiment: 新闻情感 (-1 ~ 1, 正=利好)
            money_flow: 资金流向 (-100 ~ +100, 正=流入)
            change_pct: 当日涨跌幅 (-10 ~ +10)
            pe_percentile: PE历史分位 (0-100)
            pb_percentile: PB历史分位 (0-100)
            similar_returns: 同类股票历史收益率序列
            tech_score: 技术综合评分 (-100 ~ +100)
            ma_status: 均线状态
            rsi: RSI值
            macd_hist: MACD柱

        Returns:
            ThreeDimensionPrediction
        """
        # 情绪面评分
        sentiment_score = (
            news_sentiment * 30 +  # 新闻情感 * 30
            money_flow * 0.4 +     # 资金流向
            change_pct * 5         # 涨跌幅 * 5
        )

        # 估值面评分
        val_offset = 50 - (pe_percentile + pb_percentile) / 2
        valuation_score = val_offset * 1.2

        # 历史案例评分
        historical_score = 0
        if similar_returns:
            avg_return = sum(similar_returns) / len(similar_returns)
            historical_score = avg_return * 100

        # 技术面评分
        technical_score = tech_score

        return self.predict(
            sentiment_score=sentiment_score,
            valuation_score=valuation_score,
            historical_score=historical_score,
            technical_score=technical_score,
            sentiment_factors={
                "news_sentiment": news_sentiment,
                "money_flow": money_flow,
                "change_pct": change_pct
            },
            valuation_factors={
                "pe_percentile": pe_percentile,
                "pb_percentile": pb_percentile
            },
            technical_factors={
                "ma_status": ma_status,
                "rsi": rsi,
                "macd_hist": macd_hist
            }
        )
