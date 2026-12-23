"""大佬策略面板：统一快照 MasterInput、六位大佬（索罗斯/费雪/达利欧/马克斯/格林布拉特/利弗莫尔）与圆桌共识 MasterCouncil，以及经典风格 Agent（巴菲特/格雷厄姆/林奇/技术面/情绪面）。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_master_input.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 大佬策略统一输入层 (v9.5)
# Master Strategy Unified Input Layer
# =====================================
# 所有大佬策略 Agent（索罗斯/费雪/达利欧/霍华德·马克斯/格林布拉特/利弗莫尔）
# 共享同一份市场快照输入 `MasterInput` 与统一输出 `MasterResult`。
#
# 设计原则（与项目既有模块一致）：
# 1. 纯标准库、纯函数，零依赖
# 2. 数据缺失诚实降级：无价格序列/无基本面时标记 confidence，不编造评分
# 3. 行情派生特征（动量/波动/回撤/52周位置）统一在此计算，各大师只消费
# """

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def score_to_signal(score: float, confidence: float = 1.0) -> str:
    """评分 → 信号（-100~+100 统一映射）。

    confidence 过低（数据不足）时返回"数据不足"而非误导性信号。
    """
    if confidence < 0.3:
        return "数据不足"
    if score >= 50:
        return "强烈买入"
    if score >= 20:
        return "买入"
    if score > -20:
        return "中性"
    if score > -50:
        return "卖出"
    return "强烈卖出"


@dataclass
class MasterResult:
    """大佬策略统一输出"""
    master: str = ""          # 英文标识（soros/fisher/...）
    name_cn: str = ""         # 中文名
    style: str = ""           # 风格一句话
    score: float = 0.0        # 综合评分 -100 ~ +100
    signal: str = "中性"      # 强烈买入/买入/中性/卖出/强烈卖出/数据不足
    confidence: float = 0.0   # 数据完整度 0~1（决定评分可信程度）
    key_points: List[str] = field(default_factory=list)  # 关键依据


@dataclass
class MasterInput:
    """大佬策略统一输入快照。

    基本面字段（roe/revenue_growth/net_margin/pe/pb/dividend_yield）
    均可缺省（0 视为缺失）；closes 为日线收盘价序列（最新在末尾）。
    """
    code: str = ""
    name: str = ""
    price: float = 0.0
    # 估值
    pe: float = 0.0             # 市盈率（<=0 视为缺失）
    pb: float = 0.0             # 市净率（<=0 视为缺失）
    dividend_yield: float = 0.0  # 股息率 %
    # 基本面
    roe: float = 0.0            # 净资产收益率 %
    revenue_growth: float = 0.0  # 营收增速 %
    net_margin: float = 0.0     # 净利率 %
    # 行情序列（最新在末尾）
    closes: List[float] = field(default_factory=list)
    # 派生特征（from_market 自动填充）
    ret_20: float = 0.0        # 20 日收益率 %
    ret_60: float = 0.0        # 60 日收益率 %
    ret_250: float = 0.0       # 250 日收益率 %
    ann_vol: float = 0.0       # 年化波动率 %
    max_dd_250: float = 0.0    # 近一年最大回撤 %（负值）
    pos_52w: float = 0.5       # 52 周区间位置 0~1
    has_prices: bool = False   # 行情序列是否可用
    has_fundamentals: bool = False  # 基本面是否可用

    # ── 构造 ──────────────────────────────────────────────

    @classmethod
    def from_market(
        cls,
        code: str = "",
        name: str = "",
        price: float = 0.0,
        pe: float = 0.0,
        pb: float = 0.0,
        dividend_yield: float = 0.0,
        roe: float = 0.0,
        revenue_growth: float = 0.0,
        net_margin: float = 0.0,
        closes: Optional[List[float]] = None,
    ) -> "MasterInput":
        """从行情 + 基本面构建快照，自动计算派生特征。"""
        closes = [float(c) for c in (closes or []) if c and float(c) > 0]
        inp = cls(
            code=code, name=name, price=price, pe=pe, pb=pb,
            dividend_yield=dividend_yield, roe=roe,
            revenue_growth=revenue_growth, net_margin=net_margin,
            closes=closes,
        )
        inp.has_prices = len(closes) >= 20
        inp.has_fundamentals = any(v for v in (roe, revenue_growth, net_margin))
        if inp.has_prices:
            inp.ret_20 = cls._ret(closes, 20)
            inp.ret_60 = cls._ret(closes, 60)
            inp.ret_250 = cls._ret(closes, 250)
            inp.ann_vol = cls._annualized_vol(closes)
            inp.max_dd_250 = cls._max_drawdown(closes[-250:])
            inp.pos_52w = cls._range_position(closes[-250:])
        if price <= 0 and closes:
            inp.price = closes[-1]
        return inp

    # ── 派生特征计算（纯函数）──────────────────────────────

    @staticmethod
    def _ret(closes: List[float], days: int) -> float:
        """区间收益率 %；数据不足返回 0"""
        if len(closes) <= days or closes[-days - 1] <= 0:
            return 0.0
        return (closes[-1] / closes[-days - 1] - 1) * 100

    @staticmethod
    def _annualized_vol(closes: List[float], window: int = 60) -> float:
        """年化波动率 %（最近 window 日对数收益标准差 × √250）"""
        seg = closes[-window - 1:]
        if len(seg) < 11:
            return 0.0
        rets = [math.log(seg[i] / seg[i - 1]) for i in range(1, len(seg))
                if seg[i - 1] > 0]
        if len(rets) < 10:
            return 0.0
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        return math.sqrt(max(var, 0.0)) * math.sqrt(250) * 100

    @staticmethod
    def _max_drawdown(closes: List[float]) -> float:
        """最大回撤 %（负值）"""
        if not closes:
            return 0.0
        peak, mdd = closes[0], 0.0
        for c in closes:
            if c > peak:
                peak = c
            if peak > 0:
                dd = (c / peak - 1) * 100
                if dd < mdd:
                    mdd = dd
        return mdd

    @staticmethod
    def _range_position(closes: List[float]) -> float:
        """当前价在区间最高/最低之间的位置 0~1"""
        if not closes:
            return 0.5
        hi, lo = max(closes), min(closes)
        if hi <= lo:
            return 0.5
        return _clamp((closes[-1] - lo) / (hi - lo), 0.0, 1.0)

    # ── 便利读取 ──────────────────────────────────────────

    def momentum_blend(self) -> float:
        """短/中/长期动量加权混合（%），趋势延续性度量"""
        return self.ret_20 * 0.5 + self.ret_60 * 0.3 + self.ret_250 * 0.2

    def data_completeness(self) -> float:
        """数据完整度 0~1：行情 0.6 + 估值 0.2 + 基本面 0.2"""
        c = 0.0
        if self.has_prices:
            c += 0.6
        if self.pe > 0 or self.pb > 0:
            c += 0.2
        if self.has_fundamentals:
            c += 0.2
        return c


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_buffett.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 巴菲特分析 Agent
# Warren Buffett Analysis Agent
# 分析：盈利能力、护城河、管理质量、内在价值、安全边际
# """

from typing import Dict, List, Tuple
from dataclasses import dataclass


@dataclass
class BuffettAnalysis:
    """巴菲特分析结果"""
    # 盈利能力
    roe: float = 0              # 净资产收益率
    operating_margin: float = 0 # 营业利润率
    profit_quality: float = 0   # 盈利质量

    # 护城河
    moat_score: float = 0      # 护城河评分
    roe_consistency: float = 0  # ROE一致性

    # 管理质量
    management_score: float = 0 # 管理评分

    # 价值评估
    intrinsic_value: float = 0  # 内在价值
    margin_of_safety: float = 0  # 安全边际

    # 综合评分
    buffett_score: float = 0    # 巴菲特综合评分 (-100 ~ +100)
    signal: str = "中性"        # 强烈买入/买入/中性/卖出/强烈卖出


class BuffettAnalyzer:
    """
    巴菲特价值投资分析

    核心原则：
    1. 盈利能力：ROE > 15%，营业利润率稳定
    2. 护城河：ROE一致性高、毛利率稳定、研发投入
    3. 管理质量：股票回购、分红、股东权益增长
    4. 内在价值：三阶段DCF模型
    5. 安全边际：价格低于内在价值时有投资价值
    """

    def __init__(self):
        self.ROE_THRESHOLD = 15  # ROE阈值
        self.MARGIN_THRESHOLD = 15  # 营业利润率阈值

    def analyze(
        self,
        roe: float = 0,                  # 净资产收益率
        net_income: float = 0,           # 净利润
        total_assets: float = 0,         # 总资产
        revenue: float = 0,              # 营业收入
        operating_margin: float = 0,    # 营业利润率
        shares_outstanding: float = 0,  # 流通股数
        price: float = 0,                # 当前股价
        bvps: float = 0,                 # 每股净资产
        eps: float = 0,                 # 每股收益
        fcf: float = 0,                 # 自由现金流
        growth_rate: float = 0.15,      # 增长率
        dividend_paid: float = 0,       # 分红金额
        shares_repurchase: float = 0,  # 回购金额
        roe_history: List[float] = None,  # ROE历史序列
        gross_margin_history: List[float] = None,  # 毛利率历史
    ) -> BuffettAnalysis:
        """
        执行巴菲特风格分析

        Args:
            roe: 净资产收益率
            net_income: 净利润
            total_assets: 总资产
            revenue: 营业收入
            operating_margin: 营业利润率
            shares_outstanding: 流通股数
            price: 当前股价
            bvps: 每股净资产
            eps: 每股收益
            fcf: 自由现金流
            growth_rate: 增长率
            dividend_paid: 分红金额
            shares_repurchase: 回购金额
            roe_history: ROE历史序列
            gross_margin_history: 毛利率历史

        Returns:
            BuffettAnalysis: 巴菲特分析结果
        """
        roe_history = roe_history or []
        gross_margin_history = gross_margin_history or []

        # 1. 盈利能力评分 (10分)
        profit_score = 0
        if roe > self.ROE_THRESHOLD:
            profit_score += 4
        elif roe > 10:
            profit_score += 2

        if operating_margin > self.MARGIN_THRESHOLD:
            profit_score += 3
        elif operating_margin > 5:
            profit_score += 1

        # 盈利稳定性
        if len(roe_history) >= 3:
            positive_years = sum(1 for r in roe_history if r > 0)
            consistency = positive_years / len(roe_history)
            if consistency > 0.8:
                profit_score += 3
            elif consistency > 0.5:
                profit_score += 1

        # 2. 护城河评分 (5分)
        moat_score = 0

        # ROE一致性 > 80% 得2分
        if len(roe_history) >= 3:
            roe_std = self._calc_std(roe_history)
            roe_mean = sum(roe_history) / len(roe_history)
            if roe_mean > 0 and roe_std / roe_mean < 0.3:
                moat_score += 2

        # 毛利率稳定（波动<20%）得2分
        if len(gross_margin_history) >= 3:
            gm_std = self._calc_std(gross_margin_history)
            gm_mean = sum(gross_margin_history) / len(gross_margin_history)
            if gm_mean > 0 and gm_std / gm_mean < 0.2:
                moat_score += 2

        # 营业利润率高（>15%）得1分
        if operating_margin > 20:
            moat_score += 1

        # 3. 管理质量评分 (2分)
        mgmt_score = 0

        # 回购股票 +1
        if shares_repurchase > 0:
            mgmt_score += 1

        # 分红 +1
        if dividend_paid > 0:
            mgmt_score += 1

        # 4. 计算内在价值（简化DCF）
        intrinsic_value_total = self._calc_dcf_intrinsic_value(fcf, growth_rate)
        # v5.0 修复：原代码将总值直接与每股 price 比较，导致安全边际计算错误
        # 正确做法：总值 / 总股本 = 每股内在价值
        if shares_outstanding > 0:
            intrinsic_value = intrinsic_value_total / shares_outstanding
        else:
            intrinsic_value = intrinsic_value_total  # 兜底：无股本数据时保留原行为

        # 5. 安全边际
        margin_of_safety = 0
        if intrinsic_value > 0 and price > 0:
            margin_of_safety = (intrinsic_value - price) / intrinsic_value * 100

        # 6. 综合评分
        # 盈利能力 40% + 护城河 25% + 管理 10% + 安全边际 25%
        buffett_score = (
            profit_score * 0.4 * 10 +  # 转换为 -100 ~ +100
            moat_score * 0.25 * 10 +
            mgmt_score * 0.1 * 10 +
            (margin_of_safety / 50 * 100) * 0.25
        )
        buffett_score = max(-100, min(100, buffett_score))

        # 7. 信号
        signal = self._get_signal(buffett_score, margin_of_safety)

        return BuffettAnalysis(
            roe=round(roe, 2) if roe > 0 else 0,
            operating_margin=round(operating_margin, 2) if operating_margin > 0 else 0,
            profit_quality=round(profit_score / 10 * 100, 1),
            moat_score=round(moat_score / 5 * 100, 1),
            roe_consistency=round(sum(roe_history) / len(roe_history) if roe_history else 0, 1),
            management_score=round(mgmt_score / 2 * 100, 1),
            intrinsic_value=round(intrinsic_value, 2),
            margin_of_safety=round(margin_of_safety, 1),
            buffett_score=round(buffett_score, 1),
            signal=signal
        )

    @staticmethod
    def _calc_std(values: List[float]) -> float:
        """计算标准差"""
        if not values:
            return 0
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        return variance ** 0.5

    @staticmethod
    def _calc_dcf_intrinsic_value(
        fcf: float,
        growth_rate: float,
        discount_rate: float = 0.08,
        years: int = 5,
        terminal_growth: float = 0.025
    ) -> float:
        """
        简化DCF内在价值计算

        Args:
            fcf: 自由现金流
            growth_rate: 增长率
            discount_rate: 折现率
            years: 预测年数
            terminal_growth: 永续增长率

        Returns:
            内在价值
        """
        if fcf <= 0:
            return 0

        # 简化处理：使用单阶段模型 + 永续价值
        # 第一阶段（前5年）
        pv_high = 0
        for i in range(1, years + 1):
            fcf_future = fcf * ((1 + growth_rate) ** i)
            pv = fcf_future / ((1 + discount_rate) ** i)
            pv_high += pv

        # 永续价值
        terminal_fcf = fcf * ((1 + growth_rate) ** years) * (1 + terminal_growth)
        terminal_value = terminal_fcf / (discount_rate - terminal_growth)
        pv_terminal = terminal_value / ((1 + discount_rate) ** years)

        return pv_high + pv_terminal

    @staticmethod
    def _get_signal(score: float, margin_of_safety: float) -> str:
        """根据评分和安全边际生成信号"""
        if score > 60 and margin_of_safety > 20:
            return "强烈买入"
        elif score > 30 or margin_of_safety > 10:
            return "买入"
        elif score < -60 or margin_of_safety < -20:
            return "强烈卖出"
        elif score < -30 or margin_of_safety < -10:
            return "卖出"
        else:
            return "中性"

    def get_investment_advice(self, analysis: BuffettAnalysis) -> Dict:
        """
        获取巴菲特风格投资建议

        Returns:
            Dict: {"action": str, "reason": str, "target_price": float}
        """
        advice = {
            "action": analysis.signal,
            "intrinsic_value": analysis.intrinsic_value,
            "margin_of_safety": analysis.margin_of_safety,
            "key_points": []
        }

        # 关键点
        if analysis.roe > self.ROE_THRESHOLD:
            advice["key_points"].append(f"ROE {analysis.roe:.1f}% > {self.ROE_THRESHOLD}%, 盈利能力强")
        elif analysis.roe > 0:
            advice["key_points"].append(f"ROE {analysis.roe:.1f}% < {self.ROE_THRESHOLD}%, 盈利能力一般")

        if analysis.operating_margin > self.MARGIN_THRESHOLD:
            advice["key_points"].append(f"营业利润率 {analysis.operating_margin:.1f}% > {self.MARGIN_THRESHOLD}%, 护城河宽")

        if analysis.margin_of_safety > 20:
            advice["key_points"].append(f"安全边际 {analysis.margin_of_safety:.1f}%, 价值显著")
        elif analysis.margin_of_safety < 0:
            advice["key_points"].append(f"溢价 {abs(analysis.margin_of_safety):.1f}%, 注意风险")

        # 建议操作
        if analysis.signal == "强烈买入":
            advice["suggestion"] = "当前价格显著低于内在价值，安全边际高，建议积极买入"
            advice["target_price"] = analysis.intrinsic_value * 0.85
        elif analysis.signal == "买入":
            advice["suggestion"] = "价格具有安全边际，可考虑买入"
            advice["target_price"] = analysis.intrinsic_value * 0.9
        elif analysis.signal == "中性":
            advice["suggestion"] = "估值合理，观望为主"
            advice["target_price"] = analysis.intrinsic_value
        elif analysis.signal == "卖出":
            advice["suggestion"] = "价格高于内在价值，建议减仓"
            advice["target_price"] = analysis.intrinsic_value * 1.1
        else:
            advice["suggestion"] = "显著高估，建议清仓"
            advice["target_price"] = analysis.intrinsic_value * 1.2

        return advice


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_graham.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 格雷厄姆分析 Agent
# Benjamin Graham Analysis Agent
# 分析：盈利稳定性、财务实力、Graham Number、NCAV、安全边际
# """


@dataclass
class GrahamAnalysis:
    """格雷厄姆分析结果"""
    # 盈利稳定性
    eps_stability: float = 0  # EPS稳定性评分
    eps_growth_trend: float = 0  # EPS增长趋势
    positive_years: int = 0  # 正EPS年数

    # 财务实力
    current_ratio: float = 0  # 流动比率
    debt_ratio: float = 0      # 资产负债率
    dividend_record: float = 0 # 分红记录

    # 估值
    graham_number: float = 0   # 格雷厄姆数值
    ncav: float = 0             # NCAV流动资产净值
    margin_of_safety: float = 0  # 安全边际

    # 综合评分
    graham_score: float = 0     # 格雷厄姆综合评分
    signal: str = "中性"       # 信号


class GrahamAnalyzer:
    """
    格雷厄姆价值投资分析

    核心原则：
    1. 盈利稳定性：正EPS年数多、EPS增长稳定
    2. 财务实力：流动比率>2、资产负债率<50%、有分红记录
    3. 估值：Graham Number、NCAV、安全边际
    """

    def __init__(self):
        self.CURRENT_RATIO_THRESHOLD = 2.0
        self.DEBT_RATIO_THRESHOLD = 0.5

    def analyze(
        self,
        eps_history: List[float] = None,  # EPS历史序列
        current_ratio: float = 0,    # 流动比率
        total_assets: float = 0,     # 总资产
        total_liabilities: float = 0,  # 总负债
        current_assets: float = 0,   # 流动资产
        bvps: float = 0,             # 每股净资产
        price: float = 0,            # 当前股价
        dividend_history: List[float] = None,  # 分红历史
        years: int = 7,             # 分析年数
    ) -> GrahamAnalysis:
        """
        执行格雷厄姆风格分析

        Args:
            eps_history: EPS历史序列
            current_ratio: 流动比率
            total_assets: 总资产
            total_liabilities: 总负债
            current_assets: 流动资产
            bvps: 每股净资产
            price: 当前股价
            dividend_history: 分红历史
            years: 分析年数

        Returns:
            GrahamAnalysis
        """
        eps_history = eps_history or []
        dividend_history = dividend_history or []

        # 1. 盈利稳定性 (4分)
        eps_stability = 0
        if len(eps_history) >= years:
            recent_eps = eps_history[-years:]
            positive_years = sum(1 for e in recent_eps if e > 0)
            eps_stability = positive_years / years * 4

            # EPS增长趋势
            if len(recent_eps) >= 2:
                first_half = sum(recent_eps[:len(recent_eps)//2]) / (len(recent_eps)//2)
                second_half = sum(recent_eps[len(recent_eps)//2:]) / (len(recent_eps) - len(recent_eps)//2)
                if first_half > 0:
                    eps_growth_trend = (second_half / first_half - 1) * 100
                else:
                    eps_growth_trend = 0
            else:
                eps_growth_trend = 0
        else:
            positive_years = sum(1 for e in eps_history if e > 0)
            eps_stability = positive_years / max(1, len(eps_history)) * 4
            eps_growth_trend = 0

        # 2. 财务实力 (5分)
        financial_score = 0

        # 流动比率 >= 2 得2分
        if current_ratio >= self.CURRENT_RATIO_THRESHOLD:
            financial_score += 2
        elif current_ratio >= 1.5:
            financial_score += 1

        # 资产负债率 < 50% 得2分
        if total_assets > 0:
            debt_ratio = total_liabilities / total_assets
            if debt_ratio < self.DEBT_RATIO_THRESHOLD:
                financial_score += 2
            elif debt_ratio < 0.6:
                financial_score += 1
        else:
            debt_ratio = 0

        # 有分红记录 +1
        if dividend_history and sum(dividend_history) > 0:
            financial_score += 1

        # 3. Graham Number
        eps_ttm = eps_history[-1] if eps_history else 0
        graham_number = self._calc_graham_number(eps_ttm, bvps)

        # 4. NCAV
        ncav = self._calc_ncav(current_assets, total_liabilities)

        # 5. 安全边际
        margin_of_safety = 0
        if graham_number > 0 and price > 0:
            margin_of_safety = (graham_number - price) / graham_number * 100
        elif ncav > 0 and price > 0:
            margin_of_safety = (ncav - price) / ncav * 100

        # 6. 综合评分
        # 盈利稳定性 30% + 财务实力 30% + 估值安全边际 40%
        graham_score = (
            eps_stability / 4 * 100 * 0.3 +
            financial_score / 5 * 100 * 0.3 +
            max(0, min(100, margin_of_safety)) * 0.4
        )
        graham_score = max(-100, min(100, graham_score))

        # 7. 信号
        signal = self._get_signal(graham_score, margin_of_safety)

        return GrahamAnalysis(
            eps_stability=round(eps_stability, 2),
            eps_growth_trend=round(eps_growth_trend, 1),
            positive_years=positive_years,
            current_ratio=round(current_ratio, 2) if current_ratio > 0 else 0,
            debt_ratio=round(debt_ratio * 100, 1) if debt_ratio > 0 else 0,
            dividend_record=round(len([d for d in dividend_history if d > 0]) / max(1, len(dividend_history)) * 100, 1),
            graham_number=round(graham_number, 2),
            ncav=round(ncav, 2),
            margin_of_safety=round(margin_of_safety, 1),
            graham_score=round(graham_score, 1),
            signal=signal
        )

    @staticmethod
    def _calc_graham_number(eps: float, bvps: float) -> float:
        """
        Graham Number = sqrt(22.5 * EPS * Book Value Per Share)
        """
        if eps <= 0 or bvps <= 0:
            return 0
        return (22.5 * eps * bvps) ** 0.5

    @staticmethod
    def _calc_ncav(current_assets: float, total_liabilities: float) -> float:
        """
        NCAV = 流动资产 - 总负债
        格雷厄姆认为市值为NCAV的2/3以下时有安全边际
        """
        return current_assets - total_liabilities

    @staticmethod
    def _get_signal(score: float, margin_of_safety: float) -> str:
        """根据评分和安全边际生成信号"""
        if score > 60 and margin_of_safety > 30:
            return "强烈买入"
        elif score > 30 or margin_of_safety > 20:
            return "买入"
        elif score < -60 or margin_of_safety < -30:
            return "强烈卖出"
        elif score < -30 or margin_of_safety < -20:
            return "卖出"
        else:
            return "中性"

    def get_investment_advice(self, analysis: GrahamAnalysis) -> Dict:
        """获取格雷厄姆风格投资建议"""
        advice = {
            "action": analysis.signal,
            "graham_number": analysis.graham_number,
            "ncav": analysis.ncav,
            "margin_of_safety": analysis.margin_of_safety,
            "key_points": []
        }

        # 关键点
        if analysis.graham_number > 0:
            advice["key_points"].append(f"Graham Number: {analysis.graham_number:.2f}")

        if analysis.ncav > 0:
            advice["key_points"].append(f"NCAV: {analysis.ncav:.2f}万")

        if analysis.current_ratio >= self.CURRENT_RATIO_THRESHOLD:
            advice["key_points"].append(f"流动比率 {analysis.current_ratio:.2f} >= {self.CURRENT_RATIO_THRESHOLD}, 财务健康")
        else:
            advice["key_points"].append(f"流动比率 {analysis.current_ratio:.2f} < {self.CURRENT_RATIO_THRESHOLD}")

        if analysis.debt_ratio < 50:
            advice["key_points"].append(f"资产负债率 {analysis.debt_ratio:.1f}% < 50%, 杠杆适中")
        else:
            advice["key_points"].append(f"资产负债率 {analysis.debt_ratio:.1f}% > 50%, 注意债务风险")

        # 建议
        if analysis.signal in ("强烈买入", "买入"):
            advice["suggestion"] = f"安全边际 {analysis.margin_of_safety:.1f}%, 价值投资机会"
        elif analysis.signal == "中性":
            advice["suggestion"] = "估值合理，观望"
        else:
            advice["suggestion"] = f"溢价明显 {abs(analysis.margin_of_safety):.1f}%, 谨慎"

        return advice


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_lynch.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 彼得林奇分析 Agent
# Peter Lynch Analysis Agent
# 分析：成长性、GARP、负债率、自由现金流、机构持仓
# """


@dataclass
class LynchAnalysis:
    """彼得林奇分析结果"""
    # 成长性
    revenue_growth: float = 0    # 营收增长率
    eps_growth: float = 0        # EPS增长率
    cagr: float = 0              # 复合增长率

    # GARP
    pe: float = 0                # 市盈率
    peg: float = 0               # PEG值

    # 基本面
    debt_ratio: float = 0        # 负债率
    operating_margin: float = 0  # 营业利润率
    fcf_quality: float = 0       # 自由现金流质量

    # 机构持仓
    institutional_holding: float = 0  # 机构持仓比例

    # 综合评分
    lynch_score: float = 0       # 林奇综合评分
    signal: str = "中性"         # 信号


class LynchAnalyzer:
    """
    彼得林奇成长股投资分析

    核心原则：
    1. 成长性：营收增长、EPS增长、CAGR
    2. GARP：PEG < 1 为优质，< 2 可接受
    3. 基本面：负债率低、营业利润率高、自由现金流为正
    4. 机构持仓：机构大量持有是积极信号
    """

    def analyze(
        self,
        revenue_history: List[float] = None,  # 营收历史
        eps_history: List[float] = None,      # EPS历史
        years: int = 5,
        pe: float = 0,                        # 市盈率
        price: float = 0,                     # 股价
        bvps: float = 0,                      # 每股净资产
        total_debt: float = 0,                # 总负债
        total_assets: float = 0,              # 总资产
        operating_margin: float = 0,          # 营业利润率
        fcf: float = 0,                       # 自由现金流
        shares_outstanding: float = 0,        # 流通股
        institutional_holding: float = 0,     # 机构持仓比例
    ) -> LynchAnalysis:
        """
        执行彼得林奇风格分析
        """
        revenue_history = revenue_history or []
        eps_history = eps_history or []

        # 1. 成长性 (30%)
        growth_score = 0

        # 营收增长
        if len(revenue_history) >= 2:
            rev_start = revenue_history[0]
            rev_end = revenue_history[-1]
            if rev_start > 0:
                revenue_growth = (rev_end / rev_start - 1) / (len(revenue_history) - 1) * 100
            else:
                revenue_growth = 0
        else:
            revenue_growth = 0

        # EPS增长
        if len(eps_history) >= 2:
            eps_start = eps_history[0]
            eps_end = eps_history[-1]
            if eps_start > 0:
                eps_growth = (eps_end / eps_start - 1) / (len(eps_history) - 1) * 100
            else:
                eps_growth = 0
        else:
            eps_growth = 0

        # 复合增长率
        if len(revenue_history) >= 3 and revenue_history[0] > 0:
            years_count = len(revenue_history) - 1
            cagr = ((revenue_history[-1] / revenue_history[0]) ** (1/years_count) - 1) * 100
        else:
            cagr = 0

        # 成长评分
        if revenue_growth > 20:
            growth_score += 10
        elif revenue_growth > 10:
            growth_score += 5
        elif revenue_growth > 0:
            growth_score += 2

        if eps_growth > 20:
            growth_score += 10
        elif eps_growth > 10:
            growth_score += 5
        elif eps_growth > 0:
            growth_score += 2

        if cagr > 15:
            growth_score += 10
        elif cagr > 10:
            growth_score += 5

        # 2. GARP (25%)
        garp_score = 0
        if eps_growth != 0 and pe > 0:
            peg = pe / max(eps_growth, 0.1)
            if peg < 1:
                garp_score = 25
            elif peg < 1.5:
                garp_score = 20
            elif peg < 2:
                garp_score = 15
            elif peg < 3:
                garp_score = 5

        # 3. 基本面 (20%)
        fundamental_score = 0

        # 负债率
        if total_assets > 0:
            debt_ratio = total_debt / total_assets
            if debt_ratio < 0.3:
                fundamental_score += 8
            elif debt_ratio < 0.5:
                fundamental_score += 4

        # 营业利润率
        if operating_margin > 20:
            fundamental_score += 8
        elif operating_margin > 10:
            fundamental_score += 4

        # 自由现金流
        if fcf > 0:
            fundamental_score += 4
        else:
            fundamental_score -= 5

        # 4. 机构持仓 (15%)
        institution_score = 0
        if institutional_holding > 70:
            institution_score = 15
        elif institutional_holding > 50:
            institution_score = 10
        elif institutional_holding > 30:
            institution_score = 5

        # 5. 情绪 (10%)
        sentiment_score = 0

        # 6. 综合评分
        lynch_score = (
            growth_score * 0.30 +
            garp_score * 0.25 +
            max(0, fundamental_score) * 0.20 +
            institution_score * 0.15 +
            sentiment_score * 0.10
        )
        lynch_score = max(-100, min(100, lynch_score))

        # 7. 信号（v5.0 修复：原代码传 pe 而非 peg，导致 PEG 判断失效）
        peg = pe / max(eps_growth, 0.1) if eps_growth > 0 and pe > 0 else 0
        signal = self._get_signal(lynch_score, pe, peg, cagr)

        return LynchAnalysis(
            revenue_growth=round(revenue_growth, 1),
            eps_growth=round(eps_growth, 1),
            cagr=round(cagr, 1),
            pe=round(pe, 2) if pe > 0 else 0,
            peg=round(pe / max(eps_growth, 0.1), 2) if eps_growth > 0 and pe > 0 else 0,
            debt_ratio=round(debt_ratio * 100, 1) if total_assets > 0 else 0,
            operating_margin=round(operating_margin, 2) if operating_margin > 0 else 0,
            fcf_quality=round(fcf / max(1, price * shares_outstanding) * 100, 2) if fcf > 0 else 0,
            institutional_holding=round(institutional_holding, 1),
            lynch_score=round(lynch_score, 1),
            signal=signal
        )

    @staticmethod
    def _get_signal(score: float, pe: float, peg: float, cagr: float) -> str:
        """生成信号"""
        if score > 60 and peg < 1 and cagr > 10:
            return "强烈买入"
        elif score > 30 and peg < 1.5:
            return "买入"
        elif score < -60 or (pe > 50 and peg > 3):
            return "强烈卖出"
        elif score < -30 or pe > 80:
            return "卖出"
        else:
            return "中性"

    def get_investment_advice(self, analysis: LynchAnalysis) -> Dict:
        """获取林奇风格投资建议"""
        advice = {
            "action": analysis.signal,
            "growth_score": analysis.lynch_score,
            "key_metrics": {}
        }

        advice["key_metrics"] = {
            "revenue_growth": f"{analysis.revenue_growth:.1f}%",
            "eps_growth": f"{analysis.eps_growth:.1f}%",
            "cagr": f"{analysis.cagr:.1f}%",
            "peg": f"{analysis.peg:.2f}" if analysis.peg > 0 else "N/A",
            "debt_ratio": f"{analysis.debt_ratio:.1f}%"
        }

        if analysis.signal == "强烈买入":
            advice["suggestion"] = f"成长性优异(CAGR {analysis.cagr:.1f}%), PEG {analysis.peg:.2f} < 1, 强烈买入"
        elif analysis.signal == "买入":
            advice["suggestion"] = f"成长性良好，PEG {analysis.peg:.2f} < 1.5, 可买入"
        elif analysis.signal == "中性":
            advice["suggestion"] = "成长性一般，观望"
        else:
            advice["suggestion"] = f"估值过高(PE {analysis.pe:.0f}), 谨慎"

        return advice


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_technical.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 技术分析师 Agent
# Technical Analyst Agent
# 均线系统/ADX/Hurst指数/均线排列综合分析
# """

from typing import Dict, List, Tuple, Optional


@dataclass
class TechnicalAgentResult:
    """技术分析师结果"""
    # 趋势
    trend: str = "震荡"  # 上升/下降/震荡
    trend_strength: float = 0  # 趋势强度 0-100

    # 均线系统
    ma_status: str = "混乱"  # 多头/空头/混乱
    ema_alignment: str = "混乱"

    # 动能指标
    adx: float = 0  # 趋势强度
    rsi: float = 50  # RSI
    momentum: float = 0  # 动能

    # Hurst指数
    hurst: float = 0.5  # <0.5均值回归, >0.5趋势

    # 综合评分
    tech_score: float = 0  # -100 ~ +100
    signal: str = "中性"


class TechnicalAgent:
    """
    技术分析师

    分析维度：
    1. 趋势跟踪 (25%): EMA排列、ADX趋势强度
    2. 均值回归 (20%): Z-score、布林带
    3. 动量 (25%): RSI、动量指标
    4. 波动率 (15%): ATR、波动率Z-score
    5. 统计套利 (15%): Hurst指数、偏度峰度
    """

    def analyze(
        self,
        prices: List[float],
        highs: List[float] = None,
        lows: List[float] = None,
        volumes: List[float] = None,
        lookback: int = 120
    ) -> TechnicalAgentResult:
        """
        执行技术分析

        Args:
            prices: 价格序列
            highs: 最高价序列
            lows: 最低价序列
            volumes: 成交量序列
            lookback: 回溯期

        Returns:
            TechnicalAgentResult
        """
        if len(prices) < 20:
            return TechnicalAgentResult()

        # 使用最近lookback个数据
        if len(prices) > lookback:
            prices = prices[-lookback:]
        if highs and len(highs) > lookback:
            highs = highs[-lookback:]
        if lows and len(lows) > lookback:
            lows = lows[-lookback:]

        if not highs:
            highs = prices
        if not lows:
            lows = prices

        # 1. 趋势分析 (25%)
        trend_score, trend_strength = self._analyze_trend(prices, highs, lows)

        # 2. 均值回归 (20%)
        reversion_score = self._analyze_mean_reversion(prices)

        # 3. 动量 (25%)
        momentum_score, rsi = self._analyze_momentum(prices)

        # 4. 波动率 (15%)
        volatility_score = self._analyze_volatility(prices, highs, lows)

        # 5. 统计套利 (15%)
        statistical_score, hurst = self._analyze_statistical(prices)

        # 综合评分
        total_score = (
            trend_score * 0.25 +
            reversion_score * 0.20 +
            momentum_score * 0.25 +
            volatility_score * 0.15 +
            statistical_score * 0.15
        )

        # 确定趋势
        if trend_strength > 70 and trend_score > 20:
            trend = "上升"
        elif trend_strength < 30 and trend_score < -20:
            trend = "下降"
        else:
            trend = "震荡"

        # 均线状态
        ma_status = self._check_ma_status(prices)

        return TechnicalAgentResult(
            trend=trend,
            trend_strength=round(trend_strength, 1),
            ma_status=ma_status,
            adx=round(self._calc_adx(prices, highs, lows), 1),
            rsi=round(rsi, 1),
            momentum=round(momentum_score, 1),
            hurst=round(hurst, 2),
            tech_score=round(total_score, 1),
            signal=self._get_signal(total_score)
        )

    def _analyze_trend(self, prices: List[float], highs: List[float], lows: List[float]) -> Tuple[float, float]:
        """趋势分析"""
        # EMA分析
        ema8 = self._calc_ema(prices, 8)
        ema21 = self._calc_ema(prices, 21)
        ema55 = self._calc_ema(prices, 55)

        score = 0
        if ema8 > ema21 > ema55:
            score = 30
        elif ema8 < ema21 < ema55:
            score = -30
        elif ema8 > ema21:
            score = 15
        elif ema8 < ema21:
            score = -15

        # ADX分析
        adx = self._calc_adx(prices, highs, lows)
        if adx > 25:
            score = score * 1.2 if score > 0 else score * 0.8
        elif adx < 15:
            score = score * 0.8

        # 趋势强度
        if ema8 > ema55:
            strength = min(100, (ema8 / ema55 - 1) * 500 + 50)
        else:
            strength = max(0, 100 - (ema55 / ema8 - 1) * 500)

        return score, strength

    def _analyze_mean_reversion(self, prices: List[float]) -> float:
        """均值回归分析"""
        if len(prices) < 20:
            return 0

        recent = prices[-20:]
        mean = sum(recent) / len(recent)
        variance = sum((p - mean) ** 2 for p in recent) / len(recent)
        std = variance ** 0.5

        if std == 0:
            return 0

        z_score = (prices[-1] - mean) / std

        # Z-score < -2 超卖, > 2 超买
        if z_score < -2:
            return 20  # 买入信号
        elif z_score > 2:
            return -20  # 卖出信号
        elif z_score < -1:
            return 10
        elif z_score > 1:
            return -10
        else:
            return 0

    def _analyze_momentum(self, prices: List[float]) -> Tuple[float, float]:
        """动量分析"""
        if len(prices) < 14:
            return 0, 50

        # RSI
        rsi = self._calc_rsi(prices, 14)

        # 动量
        if len(prices) >= 20:
            momentum_1m = (prices[-1] / prices[-20] - 1) * 100
        else:
            momentum_1m = 0

        if len(prices) >= 60:
            momentum_3m = (prices[-1] / prices[-60] - 1) * 100
        else:
            momentum_3m = momentum_1m

        # 综合动量评分
        momentum = momentum_1m * 0.6 + momentum_3m * 0.4

        score = 0
        if rsi < 30:
            score += 15
        elif rsi > 70:
            score -= 15
        else:
            score += (rsi - 50) * 0.3

        if momentum > 10:
            score += 10
        elif momentum > 5:
            score += 5
        elif momentum < -10:
            score -= 10
        elif momentum < -5:
            score -= 5

        return score, rsi

    def _analyze_volatility(self, prices: List[float], highs: List[float], lows: List[float]) -> float:
        """波动率分析"""
        if len(prices) < 14:
            return 0

        # ATR
        atr = self._calc_atr(prices, highs, lows, 14)
        current_price = prices[-1]

        if current_price > 0:
            atr_ratio = atr / current_price * 100
        else:
            atr_ratio = 0

        # ATR比率评分
        if atr_ratio < 2:
            return 10  # 低波动，可能突破
        elif atr_ratio > 5:
            return -10  # 高波动
        else:
            return 0

    def _analyze_statistical(self, prices: List[float]) -> Tuple[float, float]:
        """统计套利分析 - Hurst指数"""
        if len(prices) < 50:
            return 0, 0.5

        # 计算收益率
        returns = [prices[i] / prices[i-1] - 1 for i in range(1, len(prices))]

        # Hurst指数
        hurst = self._calc_hurst(returns)

        score = 0
        if hurst > 0.6:
            score = 15  # 趋势延续
        elif hurst < 0.4:
            score = -15  # 均值回归
        else:
            score = 0

        return score, hurst

    def _calc_ema(self, prices: List[float], period: int) -> float:
        """计算EMA"""
        if len(prices) < period:
            return prices[-1] if prices else 0
        k = 2.0 / (period + 1)
        ema = sum(prices[:period]) / period
        for v in prices[period:]:
            ema = v * k + ema * (1 - k)
        return ema

    def _calc_rsi(self, prices: List[float], period: int = 14) -> float:
        """计算RSI"""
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

    def _calc_adx(self, prices: List[float], highs: List[float], lows: List[float], period: int = 14) -> float:
        """计算ADX"""
        if len(prices) < period + 1:
            return 0

        tr_list = []
        plus_dm_list = []
        minus_dm_list = []

        for i in range(1, len(prices)):
            high = highs[i] if i < len(highs) else prices[i]
            low = lows[i] if i < len(lows) else prices[i]
            prev_high = highs[i-1] if i-1 < len(highs) else prices[i-1]
            prev_low = lows[i-1] if i-1 < len(lows) else prices[i-1]
            prev_close = prices[i-1]

            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            tr_list.append(tr)

            plus_dm = max(high - prev_high, 0) if max(high - prev_high, 0) > max(prev_low - low, 0) else 0
            minus_dm = max(prev_low - low, 0) if max(prev_low - low, 0) > max(high - prev_high, 0) else 0

            plus_dm_list.append(plus_dm)
            minus_dm_list.append(minus_dm)

        if len(tr_list) < period:
            return 0

        # 计算ATR
        atr = sum(tr_list[-period:]) / period
        if atr == 0:
            return 0

        plus_di = sum(plus_dm_list[-period:]) / period / atr * 100
        minus_di = sum(minus_dm_list[-period:]) / period / atr * 100

        di_sum = plus_di + minus_di
        if di_sum == 0:
            return 0

        dx = abs(plus_di - minus_di) / di_sum * 100
        return dx

    def _calc_atr(self, prices: List[float], highs: List[float], lows: List[float], period: int = 14) -> float:
        """计算ATR"""
        if len(prices) < period + 1:
            return 0

        tr_list = []
        for i in range(1, len(prices)):
            high = highs[i] if i < len(highs) else prices[i]
            low = lows[i] if i < len(lows) else prices[i]
            prev_close = prices[i-1]

            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            tr_list.append(tr)

        if len(tr_list) < period:
            return 0

        return sum(tr_list[-period:]) / period

    def _calc_hurst(self, returns: List[float], min_n: int = 10) -> float:
        """计算Hurst指数"""
        if len(returns) < min_n * 2:
            return 0.5

        def range_over_std(n):
            if n > len(returns):
                return 1
            subseries = [returns[i:i+n] for i in range(0, len(returns), n)]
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

        for n_size in [5, 10, 20, min(50, len(returns)//2)]:
            if n_size <= len(returns) and n_size >= min_n:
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

    def _check_ma_status(self, prices: List[float]) -> str:
        """检查均线状态"""
        if len(prices) < 60:
            return "数据不足"

        ma5 = sum(prices[-5:]) / 5
        ma10 = sum(prices[-10:]) / 10
        ma20 = sum(prices[-20:]) / 20
        ma60 = sum(prices[-60:]) / 60

        if ma5 > ma10 > ma20 > ma60:
            return "多头排列"
        elif ma5 < ma10 < ma20 < ma60:
            return "空头排列"
        else:
            return "混乱"

    @staticmethod
    def _get_signal(score: float) -> str:
        """生成信号"""
        if score > 30:
            return "买入"
        elif score < -30:
            return "卖出"
        else:
            return "中性"

    def get_trading_advice(self, result: TechnicalAgentResult) -> Dict:
        """获取交易建议"""
        advice = {
            "signal": result.signal,
            "trend": result.trend,
            "key_indicators": {
                "adx": result.adx,
                "rsi": result.rsi,
                "ma_status": result.ma_status,
                "hurst": result.hurst
            }
        }

        if result.signal == "买入":
            advice["action"] = "技术面积极，可考虑买入"
            if result.hurst > 0.6:
                advice["action"] += "（趋势延续型，注意止损）"
        elif result.signal == "卖出":
            advice["action"] = "技术面走弱，建议减仓或观望"
        else:
            advice["action"] = "技术面中性，等待明确信号"

        return advice


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_sentiment.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 情绪分析师 Agent
# Sentiment Analyst Agent
# 新闻情感 + 资金流向 + 内幕交易 综合分析
# """


@dataclass
class SentimentResult:
    """情绪分析结果"""
    # 新闻情绪
    news_score: float = 0    # -100 ~ +100
    news_positive: int = 0   # 正面新闻数
    news_negative: int = 0   # 负面新闻数
    news_neutral: int = 0    # 中性新闻数

    # 资金流向
    money_flow_score: float = 0  # -100 ~ +100
    main_net_flow: float = 0     # 主力净流入(万)
    flow_direction: str = "中性"  # 流入/流出/中性

    # 内幕交易
    insider_score: float = 0  # -100 ~ +100

    # 综合情绪
    sentiment_score: float = 0  # -100 ~ +100
    sentiment_label: str = "中性"  # 利好/中性/利空
    confidence: float = 0.5


class SentimentAnalyzer:
    """
    情绪分析师

    双重信号源：
    1. 内幕交易 (30%): 大股东增减持、高管买卖
    2. 新闻情绪 (70%): 正面/负面关键词匹配

    评分体系：
    - 强烈利好: > 60
    - 利好: 30 ~ 60
    - 中性: -30 ~ 30
    - 利空: -60 ~ -30
    - 强烈利空: < -60
    """

    # 正面关键词
    POSITIVE_KEYWORDS = [
        "涨停", "大涨", "暴涨", "净流入", "业绩预增", "政策利好",
        "回购", "增持", "上调评级", "突破", "创新高", "国产替代",
        "中标", "订单", "合作", "扩张", "分拆上市", "转型成功",
        "超预期", "大幅增长", "行业龙头", "技术突破", "产能扩张"
    ]

    # 负面关键词
    NEGATIVE_KEYWORDS = [
        "跌停", "大跌", "暴跌", "净流出", "业绩下滑", "被调查",
        "被处罚", "减持", "下调评级", "产能过剩", "黑天鹅",
        "诉讼", "亏损", "债务危机", "流动性紧张", "商誉减值",
        "业绩变脸", "大幅减少", "库存积压", "竞争加剧", "政策利空"
    ]

    # 强信号词（权重加倍）
    STRONG_POSITIVE = ["涨停", "大涨", "业绩预增", "回购", "增持", "突破"]
    STRONG_NEGATIVE = ["跌停", "大跌", "被调查", "被处罚", "债务危机"]

    def analyze(
        self,
        news_list: List[Dict] = None,  # 新闻列表 [{"title": "", "content": "", "sentiment": 0}]
        main_net_flow: float = 0,      # 主力净流入(万)
        mkt_cap: float = 0,            # 市值(万)
        change_pct: float = 0,         # 当日涨跌幅%
        insider_buys: int = 0,         # 内幕买入次数
        insider_sells: int = 0,        # 内幕卖出次数
        short_interest: float = 0,     # 做空比例
    ) -> SentimentResult:
        """
        执行情绪分析

        Args:
            news_list: 新闻列表
            main_net_flow: 主力净流入(万)
            mkt_cap: 市值(万)
            change_pct: 当日涨跌幅%
            insider_buys: 内幕买入次数
            insider_sells: 内幕卖出次数
            short_interest: 做空比例

        Returns:
            SentimentResult
        """
        news_list = news_list or []

        # 1. 新闻情绪分析 (70%)
        news_score, positive_count, negative_count, neutral_count = self._analyze_news(news_list)

        # 2. 资金流向分析 (权重取决于规模)
        flow_ratio = main_net_flow / mkt_cap * 100 if mkt_cap > 0 else 0
        money_flow_score = self._calc_money_flow_score(main_net_flow, mkt_cap, change_pct)

        # 3. 内幕交易分析 (30%)
        insider_score = self._calc_insider_score(insider_buys, insider_sells)

        # 综合情绪评分
        # 新闻 70% + 资金 20% + 内幕 10%
        sentiment_score = (
            news_score * 0.70 +
            money_flow_score * 0.20 +
            insider_score * 0.10
        )

        # 置信度
        total_news = positive_count + negative_count + neutral_count
        confidence = min(0.95, 0.3 + total_news * 0.1)

        # 情绪标签
        sentiment_label = self._get_sentiment_label(sentiment_score)

        # 资金流向方向
        if flow_ratio > 0.5:
            flow_direction = "大幅流入"
        elif flow_ratio > 0.1:
            flow_direction = "流入"
        elif flow_ratio < -0.5:
            flow_direction = "大幅流出"
        elif flow_ratio < -0.1:
            flow_direction = "流出"
        else:
            flow_direction = "中性"

        return SentimentResult(
            news_score=round(news_score, 1),
            news_positive=positive_count,
            news_negative=negative_count,
            news_neutral=neutral_count,
            money_flow_score=round(money_flow_score, 1),
            main_net_flow=round(main_net_flow, 1),
            flow_direction=flow_direction,
            insider_score=round(insider_score, 1),
            sentiment_score=round(sentiment_score, 1),
            sentiment_label=sentiment_label,
            confidence=round(confidence, 2)
        )

    def _analyze_news(self, news_list: List[Dict]) -> Tuple[float, int, int, int]:
        """分析新闻情绪"""
        if not news_list:
            return 0, 0, 0, 0

        positive_count = 0
        negative_count = 0
        neutral_count = 0

        for news in news_list:
            title = news.get("title", "")
            content = news.get("content", "")
            text = title + " " + content

            score = self._calc_text_sentiment(text)

            if score > 0.5:
                positive_count += 1
            elif score < -0.5:
                negative_count += 1
            else:
                neutral_count += 1

        # 计算新闻情绪得分
        total = len(news_list)
        if total == 0:
            return 0, 0, 0, 0

        net_score = positive_count - negative_count

        # 归一化到 -100 ~ +100
        news_score = (net_score / total) * 100

        return news_score, positive_count, negative_count, neutral_count

    def _calc_text_sentiment(self, text: str) -> float:
        """计算文本情感分数"""
        if not text:
            return 0

        text_lower = text.lower()
        score = 0

        # 检查强信号词
        for kw in self.STRONG_POSITIVE:
            if kw in text:
                score += 2

        for kw in self.STRONG_NEGATIVE:
            if kw in text:
                score -= 2

        # 检查普通关键词
        for kw in self.POSITIVE_KEYWORDS:
            if kw in text:
                score += 1

        for kw in self.NEGATIVE_KEYWORDS:
            if kw in text:
                score -= 1

        # 归一化
        return max(-3, min(3, score))

    def _calc_money_flow_score(
        self,
        main_net_flow: float,
        mkt_cap: float,
        change_pct: float
    ) -> float:
        """计算资金流向评分"""
        # 净流入/市值比率
        flow_ratio = main_net_flow / mkt_cap * 100 if mkt_cap > 0 else 0

        score = 0

        # 资金比率评分
        if flow_ratio > 1:
            score += 40
        elif flow_ratio > 0.5:
            score += 30
        elif flow_ratio > 0.1:
            score += 20
        elif flow_ratio > 0:
            score += 10
        elif flow_ratio < -1:
            score -= 40
        elif flow_ratio < -0.5:
            score -= 30
        elif flow_ratio < -0.1:
            score -= 20
        else:
            score -= 10

        # 涨跌幅辅助判断
        if change_pct > 5:
            score += 20
        elif change_pct > 2:
            score += 10
        elif change_pct < -5:
            score -= 20
        elif change_pct < -2:
            score -= 10

        return max(-100, min(100, score))

    def _calc_insider_score(self, buys: int, sells: int) -> float:
        """计算内幕交易评分"""
        total = buys + sells
        if total == 0:
            return 0

        buy_ratio = buys / total

        # 买入多于卖出
        if buy_ratio > 0.7:
            return 30
        elif buy_ratio > 0.6:
            return 20
        elif buy_ratio > 0.5:
            return 10
        elif buy_ratio < 0.3:
            return -30
        elif buy_ratio < 0.4:
            return -20
        else:
            return 0

    def _get_sentiment_label(self, score: float) -> str:
        """获取情绪标签"""
        if score > 60:
            return "强烈利好"
        elif score > 30:
            return "利好"
        elif score > -30:
            return "中性"
        elif score > -60:
            return "利空"
        else:
            return "强烈利空"

    def get_sentiment_advice(self, result: SentimentResult) -> Dict:
        """获取情绪分析建议"""
        advice = {
            "sentiment_label": result.sentiment_label,
            "sentiment_score": result.sentiment_score,
            "confidence": result.confidence,
            "key_factors": []
        }

        # 新闻因素
        if result.news_positive > result.news_negative:
            advice["key_factors"].append(f"正面新闻多({result.news_positive} vs {result.news_negative})")
        elif result.news_negative > result.news_positive:
            advice["key_factors"].append(f"负面新闻多({result.news_negative} vs {result.news_positive})")

        # 资金因素
        if result.main_net_flow > 0:
            advice["key_factors"].append(f"主力净流入{result.main_net_flow:.0f}万")
        else:
            advice["key_factors"].append(f"主力净流出{abs(result.main_net_flow):.0f}万")

        # 建议
        if result.sentiment_label in ("强烈利好", "利好"):
            advice["suggestion"] = "情绪面支持上涨，可关注"
        elif result.sentiment_label == "中性":
            advice["suggestion"] = "情绪面中性，等待更多信号"
        else:
            advice["suggestion"] = "情绪面偏空，谨慎操作"

        return advice


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_soros.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 索罗斯分析 Agent (v9.5)
# George Soros Analysis Agent — 反身性（Reflexivity）与盛衰周期
# 分析：动量自我强化 / 盛衰阶段定位 / 趋势反转风险
# """

from typing import List


class SorosAnalyzer:
    """
    索罗斯反身性交易分析

    核心原则：
    1. 反身性：价格上涨强化乐观预期，预期再推动价格 → 自我强化循环
    2. 盛衰周期：启动→自我强化→考验期→黄昏→崩溃，趋势后段风险陡增
    3. 可错性：认知永远有偏差，极端动量 + 波动放大 = 反转信号
    """

    MASTER = "soros"
    NAME_CN = "索罗斯"
    STYLE = "反身性趋势交易：顺势而为，在自我强化循环的黄昏前离场"

    def analyze(self, inp: MasterInput) -> MasterResult:
        """执行索罗斯风格分析（需要行情序列，缺省时诚实降级）"""
        if not inp.has_prices:
            return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                                0.0, "数据不足", 0.0,
                                ["缺少历史行情，无法判断反身性趋势阶段"])

        pts: List[str] = []
        blend = inp.momentum_blend()

        # 1) 动量方向分（-60 ~ +60）：加权动量映射
        mom_score = _clamp(blend * 3.0, -60, 60)

        # 2) 自我强化判定：短中期同向且短期加速 → 强化循环成立
        reinforcing = (inp.ret_20 > 0 and inp.ret_60 > 0
                       and inp.ret_20 * 2.5 > inp.ret_60)
        weakening = (inp.ret_60 > 0 and inp.ret_20 < 0)
        if reinforcing:
            mom_score += 15
            pts.append(f"短期涨幅 {inp.ret_20:+.1f}% 加速，反身性自我强化成立")
        elif weakening:
            mom_score -= 20
            pts.append(f"60日涨幅 {inp.ret_60:+.1f}% 但20日转跌，强化循环疑似断裂")

        # 3) 盛衰阶段定位
        stage = self._locate_stage(inp)
        pts.append(f"盛衰周期定位：{stage['label']}")
        mom_score += stage["adj"]

        # 4) 反转风险：极端动量 + 高波动 → 黄昏惩罚
        if inp.pos_52w > 0.9 and inp.ann_vol > 45 and inp.ret_20 > 15:
            mom_score -= 25
            pts.append(f"52周高位({inp.pos_52w:.0%})叠加年化波动 {inp.ann_vol:.0f}%，警惕盛极而衰")
        if inp.pos_52w < 0.1 and inp.ret_20 < -10:
            mom_score -= 10
            pts.append("低位阴跌未见底，反身性向下循环未结束")

        score = _clamp(mom_score, -100, 100)
        conf = 0.6 if inp.pe > 0 else 0.5  # 纯行情驱动，置信上限受限
        if not pts:
            pts.append(f"动量混合 {blend:+.1f}%，趋势中性")
        return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                            round(score, 1), score_to_signal(score, conf),
                            conf, pts)

    @staticmethod
    def _locate_stage(inp: MasterInput) -> dict:
        """盛衰五阶段粗定位 → (标签, 评分修正)"""
        if inp.ret_60 > 15 and inp.pos_52w > 0.85:
            if inp.ann_vol > 40:
                return {"label": "黄昏期（高位高波动，趋势可能衰竭）", "adj": -15}
            return {"label": "自我强化后期（趋势强但需防考验期）", "adj": -5}
        if inp.ret_60 > 5 and inp.ret_20 > 0:
            return {"label": "自我强化期（顺势持有）", "adj": 10}
        if inp.ret_60 < -15 and inp.pos_52w < 0.2:
            return {"label": "崩溃后低位（等待新循环启动信号）", "adj": 0}
        if inp.ret_60 < -5 and inp.ret_20 < 0:
            return {"label": "向下强化期（规避）", "adj": -10}
        return {"label": "启动/考验期（方向未明，小仓试探）", "adj": 0}


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_fisher.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 费雪分析 Agent (v9.5)
# Philip Fisher Analysis Agent — 成长股投资（《怎样选择成长股》十五要点量化简版）
# 分析：营收成长 / 盈利质量 / 成长持续性 / 估值容忍度（PEG 思想）
# """


class FisherAnalyzer:
    """
    费雪成长股分析（十五要点 → 可量化维度简版）

    核心原则：
    1. 成长潜力：营收持续增长，市场空间足够大
    2. 盈利质量：利润率高于同行且能维持（护城河的代理指标）
    3. 持续性：长期趋势向上 + 波动可控，说明成长不是一次性脉冲
    4. 估值容忍：愿意为确定性成长付溢价，但 PEG 仍要合理
    """

    MASTER = "fisher"
    NAME_CN = "费雪"
    STYLE = "成长股投资：寻找营收与利润可持续增长的公司，愿意为确定性付溢价"

    def analyze(self, inp: MasterInput) -> MasterResult:
        """执行费雪风格分析（依赖基本面，缺失时降低置信度）"""
        pts: List[str] = []
        score = 0.0
        parts = 0  # 参与评分的维度数（用于归一化）

        # 1) 营收成长（-30 ~ +30）
        if inp.revenue_growth != 0 or inp.has_fundamentals:
            g = inp.revenue_growth
            parts += 1
            if g >= 30:
                score += 30
                pts.append(f"营收增速 {g:+.1f}% ≥ 30%，高速成长")
            elif g >= 10:
                score += 18
                pts.append(f"营收增速 {g:+.1f}%，稳健成长")
            elif g > 0:
                score += 6
                pts.append(f"营收增速 {g:+.1f}%，成长偏慢")
            else:
                score -= 20
                pts.append(f"营收负增长 {g:+.1f}%，不符合成长股标准")

        # 2) 盈利质量（-20 ~ +20）：净利率 + ROE
        if inp.net_margin != 0 or inp.roe != 0:
            parts += 1
            q = 0.0
            if inp.net_margin >= 20:
                q += 10
                pts.append(f"净利率 {inp.net_margin:.1f}%，盈利能力突出")
            elif inp.net_margin >= 10:
                q += 6
            elif inp.net_margin < 0:
                q -= 12
                pts.append(f"净利率 {inp.net_margin:.1f}%，仍在亏损")
            if inp.roe >= 15:
                q += 10
                pts.append(f"ROE {inp.roe:.1f}% ≥ 15%，资本回报优秀")
            elif inp.roe >= 8:
                q += 5
            score += _clamp(q, -20, 20)

        # 3) 成长持续性代理（-20 ~ +20）：长期趋势 + 波动
        if inp.has_prices:
            parts += 1
            s = 0.0
            if inp.ret_250 > 20:
                s += 12
                pts.append(f"近一年涨幅 {inp.ret_250:+.1f}%，市场验证成长逻辑")
            elif inp.ret_250 > 0:
                s += 6
            elif inp.ret_250 < -30:
                s -= 15
                pts.append(f"近一年跌幅 {inp.ret_250:+.1f}%，成长逻辑遭市场质疑")
            if 0 < inp.ann_vol <= 35:
                s += 8
            elif inp.ann_vol > 60:
                s -= 8
                pts.append(f"年化波动 {inp.ann_vol:.0f}% 过高，成长稳定性存疑")
            score += _clamp(s, -20, 20)

        # 4) 估值容忍（-20 ~ +20）：PEG 思想（PE 相对增速）
        if inp.pe > 0 and inp.revenue_growth > 5:
            parts += 1
            peg = inp.pe / inp.revenue_growth
            if peg <= 1.0:
                score += 20
                pts.append(f"PEG≈{peg:.2f} ≤ 1，成长未被充分定价")
            elif peg <= 2.0:
                score += 8
            elif peg <= 3.5:
                score -= 5
            else:
                score -= 18
                pts.append(f"PEG≈{peg:.1f}，估值已透支成长")
        elif inp.pe > 0 and inp.revenue_growth <= 0:
            parts += 1
            if inp.pe > 40:
                score -= 15
                pts.append(f"负增长叠加 PE {inp.pe:.1f}，估值风险大")

        if parts == 0:
            return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                                0.0, "数据不足", 0.0,
                                ["缺少基本面数据（营收增速/净利率/ROE），无法评估成长性"])

        # 归一化到 -100~100（按满分 70/维度均值折算）
        score = _clamp(score / max(parts, 1) / 30 * 100 * 0.9, -100, 100)
        conf = min(0.5 + parts * 0.125, 1.0) * inp.data_completeness() + 0.2
        conf = _clamp(conf, 0.3, 0.95)
        return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                            round(score, 1), score_to_signal(score, conf),
                            round(conf, 2), pts)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_dalio.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 达利欧分析 Agent (v9.5)
# Ray Dalio Analysis Agent — 经济机器视角（增长×风险四象限 + 债务周期风险）
# 分析：宏观象限定位 / 风险预算视角 / 分散化建议
# """


class DalioAnalyzer:
    """
    达利欧"经济机器"视角分析

    核心原则：
    1. 以增长（长期动量代理）× 风险（波动率代理）划分四象限
    2. 债务周期风险：深度回撤代表去杠杆压力，需降低风险敞口
    3. 圣杯：分散化而非单点押注 —— 单标的评分保守，强调组合视角
    """

    MASTER = "dalio"
    NAME_CN = "达利欧"
    STYLE = "宏观机器视角：增长×风险四象限定位，强调分散与风险预算"

    def analyze(self, inp: MasterInput) -> MasterResult:
        """执行达利欧风格分析（宏观视角对单标的评分保守，上限 ±60）"""
        if not inp.has_prices:
            return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                                0.0, "数据不足", 0.0,
                                ["缺少历史行情，无法推断增长/风险象限"])

        pts: List[str] = []
        growth = inp.ret_250  # 增长代理：近一年收益
        risk = inp.ann_vol    # 风险代理：年化波动

        # 1) 四象限定位
        if growth > 5 and risk <= 35:
            quad, adj = "金发女孩（增长上行+风险可控）", 35
        elif growth > 5 and risk > 35:
            quad, adj = "过热/高波动（增长伴随高风险）", 10
        elif growth <= -10 and risk > 35:
            quad, adj = "衰退去杠杆（增长下行+风险高企）", -40
        elif growth <= -10:
            quad, adj = "通缩压力（增长低迷，等待政策对冲）", -25
        else:
            quad, adj = "转折观察区（方向未定）", 0
        pts.append(f"象限定位：{quad}（年增长 {growth:+.1f}% / 波动 {risk:.0f}%）")

        # 2) 债务周期/去杠杆风险：近一年最大回撤
        if inp.max_dd_250 < -40:
            adj -= 20
            pts.append(f"近一年最大回撤 {inp.max_dd_250:.0f}%，存在去杠杆式下跌痕迹")
        elif inp.max_dd_250 < -25:
            adj -= 10
            pts.append(f"近一年最大回撤 {inp.max_dd_250:.0f}%，风险预算应收紧")

        # 3) 波动率目标仓位思想：高波动 → 建议降低单标的权重
        if risk > 50:
            adj -= 10
            pts.append("波动率超出常规预算，按波动率目标法应降低仓位权重")
        elif 0 < risk <= 20 and growth > 0:
            adj += 10
            pts.append("低波动上行，符合风险预算内的优质敞口")

        # 4) 圣杯提示（固定原则输出）
        pts.append("达利欧原则：单标的不构成组合，分散 10~15 个低相关资产才能显著降低风险")

        score = _clamp(adj, -60, 60)
        conf = 0.55 if inp.pe <= 0 else 0.65  # 宏观代理指标置信有限
        return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                            round(score, 1), score_to_signal(score, conf),
                            round(conf, 2), pts)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_marks.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 霍华德·马克斯分析 Agent (v9.5)
# Howard Marks Analysis Agent — 周期定位与风险温度计（《周期》《投资最重要的事》）
# 分析：风险温度 0~100 / 钟摆位置 / 第二层次思维提示
# """


class MarksAnalyzer:
    """
    马克斯周期与风险分析

    核心原则：
    1. 钟摆理论：市场情绪永远在贪婪与恐惧之间摆动，极少停在中间
    2. 风险温度：高位+高动量+估值扩张 = 高温（风险大于机会）
    3. 第二层次思维：高温时众人看多恰是风险，低温时众人恐慌恰是机会
    """

    MASTER = "marks"
    NAME_CN = "马克斯"
    STYLE = "周期与风险温度：在别人贪婪时测量风险，在别人恐惧时发现机会"

    def analyze(self, inp: MasterInput) -> MasterResult:
        """执行马克斯风格分析（逆向视角：温度越高评分越低）"""
        if not inp.has_prices and inp.pe <= 0:
            return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                                0.0, "数据不足", 0.0,
                                ["缺少行情与估值数据，无法测量风险温度"])

        pts: List[str] = []
        temp = 50.0  # 风险温度 0(极度恐惧) ~ 100(极度贪婪)

        # 1) 位置分量（±20）：52 周区间位置
        if inp.has_prices:
            temp += (inp.pos_52w - 0.5) * 40
            if inp.pos_52w > 0.9:
                pts.append(f"价格处于 52 周区间 {inp.pos_52w:.0%} 高位，贪婪迹象")
            elif inp.pos_52w < 0.15:
                pts.append(f"价格处于 52 周区间 {inp.pos_52w:.0%} 低位，恐慌迹象")

        # 2) 动量分量（±15）：极端动量推高温度
        if inp.has_prices:
            blend = inp.momentum_blend()
            temp += _clamp(blend * 0.8, -15, 15)

        # 3) 估值分量（±15）：PE 高低（用经验带近似，非精确分位）
        if inp.pe > 0:
            if inp.pe >= 60:
                temp += 15
                pts.append(f"PE {inp.pe:.1f} 处于昂贵区域")
            elif inp.pe >= 35:
                temp += 8
            elif inp.pe <= 10:
                temp -= 15
                pts.append(f"PE {inp.pe:.1f} 处于廉价区域")
            elif inp.pe <= 18:
                temp -= 6
        if inp.dividend_yield >= 4:
            temp -= 8
            pts.append(f"股息率 {inp.dividend_yield:.1f}% 提供下行缓冲")

        temp = _clamp(temp, 0, 100)

        # 4) 钟摆位置标签
        if temp >= 75:
            zone = "贪婪区（钟摆摆向乐观极端）"
        elif temp >= 55:
            zone = "偏暖区（情绪温和偏乐观）"
        elif temp > 40:
            zone = "中性区（钟摆接近中心，罕见）"
        elif temp > 20:
            zone = "偏冷区（情绪温和偏悲观）"
        else:
            zone = "恐惧区（钟摆摆向悲观极端）"
        pts.append(f"钟摆位置：{zone}")

        # 5) 第二层次思维提示
        if temp >= 75:
            pts.append("第二层次思维：人人看好时，问问'还有谁没买入？'——风险大于机会")
        elif temp <= 25:
            pts.append("第二层次思维：人人恐慌时，问问'坏消息是否已充分定价？'——机会大于风险")

        # 逆向评分：温度 → 评分（高温低分、低温高分），幅度 ±70
        score = _clamp((50 - temp) * 1.4, -70, 70)
        conf = 0.55 + (0.1 if inp.pe > 0 else 0) + (0.1 if inp.has_prices else 0)
        return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                            round(score, 1), score_to_signal(score, conf),
                            round(_clamp(conf, 0.3, 0.9), 2),
                            [f"风险温度：{temp:.0f}/100"] + pts)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_greenblatt.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 格林布拉特分析 Agent (v9.5)
# Joel Greenblatt Analysis Agent — 神奇公式（Magic Formula）
# 分析：收益率因子（Earnings Yield ≈ 1/PE）× 资本回报因子（ROE/ROIC 代理）双因子排名评分
# """


class GreenblattAnalyzer:
    """
    格林布拉特神奇公式分析

    核心原则：
    1. 以合理价格买好公司：用两个因子同时打分
    2. 收益率因子：EBIT/EV 的近似 → 用 1/PE（盈利收益率）
    3. 资本回报因子：EBIT/净经营资产 的近似 → 用 ROE
    4. 单因子不可得时降权处理，不编造排名
    """

    MASTER = "greenblatt"
    NAME_CN = "格林布拉特"
    STYLE = "神奇公式：便宜（高盈利收益率）+ 优质（高资本回报）双因子打分"

    # 经验分带（横截面排名的单标的近似）
    PE_BANDS = [(10, 90), (15, 75), (20, 60), (30, 40), (45, 20)]  # pe≤阈值 → 分
    ROE_BANDS = [(25, 90), (15, 70), (8, 45), (0, 20)]            # roe≥阈值 → 分

    def analyze(self, inp: MasterInput) -> MasterResult:
        """执行神奇公式评分（至少需估值或资本回报其一）"""
        pts: List[str] = []
        ey_score = None  # 收益率因子分 0~100
        rc_score = None  # 资本回报因子分 0~100

        # 1) 收益率因子：盈利收益率 = 1/PE
        if inp.pe > 0:
            ey = 100 / inp.pe  # %
            ey_score = 10
            for pe_th, s in self.PE_BANDS:
                if inp.pe <= pe_th:
                    ey_score = s
                    break
            pts.append(f"盈利收益率 {ey:.1f}%（PE {inp.pe:.1f}），因子分 {ey_score}")

        # 2) 资本回报因子：ROE 代理
        if inp.roe != 0 or inp.has_fundamentals:
            rc_score = 5
            for roe_th, s in self.ROE_BANDS:
                if inp.roe >= roe_th:
                    rc_score = s
                    break
            if inp.roe < 0:
                rc_score = 0
                pts.append(f"ROE {inp.roe:.1f}% 为负，资本回报因子计零分")
            else:
                pts.append(f"ROE {inp.roe:.1f}%（资本回报代理），因子分 {rc_score}")

        if ey_score is None and rc_score is None:
            return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                                0.0, "数据不足", 0.0,
                                ["缺少 PE 与 ROE，无法计算神奇公式双因子"])

        # 3) 双因子合成（可得因子等权平均 → 映射到 -100~100）
        factors = [s for s in (ey_score, rc_score) if s is not None]
        combo = sum(factors) / len(factors)        # 0~100
        score = _clamp((combo - 50) * 2, -100, 100)
        if ey_score is not None and rc_score is not None:
            conf = 0.85
            pts.append("双因子齐备，按神奇公式等权合成")
        else:
            conf = 0.55
            pts.append("仅单因子可得，结果仅供参考（横截面排名需全市场数据）")

        return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                            round(score, 1), score_to_signal(score, conf),
                            conf, pts)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_livermore.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 利弗莫尔分析 Agent (v9.5)
# Jesse Livermore Analysis Agent — 趋势跟踪与关键点交易（《股票大作手回忆录》）
# 分析：趋势结构 / 关键点突破 / 最小阻力线 / 试探性建仓纪律
# """


def _sma(closes: List[float], p: int) -> float:
    """简单均线终值；数据不足返回 NaN"""
    if len(closes) < p:
        return float("nan")
    return sum(closes[-p:]) / p


class LivermoreAnalyzer:
    """
    利弗莫尔趋势交易分析

    核心原则：
    1. 最小阻力线：价格沿阻力最小的方向运动，顺势不逆势
    2. 关键点：盘整后的突破是最佳入场时机（52 周新高附近放量突破）
    3. 试探性建仓：先小仓验证，对了才加码；错了立即离场
    4. 亏损不摊平：跌破关键均线即趋势破坏
    """

    MASTER = "livermore"
    NAME_CN = "利弗莫尔"
    STYLE = "趋势大作手：沿最小阻力线交易，突破关键点时进场，破位即离场"

    def analyze(self, inp: MasterInput) -> MasterResult:
        """执行利弗莫尔风格分析（纯趋势结构判断）"""
        if not inp.has_prices:
            return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                                0.0, "数据不足", 0.0,
                                ["缺少历史行情，无法判断趋势结构与关键点"])

        pts: List[str] = []
        score = 0.0
        closes = inp.closes
        price = closes[-1]
        ma20, ma60, ma120 = _sma(closes, 20), _sma(closes, 60), _sma(closes, 120)

        # 1) 均线趋势结构（-40 ~ +40）
        if not any(math.isnan(x) for x in (ma20, ma60, ma120)):
            if price > ma20 > ma60 > ma120:
                score += 40
                pts.append("多头排列（价>MA20>MA60>MA120），最小阻力线向上")
            elif price < ma20 < ma60 < ma120:
                score -= 40
                pts.append("空头排列，最小阻力线向下，不宜做多")
            elif price > ma20 and price > ma60:
                score += 20
                pts.append("站上 MA20/MA60，趋势偏多但排列未完全确立")
            elif price < ma20 and price < ma60:
                score -= 25
                pts.append("跌破 MA20/MA60，趋势转弱")
            else:
                pts.append("均线纠缠，处于盘整区间")

        # 2) 关键点突破（±25）：逼近/突破 52 周高点
        if inp.pos_52w >= 0.97:
            score += 25
            pts.append("价格贴近/突破 52 周高点 —— 经典关键点，突破有效时跟进")
        elif inp.pos_52w >= 0.85 and inp.ret_20 > 3:
            score += 15
            pts.append(f"逼近 52 周高点（{inp.pos_52w:.0%}）且短期走强，关注突破确认")
        elif inp.pos_52w <= 0.1:
            score -= 15
            pts.append("处于 52 周低点区域，跌破关键支撑，勿接下落之刀")

        # 3) 动量确认（±15）
        if inp.ret_60 > 15:
            score += 15
        elif inp.ret_60 < -15:
            score -= 15

        # 4) 纪律提示（固定输出，利弗莫尔交易准则）
        if score >= 40:
            pts.append("纪律：试探性建仓 1/3，方向验证后再加码；跌破 MA20 减半，破 MA60 清仓")
        elif score <= -30:
            pts.append("纪律：亏损的头寸绝不摊平，时间是趋势交易者的敌人")

        score = _clamp(score, -100, 100)
        conf = 0.75  # 趋势判断纯行情驱动，数据可得性高
        return MasterResult(self.MASTER, self.NAME_CN, self.STYLE,
                            round(score, 1), score_to_signal(score, conf),
                            conf, pts)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/agents_master_council.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 大佬圆桌共识引擎 (v9.5)
# Master Council — 六位投资大佬策略参考面板
# =====================================
# 对同一份市场快照（MasterInput）运行六位大佬策略：
# 利弗莫尔（趋势）/ 索罗斯（反身性）/ 格林布拉特（神奇公式）/
# 费雪（成长）/ 马克斯（周期风险）/ 达利欧（宏观象限）
#
# 输出：
# - 每位大佬的评分/信号/关键依据
# - 置信度加权共识评分与信号
# - 多空一致度（agreement）与最乐观/最谨慎代表
# - format() 中文圆桌报告
#
# 纯标准库，零依赖；所有大佬评分仅作策略参考，不构成投资建议。
# """

# 圆桌默认权重（和为 1）：趋势/价值/成长/宏观均衡配置
DEFAULT_WEIGHTS: Dict[str, float] = {
    "livermore": 0.18,
    "greenblatt": 0.18,
    "soros": 0.17,
    "fisher": 0.16,
    "marks": 0.16,
    "dalio": 0.15,
}


@dataclass
class CouncilReport:
    """大佬圆桌共识报告"""
    code: str = ""
    name: str = ""
    price: float = 0.0
    results: List[MasterResult] = field(default_factory=list)
    weights: Dict[str, float] = field(default_factory=dict)
    consensus_score: float = 0.0     # 置信加权共识 -100 ~ +100
    consensus_signal: str = "中性"
    agreement: float = 0.0           # 与共识同向的大佬比例 0~1
    bulls: List[str] = field(default_factory=list)   # 看多的大佬
    bears: List[str] = field(default_factory=list)   # 看空的大佬
    most_bullish: str = ""           # 最乐观大佬
    most_bearish: str = ""           # 最谨慎大佬
    valid_count: int = 0             # 有效评分大佬数


class MasterCouncil:
    """大佬圆桌：多策略参考面板 + 加权共识"""

    def __init__(self, weights: Optional[Dict[str, float]] = None):
        self.analyzers = {
            "livermore": LivermoreAnalyzer(),
            "greenblatt": GreenblattAnalyzer(),
            "soros": SorosAnalyzer(),
            "fisher": FisherAnalyzer(),
            "marks": MarksAnalyzer(),
            "dalio": DalioAnalyzer(),
        }
        self.weights = dict(weights or DEFAULT_WEIGHTS)

    def analyze(self, inp: MasterInput) -> CouncilReport:
        """运行全部大佬策略并合成共识"""
        rep = CouncilReport(code=inp.code, name=inp.name, price=inp.price,
                            weights=dict(self.weights))
        for key, az in self.analyzers.items():
            try:
                rep.results.append(az.analyze(inp))
            except Exception as e:  # 单个大佬失败不影响圆桌
                rep.results.append(MasterResult(
                    key, getattr(az, "NAME_CN", key), "",
                    0.0, "数据不足", 0.0, [f"分析异常：{e}"]))

        # 有效评分（排除数据不足）
        valid = [r for r in rep.results if r.signal != "数据不足"]
        rep.valid_count = len(valid)
        if not valid:
            rep.consensus_signal = "数据不足"
            return rep

        # 置信度 × 权重加权共识
        wsum, ssum = 0.0, 0.0
        for r in valid:
            w = self.weights.get(r.master, 0.1) * max(r.confidence, 0.05)
            ssum += r.score * w
            wsum += w
        rep.consensus_score = round(_clamp(ssum / wsum if wsum > 0 else 0.0,
                                           -100, 100), 1)
        rep.consensus_signal = score_to_signal(rep.consensus_score, 1.0)

        # 多空分组与一致度
        for r in valid:
            if r.score >= 20:
                rep.bulls.append(r.name_cn)
            elif r.score <= -20:
                rep.bears.append(r.name_cn)
        same_sign = sum(1 for r in valid
                        if (r.score >= 0) == (rep.consensus_score >= 0))
        rep.agreement = round(same_sign / len(valid), 2)

        # 最乐观/最谨慎代表
        best = max(valid, key=lambda r: r.score)
        worst = min(valid, key=lambda r: r.score)
        rep.most_bullish = f"{best.name_cn}({best.score:+.0f})"
        rep.most_bearish = f"{worst.name_cn}({worst.score:+.0f})"
        return rep

    # ── 中文报告 ──────────────────────────────────────────

    @staticmethod
    def format(rep: CouncilReport) -> str:
        """圆桌报告 → 中文文本"""
        title = rep.name or rep.code or "标的"
        lines = [
            "=" * 62,
            f"  🏛️ 大佬圆桌 · {title}({rep.code}) 策略参考面板",
            "=" * 62,
        ]
        if rep.price > 0:
            lines.append(f"  现价：{rep.price:.2f}")
        lines.append("")
        for r in sorted(rep.results, key=lambda x: -x.score):
            w = rep.weights.get(r.master, 0)
            lines.append(f"  【{r.name_cn}】权重{w:.0%} | 评分 {r.score:+.0f} | "
                         f"信号：{r.signal} | 置信 {r.confidence:.0%}")
            for kp in r.key_points[:3]:
                lines.append(f"      · {kp}")
        lines.append("")
        lines.append("  " + "-" * 58)
        if rep.valid_count == 0:
            lines.append("  ❌ 所有大佬均数据不足，无法形成共识。")
        else:
            lines.append(f"  🎯 圆桌共识：{rep.consensus_signal}"
                         f"（加权评分 {rep.consensus_score:+.1f}）")
            lines.append(f"  👥 一致度 {rep.agreement:.0%}"
                         f"（{rep.valid_count}/6 位有效）  "
                         f"看多：{'、'.join(rep.bulls) or '无'}  "
                         f"看空：{'、'.join(rep.bears) or '无'}")
            lines.append(f"  最乐观：{rep.most_bullish}  最谨慎：{rep.most_bearish}")
        lines.append("-" * 62)
        lines.append("  ⚠️ 大佬策略为规则化参考视角，不构成投资建议")
        lines.append("=" * 62)
        return "\n".join(lines)


def quick_master_council(inp: MasterInput) -> CouncilReport:
    """便捷入口：快照 → 圆桌共识报告"""
    return MasterCouncil().analyze(inp)
