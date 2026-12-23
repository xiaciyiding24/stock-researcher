"""价值投资框架：WACC → DCF 估值 → 护城河 → 财务健康 → 管理层 → 行业分析 → 综合决策。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""

from __future__ import annotations


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/value_investing_wacc.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# WACC / CAPM 折现率计算（v5.0 新增）
#
# 提供 DCF 估值所需的加权平均资本成本（WACC）。
#
# 组件:
# - 无风险利率 Rf: 10 年期国债收益率（东财宏观数据中心，缓存 1 天）
# - 股权风险溢价 ERP: A 股默认 6%（可配置，依据学术研究 + A 股历史风险溢价中位数）
# - Beta: 个股日收益率 vs 沪深 300，OLS 估计，窗口 60 交易日
# - 股权成本 Ke: CAPM = Rf + β × ERP
# - 债务成本 Kd: 利息支出 / 有息负债 × (1 - 税率)
# - WACC = E/V × Ke + D/V × Kd × (1 - T)
#
# 所有外部调用都带降级路径：beta 数据不足返回 1.0；无风险利率获取失败返回 0.025。
# """

import json
import math
import urllib.request
from typing import Dict, List, Optional
from stock_researcher.data_cache import TTL_FINANCIAL_SNAPSHOT, cached

# A 股股权风险溢价（学术研究 + 历史中位数）
# 参考: 麻省理工 D&P 2023 中国 ERP 估算 6.4%；国内学者普遍 5-7%
DEFAULT_ERP = 0.06

# 默认企业所得税率（中国一般企业 25%，高新技术企业 15%）
DEFAULT_TAX_RATE = 0.25

# 无风险利率兜底值（10Y 国债近 5 年中位数约 2.5-3%）
DEFAULT_RF = 0.0275


def _http_get(url: str, timeout: int = 8) -> Optional[dict]:
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
        return json.loads(raw)
    except (urllib.error.URLError, json.JSONDecodeError, ValueError, OSError):
        return None


@cached(ttl=86400)  # 1 天
def calc_risk_free_rate() -> float:
    """
    10 年期国债到期收益率（东财宏观数据中心）。

    Returns:
        无风险利率（小数，如 0.0275 表示 2.75%）
    """
    # 东财中国国债收益率接口
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get"
           "?reportName=RPT_BOND_CN_TBYIELDS&columns=ALL"
           "&filter=(SOLAR_DATE%3E%3D%272024-01-01%27)"
           "&sortColumns=SOLAR_DATE&sortTypes=-1&pageSize=5&pageNumber=1")
    data = _http_get(url)
    if not isinstance(data, dict):
        return DEFAULT_RF
    result_obj = data.get("result") or {}
    if not isinstance(result_obj, dict):
        return DEFAULT_RF
    rows = result_obj.get("data") or []
    if not rows:
        return DEFAULT_RF
    # 找最近一条 10Y 国债收益率
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("ZQMC", "")).find("10") >= 0 or row.get("ZQLX") == 10:
            yield_val = row.get("YIELD")
            if yield_val and float(yield_val) > 0:
                return float(yield_val) / 100.0
    # 兜底：取最后一行的 10Y 字段（接口字段名可能为 'EMM00166466'）
    last = rows[0]
    if isinstance(last, dict):
        for k in ("EMM00166466", "YIELD_10Y", "YIELD"):
            if last.get(k):
                try:
                    val = float(last[k])
                    if val > 0:
                        return val / 100.0 if val > 0.1 else val  # 自动判断是百分比还是小数
                except (TypeError, ValueError):
                    continue
    return DEFAULT_RF


def calc_equity_risk_premium() -> float:
    """A 股股权风险溢价（默认 6%，可配置）"""
    return DEFAULT_ERP


def calc_beta(stock_returns: List[float],
              benchmark_returns: List[float],
              window: int = 60) -> float:
    """
    OLS Beta = Cov(R_stock, R_bench) / Var(R_bench)。

    Args:
        stock_returns: 个股日收益率序列
        benchmark_returns: 沪深 300 日收益率序列（需与 stock_returns 等长且对齐）
        window: 取最近 window 个交易日

    Returns:
        Beta（数据不足或方差为 0 时返回 1.0）
    """
    n = min(len(stock_returns), len(benchmark_returns), window)
    if n < 20:
        return 1.0  # 默认市场 beta

    rs = stock_returns[-n:]
    rb = benchmark_returns[-n:]
    mean_s = sum(rs) / n
    mean_b = sum(rb) / n
    cov = sum((rs[i] - mean_s) * (rb[i] - mean_b) for i in range(n)) / (n - 1)
    var_b = sum((rb[i] - mean_b) ** 2 for i in range(n)) / (n - 1)
    if var_b < 1e-12:
        return 1.0
    beta = cov / var_b
    # 合理区间 clip（A 股 beta 极少超过 3 或低于 0.3）
    return max(0.2, min(3.0, beta))


def calc_cost_of_equity(beta: float, rf: float, erp: float) -> float:
    """CAPM: Ke = Rf + β × ERP"""
    return rf + beta * erp


def calc_cost_of_debt(interest_expense: float,
                      total_debt: float,
                      tax_rate: float = DEFAULT_TAX_RATE) -> float:
    """
    税后债务成本 Kd × (1 - T)。

    Args:
        interest_expense: 财务费用（或更准确的利息支出）
        total_debt: 有息负债（短期借款 + 长期借款 + 应付债券 + 一年内到期非流动负债）
        tax_rate: 企业所得税率

    Returns:
        税后债务成本（小数）；total_debt <= 0 时返回 0
    """
    if total_debt <= 0 or interest_expense <= 0:
        return 0.0
    pre_tax = interest_expense / total_debt
    return pre_tax * (1 - tax_rate)


def calc_wacc(code: str,
              stock_returns: Optional[List[float]] = None,
              benchmark_returns: Optional[List[float]] = None,
              interest_expense: float = 0.0,
              total_debt: float = 0.0,
              market_cap: float = 0.0,
              tax_rate: float = DEFAULT_TAX_RATE,
              erp: Optional[float] = None) -> Dict:
    """
    计算 WACC。

    Args:
        code: 股票代码（仅用于标识，不主动获取数据）
        stock_returns / benchmark_returns: 用于计算 beta
        interest_expense: 财务费用（近似利息支出）
        total_debt: 有息负债总额
        market_cap: 股权市值（用于确定权重；缺失时按 100% 股权处理）
        tax_rate: 税率
        erp: 自定义 ERP；默认调用 calc_equity_risk_premium()

    Returns:
        {
            code, wacc, cost_of_equity, cost_of_debt,
            beta, rf, erp, tax_rate,
            equity_weight, debt_weight,
            market_cap, total_debt,
            assumptions: list[str],
            insufficient_data: bool
        }
    """
    rf = calc_risk_free_rate()
    erp_val = erp if erp is not None else calc_equity_risk_premium()

    # Beta
    if stock_returns and benchmark_returns:
        beta = calc_beta(stock_returns, benchmark_returns)
    else:
        beta = 1.0

    # 股权成本
    cost_of_equity = calc_cost_of_equity(beta, rf, erp_val)

    # 债务成本
    cost_of_debt = calc_cost_of_debt(interest_expense, total_debt, tax_rate)

    # 资本结构权重
    # v7.2: 市值不可得时默认1亿股权（估算值，标记来源）
    equity_value = market_cap if market_cap > 0 else 1e8
    equity_is_estimated = market_cap <= 0
    debt_value = total_debt if total_debt > 0 else 0
    total_value = equity_value + debt_value
    if total_value <= 0:
        return {"error": f"权益与债务均为 0，无法计算 WACC ({code})"}
    equity_weight = equity_value / total_value
    debt_weight = debt_value / total_value

    wacc = equity_weight * cost_of_equity + debt_weight * cost_of_debt

    # 限制到合理区间 [6%, 15%]
    wacc_clipped = max(0.06, min(0.15, wacc))
    clipped = abs(wacc_clipped - wacc) > 1e-6

    assumptions: List[str] = [
        f"无风险利率 Rf = {rf*100:.2f}%（10Y 国债收益率）",
        f"股权风险溢价 ERP = {erp_val*100:.2f}%（A 股历史中位数）",
        f"Beta = {beta:.2f}（{'用户提供' if stock_returns and benchmark_returns else '默认市场值 1.0，数据不足'}）",
        f"税率 T = {tax_rate*100:.0f}%",
    ]
    if clipped:
        assumptions.append(f"WACC 原始值 {wacc*100:.2f}% 已 clip 到 {wacc_clipped*100:.2f}%（合理区间 6%-15%）")

    return {
        "code": code,
        "wacc": wacc_clipped,
        "cost_of_equity": cost_of_equity,
        "cost_of_debt": cost_of_debt,
        "beta": beta,
        "rf": rf,
        "erp": erp_val,
        "tax_rate": tax_rate,
        "equity_weight": equity_weight,
        "debt_weight": debt_weight,
        "market_cap": market_cap,
        "total_debt": total_debt,
        "assumptions": assumptions,
        "insufficient_data": not (stock_returns and benchmark_returns and total_debt > 0 and market_cap > 0),
        "equity_is_estimated": equity_is_estimated,  # v7.2
        "data_quality": {                             # v7.2
            "market_cap": "estimated" if equity_is_estimated else "actual",
            "beta": "actual" if stock_returns and benchmark_returns else "estimated(default 1.0)",
        },
    }


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/value_investing_dcf_valuation.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# DCF 估值模型（v5.0 新增）⭐
#
# 两阶段自由现金流折现模型：
# - 阶段 1（前 3-5 年）: 显式预测，增长率 = clip(历史 FCF CAGR, 0%, 25%) 与券商 EPS 一致预期取平均
# - 阶段 2（终值）: Gordon 模型 TV = FCF_{n+1} / (WACC - g)，g 默认 3%
#
# 折现率调用 wacc.py 的 CAPM WACC，clip 到 [6%, 12%]。
# 敏感性分析: WACC ±1% × 终值增长 ±0.5% 的 9 格矩阵。
# 安全边际 = (内在价值 - 现价) / 内在价值；>30% 为有吸引力。
#
# 复用并扩展 core/valuation.py 的 DCF 逻辑，修复其返回总值而非每股的 bug。
# """

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from stock_researcher.data_financial_statements import fetch_income_statement, fetch_balance_sheet, fetch_cashflow_statement, filter_recent_n_years


@dataclass
class DCFResult:
    """DCF 估值结果"""
    code: str
    intrinsic_value_per_share: float = 0.0   # 每股内在价值
    fair_value_range: Tuple[float, float, float] = (0.0, 0.0, 0.0)  # (low, mid, high)
    margin_of_safety_pct: float = 0.0
    recommendation: str = "中性"
    current_price: float = 0.0
    wacc: float = 0.0
    terminal_growth: float = 0.0
    assumptions: Dict = field(default_factory=dict)
    sensitivity: Dict[str, Dict[str, float]] = field(default_factory=dict)
    fcf_history: List[float] = field(default_factory=list)
    growth_rate: float = 0.0
    insufficient_data: bool = False
    error: Optional[str] = None


def _safe(val, default=0.0) -> float:
    try:
        f = float(val) if val is not None else default
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


class DCFValuation:
    """
    DCF 估值器。

    用法:
        valuator = DCFValuation()
        result = valuator.valuate("600519")
    """

    def __init__(self,
                 forecast_years: int = 5,
                 default_terminal_growth: float = 0.03,
                 wacc_min: float = 0.06,
                 wacc_max: float = 0.12):
        self.forecast_years = forecast_years
        self.default_terminal_growth = default_terminal_growth
        self.wacc_min = wacc_min
        self.wacc_max = wacc_max

    # ─────────────────────────────────────────────
    # FCF 计算
    # ─────────────────────────────────────────────
    def _calc_fcf_history(self, cashflow: List[dict]) -> List[float]:
        """
        FCF = 经营活动现金流净额 - 资本支出
        资本支出 ≈ 购建固定/无形/其他长期资产支付的现金
        """
        fcfs = []
        for row in cashflow:
            cfo = _safe(row.get("NETCASH_OPERATE"))
            capex = _safe(row.get("BUY_FIX_ASSET_OTHER"))
            fcfs.append(cfo - capex)
        return fcfs

    def _calc_cagr(self, values: List[float], min_years: int = 3) -> Optional[float]:
        """计算复合增长率 CAGR"""
        if len(values) < min_years + 1:
            return None
        # values 按报告期降序（最新在前），取首尾
        start = values[-1]  # 最早
        end = values[0]     # 最新
        n = len(values) - 1
        if start <= 0 or end <= 0:
            return None
        return (end / start) ** (1 / n) - 1

    # ─────────────────────────────────────────────
    # DCF 核心计算
    # ─────────────────────────────────────────────
    def _dcf_core(self,
                  fcf_current: float,
                  growth_rate: float,
                  wacc: float,
                  terminal_growth: float,
                  forecast_years: int,
                  shares_outstanding: float = 0.0,
                  total_debt: float = 0.0,
                  cash: float = 0.0) -> Tuple[float, float, float]:
        """
        核心 DCF 计算，返回 (企业价值, 股权价值, 每股内在价值)。

        Args:
            fcf_current: 当前 FCF（最新年）
            growth_rate: 阶段 1 增长率（小数）
            wacc: 折现率（小数）
            terminal_growth: 终值增长（小数）
            forecast_years: 阶段 1 年数
            shares_outstanding: 总股本（股）；>0 时计算每股
            total_debt: 有息负债（用于从 EV 到 Equity）
            cash: 现金及等价物（用于从 EV 到 Equity）

        Returns:
            (enterprise_value, equity_value, per_share_value)
        """
        # 阶段 1: 显式预测
        pv_explicit = 0.0
        fcf = fcf_current
        for y in range(1, forecast_years + 1):
            fcf = fcf * (1 + growth_rate)
            pv = fcf / (1 + wacc) ** y
            pv_explicit += pv

        # 阶段 2: 终值（Gordon 模型）
        fcf_terminal = fcf * (1 + terminal_growth)
        if wacc > terminal_growth:
            tv = fcf_terminal / (wacc - terminal_growth)
        else:
            tv = fcf_terminal / 0.01  # 兜底：用 1% 净折现率
        pv_tv = tv / (1 + wacc) ** forecast_years

        enterprise_value = pv_explicit + pv_tv
        equity_value = enterprise_value - total_debt + cash
        per_share = equity_value / shares_outstanding if shares_outstanding > 0 else equity_value
        return enterprise_value, equity_value, per_share

    # ─────────────────────────────────────────────
    # 敏感性分析
    # ─────────────────────────────────────────────
    def _sensitivity_matrix(self,
                            fcf_current: float,
                            growth_rate: float,
                            shares_outstanding: float,
                            total_debt: float,
                            cash: float,
                            wacc_center: float,
                            tg_center: float) -> Dict[str, Dict[str, float]]:
        """生成 WACC ±1% × 终值增长 ±0.5% 的 9 格矩阵"""
        wacc_range = [wacc_center - 0.01, wacc_center, wacc_center + 0.01]
        tg_range = [tg_center - 0.005, tg_center, tg_center + 0.005]
        matrix: Dict[str, Dict[str, float]] = {}
        for wacc in wacc_range:
            wacc_key = f"{wacc*100:.1f}%"
            matrix[wacc_key] = {}
            for tg in tg_range:
                tg_key = f"{tg*100:.1f}%"
                if wacc <= tg:
                    matrix[wacc_key][tg_key] = None
                    continue
                _, _, per_share = self._dcf_core(
                    fcf_current, growth_rate, max(0.06, min(0.15, wacc)),
                    max(0.0, tg), self.forecast_years,
                    shares_outstanding, total_debt, cash
                )
                matrix[wacc_key][tg_key] = round(per_share, 2)
        return matrix

    # ─────────────────────────────────────────────
    # 主入口
    # ─────────────────────────────────────────────
    def valuate(self,
                code: str,
                current_price: float = 0.0,
                shares_outstanding: float = 0.0,
                market_cap: float = 0.0,
                stock_returns: Optional[List[float]] = None,
                benchmark_returns: Optional[List[float]] = None,
                terminal_growth: Optional[float] = None,
                financials: Optional[dict] = None,
                analyst_growth_rate: Optional[float] = None) -> DCFResult:
        """
        执行 DCF 估值。

        Args:
            code: 股票代码
            current_price: 现价（用于计算安全边际）
            shares_outstanding: 总股本（股）
            market_cap: 股权市值（元）
            stock_returns / benchmark_returns: 用于计算 WACC 中的 beta
            terminal_growth: 终值增长率（小数，如 0.03）；None 用默认
            financials: 预取的财务数据
            analyst_growth_rate: 券商一致预期 EPS 增长率（小数）；用于调整阶段 1 增长
        """
        tg = terminal_growth if terminal_growth is not None else self.default_terminal_growth

        if financials is None:
            financials = {
                "income": fetch_income_statement(code, 5),
                "balance": fetch_balance_sheet(code, 5),
                "cashflow": fetch_cashflow_statement(code, 5),
            }
        income = filter_recent_n_years(financials.get("income", []), 5)
        balance = filter_recent_n_years(financials.get("balance", []), 5)
        cashflow = filter_recent_n_years(financials.get("cashflow", []), 5)

        if not cashflow or len(cashflow) < 3:
            return DCFResult(code=code, insufficient_data=True,
                             error="现金流量表数据不足（需至少 3 年）")

        # FCF 历史
        fcf_history = self._calc_fcf_history(cashflow)
        if not fcf_history or all(f <= 0 for f in fcf_history):
            return DCFResult(code=code, insufficient_data=True,
                             error="无法计算有效 FCF（经营现金流为负或数据缺失）",
                             fcf_history=fcf_history)

        fcf_current = fcf_history[0]  # 最新一期

        # 增长率：历史 FCF CAGR + 券商预期取平均，clip 到 [0%, 25%]
        # FCF 可能因 capex 代理（含全部投资活动现金流）而波动大，故用营收增长作兜底
        cagr = self._calc_cagr(fcf_history, min_years=3)
        # 营收 CAGR 作为更稳定的增长代理
        revenues = [_safe(row.get("TOTAL_OPERATE_INCOME")) for row in income[:min(self.forecast_years + 1, len(income))]]
        revenues = [r for r in revenues if r > 0]
        rev_cagr = self._calc_cagr(revenues, min_years=3) if len(revenues) >= 4 else None

        if cagr is not None and cagr > 0:
            # FCF CAGR 可信
            if analyst_growth_rate is not None:
                growth_rate = (cagr + analyst_growth_rate) / 2
            elif rev_cagr is not None and rev_cagr > 0:
                growth_rate = (cagr + rev_cagr) / 2
            else:
                growth_rate = cagr
        elif rev_cagr is not None and rev_cagr > 0:
            # FCF CAGR 不可信，用营收 CAGR
            growth_rate = rev_cagr
            if analyst_growth_rate is not None:
                growth_rate = (growth_rate + analyst_growth_rate) / 2
        elif analyst_growth_rate is not None:
            growth_rate = analyst_growth_rate
        else:
            # 兜底：用行业均值 8%
            growth_rate = 0.08
        growth_rate = max(0.0, min(0.25, growth_rate))

        # WACC
        # 从最新资产负债表获取有息负债 + 利息支出
        interest_expense = _safe(income[0].get("FINANCE_EXPENSE")) if income else 0
        total_debt = 0.0
        if balance:
            total_debt = (_safe(balance[0].get("SHORT_LOAN"))
                          + _safe(balance[0].get("LONG_LOAN"))
                          + _safe(balance[0].get("BOND_PAYABLE")))
        cash = _safe(balance[0].get("END_CASH") or balance[0].get("MONETARY_FUNDS")) if balance else 0

        wacc_result = calc_wacc(
            code=code,
            stock_returns=stock_returns,
            benchmark_returns=benchmark_returns,
            interest_expense=interest_expense,
            total_debt=total_debt,
            market_cap=market_cap,
        )
        if "error" in wacc_result:
            return DCFResult(code=code, insufficient_data=True, error=wacc_result["error"])
        wacc = max(self.wacc_min, min(self.wacc_max, wacc_result["wacc"]))

        # 总股本（若未提供，从 EPS + 净利润推导，或从市值/现价推导）
        if shares_outstanding <= 0:
            # 优先从 EPS + 归母净利润推导（最可靠）
            if income:
                eps = _safe(income[0].get("BASIC_EPS"))
                np_val = _safe(income[0].get("PARENT_NETPROFIT"))
                if eps > 0 and np_val > 0:
                    shares_outstanding = np_val / eps
            # 兜底：市值 / 现价
            if shares_outstanding <= 0 and market_cap > 0 and current_price > 0:
                shares_outstanding = market_cap / current_price

        # DCF 核心
        ev, equity_val, per_share = self._dcf_core(
            fcf_current=fcf_current,
            growth_rate=growth_rate,
            wacc=wacc,
            terminal_growth=tg,
            forecast_years=self.forecast_years,
            shares_outstanding=shares_outstanding,
            total_debt=total_debt,
            cash=cash,
        )

        # 公允价值区间（用敏感性矩阵的中心 3 格生成）
        sensitivity = self._sensitivity_matrix(
            fcf_current, growth_rate, shares_outstanding,
            total_debt, cash, wacc, tg
        )
        # 取中心格及四角
        center_wacc = f"{wacc*100:.1f}%"
        center_tg = f"{tg*100:.1f}%"
        center_val = sensitivity.get(center_wacc, {}).get(center_tg) or per_share
        # 用 ±1σ 的格作为 low/high
        low_wacc = f"{min(wacc + 0.01, 0.15)*100:.1f}%"
        low_tg = f"{max(tg - 0.005, 0)*100:.1f}%"
        high_wacc = f"{max(wacc - 0.01, 0.06)*100:.1f}%"
        high_tg = f"{tg + 0.005*100:.1f}%"
        low_val = sensitivity.get(low_wacc, {}).get(low_tg) or center_val * 0.8
        high_val = sensitivity.get(high_wacc, {}).get(high_tg) or center_val * 1.2
        fair_range = (round(min(low_val, center_val), 2),
                      round(center_val, 2),
                      round(max(high_val, center_val), 2))

        # 安全边际
        margin = 0.0
        recommendation = "中性"
        if current_price > 0 and center_val > 0:
            margin = (center_val - current_price) / center_val * 100
            if margin > 30:
                recommendation = "买入（安全边际充足）"
            elif margin > 10:
                recommendation = "观望（安全边际一般）"
            elif margin > -10:
                recommendation = "中性（估值合理）"
            elif margin > -20:
                recommendation = "高估"
            else:
                recommendation = "卖出（严重高估）"

        return DCFResult(
            code=code,
            intrinsic_value_per_share=round(center_val, 2),
            fair_value_range=fair_range,
            margin_of_safety_pct=round(margin, 1),
            recommendation=recommendation,
            current_price=current_price,
            wacc=round(wacc, 4),
            terminal_growth=tg,
            assumptions={
                "fcf_current": round(fcf_current, 2),
                "growth_rate": round(growth_rate * 100, 2),
                "wacc_pct": round(wacc * 100, 2),
                "terminal_growth_pct": round(tg * 100, 2),
                "forecast_years": self.forecast_years,
                "shares_outstanding": shares_outstanding,
                "total_debt": round(total_debt, 2),
                "cash": round(cash, 2),
                "wacc_components": wacc_result.get("assumptions", []),
            },
            sensitivity=sensitivity,
            fcf_history=[round(f, 2) for f in fcf_history],
            growth_rate=round(growth_rate * 100, 2),
            insufficient_data=False,
        )

    @staticmethod
    def format_report(result: DCFResult) -> str:
        if result.insufficient_data:
            return f"【{result.code}】DCF 估值：数据不足 - {result.error or ''}"
        lines = [
            f"【{result.code}】DCF 估值 - {result.recommendation}",
            "",
            f"■ 每股内在价值: ¥{result.intrinsic_value_per_share}",
            f"■ 公允价值区间: ¥{result.fair_value_range[0]} - ¥{result.fair_value_range[1]} - ¥{result.fair_value_range[2]}",
            f"■ 现价: ¥{result.current_price}",
            f"■ 安全边际: {result.margin_of_safety_pct}%",
            "",
            "■ 关键假设:",
            f"  • 当前 FCF: ¥{result.assumptions.get('fcf_current', 0)}",
            f"  • 阶段 1 增长率: {result.growth_rate}%",
            f"  • WACC: {result.assumptions.get('wacc_pct', 0)}%",
            f"  • 终值增长率: {result.assumptions.get('terminal_growth_pct', 0)}%",
            f"  • 预测年限: {result.assumptions.get('forecast_years', 5)} 年",
            "",
            "■ FCF 历史:",
        ]
        for i, f in enumerate(result.fcf_history):
            lines.append(f"  • 第{i+1}年: ¥{f}")
        lines.append("")
        lines.append("■ 敏感性分析（WACC × 终值增长）:")
        for wacc_key, row in result.sensitivity.items():
            cells = " | ".join(f"{tg}:{v}" if v else f"{tg}:N/A"
                                for tg, v in row.items())
            lines.append(f"  WACC {wacc_key}: {cells}")
        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/value_investing_moat.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 护城河分析（v5.0 新增）⭐
#
# 基于价值投资经典理论，从 7 个维度评估企业护城河：
# 1. 毛利率稳定性（25%）- 高且稳定的毛利率是定价权的直接证据
# 2. ROIC 一致性（25%）- 高且稳定的 ROIC 是优质业务的标志
# 3. 定价权代理（15%）- 毛利率 vs 行业中位数
# 4. 资产轻重趋势（10%）- 资产变轻通常意味着更轻的商业模式
# 5. 研发/销售费用比（10%）- 持续的研发投入维持技术护城河
# 6. 市场份额代理（10%）- 营收在行业内的分位
# 7. Porter 五力简化（5%）- 来自 industry_analysis
#
# 输出: 0-100 评分 + 护城河类型（无/窄/宽）+ 证据链
# 数据不足时降级（仅用可用维度归一化），不伪装默认分。
# """

from stock_researcher.data_financial_statements import fetch_income_statement, fetch_balance_sheet, fetch_financial_indicators, filter_recent_n_years


@dataclass
class MoatResult:
    """护城河分析结果"""
    code: str
    moat_score: float = 0.0           # 0-100
    moat_type: str = "无显著护城河"   # 宽护城河 / 窄护城河 / 无显著护城河
    sub_scores: Dict[str, float] = field(default_factory=dict)
    evidence: List[str] = field(default_factory=list)
    insufficient_data: bool = False


class MoatAnalyzer:
    """
    护城河分析器。

    用法:
        analyzer = MoatAnalyzer()
        result = analyzer.analyze("600519")
    """

    # 7 维权重
    WEIGHTS = {
        "gross_margin_stability": 0.25,
        "roic_consistency": 0.25,
        "pricing_power": 0.15,
        "asset_lightness": 0.10,
        "rd_intensity": 0.10,
        "market_share": 0.10,
        "porter_5_forces": 0.05,
    }

    def __init__(self, years: int = 5):
        self.years = years

    # ─────────────────────────────────────────────
    # 1. 毛利率稳定性
    # ─────────────────────────────────────────────
    def _gross_margin_stability(self, income: List[dict]) -> Optional[Dict]:
        """
        毛利率稳定性：均值 >40% 且 std <5pct 为高分；趋势上升加分。
        """
        margins = []
        for row in income[:min(self.years, len(income))]:
            rev = _safe(row.get("TOTAL_OPERATE_INCOME") or row.get("OPERATE_INCOME"))
            cost = _safe(row.get("OPERATE_COST"))
            if rev > 0:
                margins.append((rev - cost) / rev * 100)
        if len(margins) < 3:
            return None
        mean_m = sum(margins) / len(margins)
        std_m = (sum((m - mean_m) ** 2 for m in margins) / len(margins)) ** 0.5
        # 均值评分：>40% 满分，<10% 低分
        mean_score = max(0, min(100, (mean_m - 10) / 30 * 100))
        # 稳定性评分：std <5pct 满分，>15pct 低分
        std_score = max(0, 100 - std_m * 6)
        # 趋势：后 3 年均值 - 前 3 年均值
        if len(margins) >= 6:
            recent = sum(margins[:3]) / 3
            older = sum(margins[3:6]) / 3
            trend_bonus = max(-10, min(10, (recent - older) * 2))
        else:
            trend_bonus = 0
        score = max(0, min(100, (mean_score * 0.6 + std_score * 0.4) + trend_bonus))
        return {
            "score": score,
            "mean": round(mean_m, 2),
            "std": round(std_m, 2),
            "trend": "上升" if trend_bonus > 0 else "下降" if trend_bonus < 0 else "平稳",
        }

    # ─────────────────────────────────────────────
    # 2. ROIC 一致性
    # ─────────────────────────────────────────────
    def _roic_consistency(self, income: List[dict], balance: List[dict]) -> Optional[Dict]:
        """
        ROIC = NOPLAT / 投入资本
        NOPLAT = 营业利润 × (1 - 税率)
        投入资本 = 股东权益 + 有息负债
        """
        if len(income) < 3 or len(balance) < 3:
            return None
        roics = []
        for i in range(min(len(income), len(balance), self.years)):
            op = _safe(income[i].get("OPERATE_PROFIT"))
            tax = _safe(income[i].get("INCOME_TAX") or income[i].get("INCOME_TAX_EXPENSE"))
            pretax = op + _safe(income[i].get("FINANCE_EXPENSE"))
            tax_rate = tax / max(pretax, 1) if pretax > 0 else 0.25
            noplat = op * (1 - tax_rate)
            equity = _safe(balance[i].get("TOTAL_PARENT_EQUITY"))
            debt = (_safe(balance[i].get("SHORT_LOAN")) + _safe(balance[i].get("LONG_LOAN"))
                    + _safe(balance[i].get("BOND_PAYABLE")))
            invested = equity + debt
            if invested > 0:
                roics.append(noplat / invested * 100)
        if len(roics) < 3:
            return None
        mean_r = sum(roics) / len(roics)
        std_r = (sum((r - mean_r) ** 2 for r in roics) / len(roics)) ** 0.5
        # 均值 >15% 满分；<5% 低分
        mean_score = max(0, min(100, (mean_r - 5) / 10 * 100))
        # 稳定性 std <3pct 满分
        std_score = max(0, 100 - std_r * 10)
        score = max(0, min(100, mean_score * 0.6 + std_score * 0.4))
        return {
            "score": score,
            "mean": round(mean_r, 2),
            "std": round(std_r, 2),
        }

    # ─────────────────────────────────────────────
    # 3. 定价权代理（毛利率 vs 行业中位数）
    # ─────────────────────────────────────────────
    def _pricing_power(self, income: List[dict],
                       industry_median_gm: float = 0.0) -> Optional[Dict]:
        """毛利率 vs 行业中位数（>5pct 溢价 -> 高分）"""
        if not income:
            return None
        rev = _safe(income[0].get("TOTAL_OPERATE_INCOME"))
        cost = _safe(income[0].get("OPERATE_COST"))
        if rev <= 0:
            return None
        gm = (rev - cost) / rev * 100
        # 与行业中位数对比
        if industry_median_gm <= 0:
            # 无行业数据时，用绝对毛利率评分
            score = max(0, min(100, (gm - 10) / 30 * 100))
            return {"score": score, "company_gm": round(gm, 2), "industry_gm": None}
        premium = gm - industry_median_gm
        # 溢价 >10pct 满分；<-10pct 低分
        score = max(0, min(100, 50 + premium * 4))
        return {
            "score": score,
            "company_gm": round(gm, 2),
            "industry_gm": round(industry_median_gm, 2),
            "premium": round(premium, 2),
        }

    # ─────────────────────────────────────────────
    # 4. 资产轻重趋势
    # ─────────────────────────────────────────────
    def _asset_lightness(self, income: List[dict], balance: List[dict]) -> Optional[Dict]:
        """固定资产 / 营收比值 5Y 趋势下降 -> 资产变轻"""
        if len(income) < 3 or len(balance) < 3:
            return None
        ratios = []
        for i in range(min(len(income), len(balance), self.years)):
            fixed = _safe(balance[i].get("FIXED_ASSET"))
            rev = _safe(income[i].get("TOTAL_OPERATE_INCOME"))
            if rev > 0:
                ratios.append(fixed / rev)
        if len(ratios) < 3:
            return None
        # 趋势：用线性回归斜率近似
        n = len(ratios)
        mean_x = (n - 1) / 2
        mean_y = sum(ratios) / n
        num = sum((i - mean_x) * (ratios[i] - mean_y) for i in range(n))
        den = sum((i - mean_x) ** 2 for i in range(n))
        slope = num / den if den > 0 else 0
        # 斜率 <0 表示资产变轻（高分）；>0 表示变重（低分）
        # 同时考虑绝对水平：比率 <0.3 为轻资产（加分）
        recent_ratio = ratios[0]  # 最新（ratios 按报告期降序，最新在前）
        level_score = max(0, 100 - recent_ratio * 100) if recent_ratio < 1 else 0
        trend_score = max(0, min(50, -slope * 200 + 25))
        score = max(0, min(100, level_score * 0.7 + trend_score * 0.3))
        return {
            "score": score,
            "recent_ratio": round(recent_ratio, 3),
            "trend": "变轻" if slope < 0 else "变重" if slope > 0 else "稳定",
        }

    # ─────────────────────────────────────────────
    # 5. 研发/销售费用比
    # ─────────────────────────────────────────────
    def _rd_intensity(self, income: List[dict]) -> Optional[Dict]:
        """研发强度趋势 + 与行业对比"""
        if len(income) < 3:
            return None
        rds = []
        for row in income[:min(self.years, len(income))]:
            rd = _safe(row.get("RESEARCH_EXPENSE"))
            rev = _safe(row.get("TOTAL_OPERATE_INCOME"))
            if rev > 0:
                rds.append(rd / rev * 100)
        if len(rds) < 3:
            return None
        mean_rd = sum(rds) / len(rds)
        # 研发强度 >5% 为高分（科技/医药行业），<1% 为低分
        score = max(0, min(100, mean_rd / 5 * 100))
        # 趋势
        recent = sum(rds[:2]) / 2
        older = sum(rds[-2:]) / 2
        trend = "上升" if recent > older * 1.1 else "下降" if recent < older * 0.9 else "稳定"
        return {"score": score, "mean_rd_pct": round(mean_rd, 2), "trend": trend}

    # ─────────────────────────────────────────────
    # 6. 市场份额代理（行业营收排名）
    # ─────────────────────────────────────────────
    def _market_share(self, income: List[dict],
                      industry_revenue_rank: int = 0,
                      industry_total: int = 0) -> Optional[Dict]:
        """营收在申万同行业的分位排名"""
        if not income:
            return None
        rev = _safe(income[0].get("TOTAL_OPERATE_INCOME"))
        if rev <= 0:
            return None
        # 无行业排名数据时，用绝对规模评分
        if industry_revenue_rank <= 0 or industry_total <= 0:
            # 100 亿营收为满分；1 亿为 30 分
            score = max(0, min(100, 30 + (rev / 1e10 - 1) * 7))
            return {"score": score, "revenue": round(rev / 1e8, 2), "rank": None}
        # 行业排名前 10% 为满分；后 50% 为低分
        percentile = 1 - (industry_revenue_rank / industry_total)
        score = max(0, min(100, percentile * 100))
        return {
            "score": score,
            "revenue": round(rev / 1e8, 2),
            "rank": industry_revenue_rank,
            "percentile": round(percentile * 100, 1),
        }

    # ─────────────────────────────────────────────
    # 7. Porter 五力简化（外部传入）
    # ─────────────────────────────────────────────
    def _porter_score(self, porter_5_forces: Optional[Dict]) -> Optional[Dict]:
        if not porter_5_forces:
            return None
        # 五力平均分（每力 0-5）
        forces = ["supplier_power", "buyer_power", "new_entrant_threat",
                  "substitute_threat", "competitive_intensity"]
        scores = []
        for f in forces:
            v = porter_5_forces.get(f)
            if v is not None:
                # 注意：供应商/客户/新进入者/替代品/竞争强度对在位企业而言越低越好
                # 所以评分 = (5 - score) / 5 * 100
                scores.append((5 - v) / 5 * 100)
        if not scores:
            return None
        avg = sum(scores) / len(scores)
        return {"score": avg, "forces_count": len(scores)}

    # ─────────────────────────────────────────────
    # 主入口
    # ─────────────────────────────────────────────
    def analyze(self, code: str,
                financials: Optional[dict] = None,
                industry_median_gm: float = 0.0,
                industry_revenue_rank: int = 0,
                industry_total: int = 0,
                porter_5_forces: Optional[Dict] = None) -> MoatResult:
        """
        执行护城河分析。

        Args:
            code: 股票代码
            financials: 预取的财务数据；None 时自动获取
            industry_median_gm: 同申万行业毛利率中位数（百分比，如 30.5）
            industry_revenue_rank: 公司在行业内的营收排名（1=最大）
            industry_total: 行业内公司总数
            porter_5_forces: 来自 industry_analysis 的五力评分
        """
        if financials is None:
            financials = {
                "income": fetch_income_statement(code, self.years),
                "balance": fetch_balance_sheet(code, self.years),
                "indicators": fetch_financial_indicators(code, self.years),
            }
        income = filter_recent_n_years(financials.get("income", []), self.years)
        balance = filter_recent_n_years(financials.get("balance", []), self.years)

        if not income or not balance:
            return MoatResult(code=code, insufficient_data=True,
                              evidence=["利润表或资产负债表数据不足"])

        # 7 维评分
        subs: Dict[str, Optional[Dict]] = {
            "gross_margin_stability": self._gross_margin_stability(income),
            "roic_consistency": self._roic_consistency(income, balance),
            "pricing_power": self._pricing_power(income, industry_median_gm),
            "asset_lightness": self._asset_lightness(income, balance),
            "rd_intensity": self._rd_intensity(income),
            "market_share": self._market_share(income, industry_revenue_rank, industry_total),
            "porter_5_forces": self._porter_score(porter_5_forces),
        }

        # 加权求和（仅用可用维度归一化）
        available_scores: Dict[str, float] = {}
        for k, v in subs.items():
            if v is not None and "score" in v:
                available_scores[k] = v["score"]

        if not available_scores:
            return MoatResult(code=code, insufficient_data=True,
                              evidence=["7 个维度均无数据"])

        weight_sum = sum(self.WEIGHTS[k] for k in available_scores)
        score = sum(self.WEIGHTS[k] * available_scores[k] for k in available_scores) / max(weight_sum, 1e-9)

        # 护城河类型
        moat_type = "宽护城河" if score >= 75 else "窄护城河" if score >= 55 else "无显著护城河"

        # 证据链
        evidence: List[str] = []
        if subs["gross_margin_stability"]:
            d = subs["gross_margin_stability"]
            evidence.append(f"毛利率 5Y 均值 {d['mean']}%（std {d['std']}pct，趋势{d['trend']}）")
        if subs["roic_consistency"]:
            d = subs["roic_consistency"]
            evidence.append(f"ROIC 5Y 均值 {d['mean']}%（std {d['std']}pct）")
        if subs["pricing_power"]:
            d = subs["pricing_power"]
            if d.get("industry_gm") is not None:
                evidence.append(f"毛利率 {d['company_gm']}% vs 行业 {d['industry_gm']}%（溢价 {d['premium']}pct）")
            else:
                evidence.append(f"毛利率 {d['company_gm']}%（无行业对比数据）")
        if subs["asset_lightness"]:
            d = subs["asset_lightness"]
            evidence.append(f"固定资产/营收 {d['recent_ratio']}（趋势{d['trend']}）")
        if subs["rd_intensity"]:
            d = subs["rd_intensity"]
            evidence.append(f"研发强度 {d['mean_rd_pct']}%（趋势{d['trend']}）")
        if subs["market_share"]:
            d = subs["market_share"]
            if d.get("rank"):
                evidence.append(f"行业营收排名 #{d['rank']}/{industry_total}（分位 {d['percentile']}%）")
            else:
                evidence.append(f"营收 {d['revenue']} 亿")

        return MoatResult(
            code=code,
            moat_score=round(score, 1),
            moat_type=moat_type,
            sub_scores={k: round(v, 1) for k, v in available_scores.items()},
            evidence=evidence,
            insufficient_data=False,
        )

    @staticmethod
    def format_report(result: MoatResult) -> str:
        if result.insufficient_data:
            return f"【{result.code}】护城河分析：数据不足，跳过"
        lines = [
            f"【{result.code}】护城河分析 - {result.moat_type}（{result.moat_score}/100）",
            "",
            "■ 7 维子评分:",
        ]
        labels = {
            "gross_margin_stability": "毛利率稳定性",
            "roic_consistency": "ROIC 一致性",
            "pricing_power": "定价权",
            "asset_lightness": "资产轻重",
            "rd_intensity": "研发强度",
            "market_share": "市场份额",
            "porter_5_forces": "Porter 五力",
        }
        for k, v in result.sub_scores.items():
            lines.append(f"  • {labels.get(k, k)}: {v}/100")
        lines.append("")
        lines.append("■ 证据链:")
        for ev in result.evidence:
            lines.append(f"  • {ev}")
        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/value_investing_financial_health.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 财务健康检查（v5.0 新增）⭐
#
# 集成三大经典财务健康模型 + 6 维子评分：
# - Altman Z-score: 破产预测模型（5 因子加权，>2.99 安全 / 1.81-2.99 灰色 / <1.81 危险）
# - Piotroski F-score: 9 项 0/1 会计质量评分（F≥8 强 / F≤3 弱）
# - Beneish M-score: 盈利操纵识别（8 项指数，M<-2.22 较安全 / M>-1.78 疑似操纵）
# - 流动性 / 偿债能力 / 现金流质量
#
# 输出 0-100 综合评分 + A/B/C/D 评级 + red_flags 列表。
# 所有模型在数据不足时降级（仅用可用维度归一化），不伪装默认分。
# """

from stock_researcher.data_financial_statements import fetch_income_statement, fetch_balance_sheet, fetch_cashflow_statement, fetch_financial_indicators, filter_recent_n_years


@dataclass
class HealthResult:
    """财务健康检查结果"""
    code: str
    score: float = 0.0                    # 综合评分 0-100
    grade: str = "D"                      # A/B/C/D
    altman_z: Optional[float] = None
    piotroski_f: Optional[int] = None
    beneish_m: Optional[float] = None
    sub_scores: Dict[str, float] = field(default_factory=dict)
    red_flags: List[str] = field(default_factory=list)
    evidence: List[str] = field(default_factory=list)
    insufficient_data: bool = False


class FinancialHealthChecker:
    """
    财务健康检查器。

    用法:
        checker = FinancialHealthChecker()
        result = checker.check("600519")
    """

    # 6 维权重（归一化）
    WEIGHTS = {
        "altman_z": 0.25,
        "piotroski_f": 0.25,
        "beneish_m": 0.15,
        "liquidity": 0.10,
        "solvency": 0.10,
        "cash_flow_quality": 0.15,
    }

    def __init__(self, years: int = 5):
        self.years = years

    # ─────────────────────────────────────────────
    # Altman Z-score（A 股适配版）
    # ─────────────────────────────────────────────
    def calc_altman_z(self, balance: List[dict], income: List[dict],
                      market_cap: float = 0.0) -> Optional[float]:
        """
        Z = 1.2×X1 + 1.4×X2 + 3.3×X3 + 0.6×X4 + 1.0×X5

        X1 = 营运资金 / 总资产 = (流动资产 - 流动负债) / 总资产
        X2 = 留存收益 / 总资产
        X3 = EBIT / 总资产 = (营业利润 + 财务费用) / 总资产
        X4 = 股权市值 / 总负债
        X5 = 营收 / 总资产
        """
        if not balance or not income:
            return None
        b = balance[0]  # 最新一期
        i = income[0]
        total_assets = _safe(b.get("TOTAL_ASSETS"))
        if total_assets <= 0:
            return None
        current_assets = _safe(b.get("TOTAL_CURRENT_ASSETS"))
        current_liab = _safe(b.get("TOTAL_CURRENT_LIAB"))
        retained = _safe(b.get("UNDISTRIBUTED_PROFIT") or b.get("RETAINED_EARNINGS"))
        total_liab = _safe(b.get("TOTAL_LIABILITIES"))
        ebit = _safe(i.get("OPERATE_PROFIT")) + _safe(i.get("FINANCE_EXPENSE"))
        revenue = _safe(i.get("TOTAL_OPERATE_INCOME") or i.get("OPERATE_INCOME"))

        x1 = (current_assets - current_liab) / total_assets
        x2 = retained / total_assets
        x3 = ebit / total_assets
        # X4：优先用市值，缺失则用股东权益近似
        x4 = (market_cap / total_liab) if (market_cap > 0 and total_liab > 0) \
            else (_safe(b.get("TOTAL_PARENT_EQUITY")) / total_liab if total_liab > 0 else 0)
        x5 = revenue / total_assets

        z = 1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4 + 1.0 * x5
        return z

    # ─────────────────────────────────────────────
    # Piotroski F-score
    # ─────────────────────────────────────────────
    def calc_piotroski_f(self, indicators: List[dict],
                         balance: List[dict], income: List[dict],
                         cashflow: List[dict]) -> Optional[int]:
        """
        9 项 0/1 评分:
        盈利能力: ROA>0, ΔROA>0, CFO>0, CFO>NI
        杠杆/融资: Δ长期负债比率<0, Δ流动比率>0, 无增发
        效率: Δ毛利率>0, Δ资产周转率>0
        """
        if len(indicators) < 2 or len(balance) < 2 or len(income) < 2:
            return None
        cur, prev = indicators[0], indicators[1]
        cur_b, prev_b = balance[0], balance[1]
        cur_i, prev_i = income[0], income[1]
        cf = cashflow[0] if cashflow else {}

        f = 0
        # 盈利能力
        roa = _safe(cur.get("ROA") or cur.get("ROEJQ"))
        roa_prev = _safe(prev.get("ROA") or prev.get("ROEJQ"))
        if roa > 0:
            f += 1
        if roa > roa_prev:
            f += 1
        cfo = _safe(cf.get("NETCASH_OPERATE"))
        if cfo > 0:
            f += 1
        # CFO > NI
        netprofit = _safe(cur_i.get("PARENT_NETPROFIT") or cur_i.get("NETPROFIT"))
        if cfo > netprofit and netprofit > 0:
            f += 1
        # 杠杆
        cur_debt_ratio = _safe(cur.get("DEBT_ASSET_RATIO") or cur.get("ZCFZL"))
        prev_debt_ratio = _safe(prev.get("DEBT_ASSET_RATIO") or prev.get("ZCFZL"))
        if cur_debt_ratio < prev_debt_ratio:
            f += 1
        cur_current = _safe(cur_b.get("TOTAL_CURRENT_ASSETS")) / max(_safe(cur_b.get("TOTAL_CURRENT_LIAB")), 1)
        prev_current = _safe(prev_b.get("TOTAL_CURRENT_ASSETS")) / max(_safe(prev_b.get("TOTAL_CURRENT_LIAB")), 1)
        if cur_current > prev_current:
            f += 1
        # 无增发：总股本不变（用归母权益变化 vs 净利润累加近似）
        cur_equity = _safe(cur_b.get("TOTAL_PARENT_EQUITY"))
        prev_equity = _safe(prev_b.get("TOTAL_PARENT_EQUITY"))
        if prev_equity > 0 and netprofit > 0:
            # 权益增加 ≤ 净利润 -> 视为无增发
            if cur_equity - prev_equity <= netprofit * 1.05:
                f += 1
        # 效率
        cur_gm = _safe(cur.get("GROSS_PROFIT_RATIO") or cur.get("XSJLL"))
        prev_gm = _safe(prev.get("GROSS_PROFIT_RATIO") or prev.get("XSJLL"))
        if cur_gm > prev_gm:
            f += 1
        cur_rev = _safe(cur_i.get("TOTAL_OPERATE_INCOME"))
        prev_rev = _safe(prev_i.get("TOTAL_OPERATE_INCOME"))
        cur_ta = _safe(cur_b.get("TOTAL_ASSETS"))
        prev_ta = _safe(prev_b.get("TOTAL_ASSETS"))
        if prev_ta > 0 and prev_rev > 0:
            cur_turn = cur_rev / max(cur_ta, 1)
            prev_turn = prev_rev / max(prev_ta, 1)
            if cur_turn > prev_turn:
                f += 1
        return f

    # ─────────────────────────────────────────────
    # Beneish M-score
    # ─────────────────────────────────────────────
    def calc_beneish_m(self, income: List[dict], balance: List[dict],
                       cashflow: List[dict]) -> Optional[float]:
        """
        M = -4.84 + 0.92×DSRI + 0.528×GMI + 0.404×AQI + 0.892×SGI
              + 0.115×DEPI - 0.172×SGAI + 4.679×TATA - 0.327×LVGI

        ⚠️ Beneish 模型对输入字段极敏感，当 OPERATE_COST/SALE_EXPENSE/MANAGE_EXPENSE 等
        为派生值或 0 时结果不可靠，此时返回 None 而非误导性分数。
        """
        if len(income) < 2 or len(balance) < 2:
            return None
        cur_i, prev_i = income[0], income[1]
        cur_b, prev_b = balance[0], balance[1]
        cur_cf = cashflow[0] if cashflow else {}

        # 数据质量检查：若关键字段为 0（派生/缺失），Beneish 结果不可靠
        if (_safe(cur_i.get("SALE_EXPENSE")) == 0
                and _safe(cur_i.get("MANAGE_EXPENSE")) == 0):
            # SGAI 无法计算，跳过 Beneish
            return None

        def _ratio(a, b):
            return a / b if abs(b) > 1e-9 else 1.0

        # DSRI
        cur_ar = _safe(cur_b.get("ACCOUNTS_RECE"))
        prev_ar = _safe(prev_b.get("ACCOUNTS_RECE"))
        cur_rev = _safe(cur_i.get("TOTAL_OPERATE_INCOME"))
        prev_rev = _safe(prev_i.get("TOTAL_OPERATE_INCOME"))
        cur_ar_turn = cur_rev / max(cur_ar, 1)
        prev_ar_turn = prev_rev / max(prev_ar, 1)
        dsri = _ratio(cur_ar_turn, prev_ar_turn)
        # GMI
        cur_gm = (_safe(cur_i.get("TOTAL_OPERATE_INCOME")) - _safe(cur_i.get("OPERATE_COST"))) / max(cur_rev, 1)
        prev_gm = (prev_rev - _safe(prev_i.get("OPERATE_COST"))) / max(prev_rev, 1)
        gmi = _ratio(prev_gm, cur_gm)
        # AQI
        cur_aq = (1 - (_safe(cur_b.get("TOTAL_CURRENT_ASSETS")) + _safe(cur_b.get("FIXED_ASSET"))) / max(_safe(cur_b.get("TOTAL_ASSETS")), 1))
        prev_aq = (1 - (_safe(prev_b.get("TOTAL_CURRENT_ASSETS")) + _safe(prev_b.get("FIXED_ASSET"))) / max(_safe(prev_b.get("TOTAL_ASSETS")), 1))
        aqi = _ratio(cur_aq, prev_aq)
        # SGI
        sgi = _ratio(cur_rev, prev_rev)
        # DEPI（简化：用固定资产/总资产代替折旧率）
        cur_dep = _safe(cur_b.get("FIXED_ASSET")) / max(_safe(cur_b.get("TOTAL_ASSETS")), 1)
        prev_dep = _safe(prev_b.get("FIXED_ASSET")) / max(_safe(prev_b.get("TOTAL_ASSETS")), 1)
        depi = _ratio(prev_dep, cur_dep)
        # SGAI
        cur_sga = _safe(cur_i.get("SALE_EXPENSE")) + _safe(cur_i.get("MANAGE_EXPENSE"))
        prev_sga = _safe(prev_i.get("SALE_EXPENSE")) + _safe(prev_i.get("MANAGE_EXPENSE"))
        sgai = _ratio(cur_sga / max(cur_rev, 1), prev_sga / max(prev_rev, 1))
        # TATA
        cfo = _safe(cur_cf.get("NETCASH_OPERATE"))
        netprofit = _safe(cur_i.get("NETPROFIT"))
        ta = _safe(cur_b.get("TOTAL_ASSETS"))
        tata = (netprofit - cfo) / max(ta, 1)
        # LVGI
        cur_lev = _safe(cur_b.get("TOTAL_LIABILITIES")) / max(_safe(cur_b.get("TOTAL_ASSETS")), 1)
        prev_lev = _safe(prev_b.get("TOTAL_LIABILITIES")) / max(_safe(prev_b.get("TOTAL_ASSETS")), 1)
        lvgi = _ratio(cur_lev, prev_lev)

        m = (-4.84 + 0.92 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi
             + 0.115 * depi - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
        return m

    # ─────────────────────────────────────────────
    # 子评分映射到 0-100
    # ─────────────────────────────────────────────
    @staticmethod
    def _altman_z_to_score(z: Optional[float]) -> Optional[float]:
        if z is None:
            return None
        # >2.99 安全(100), 1.81-2.99 灰色(50), <1.81 危险(10)
        if z >= 2.99:
            return min(100, 60 + (z - 2.99) * 15)
        if z >= 1.81:
            return 30 + (z - 1.81) / (2.99 - 1.81) * 30
        return max(0, z / 1.81 * 30)

    @staticmethod
    def _piotroski_f_to_score(f: Optional[int]) -> Optional[float]:
        if f is None:
            return None
        # 9 项满分 -> 100, 0 项 -> 0
        return f / 9 * 100

    @staticmethod
    def _beneish_m_to_score(m: Optional[float]) -> Optional[float]:
        if m is None:
            return None
        # M < -2.22 安全(100), -2.22 ~ -1.78 灰色(50), > -1.78 疑似操纵(0)
        if m <= -2.22:
            return min(100, 70 + (-2.22 - m) * 30)
        if m <= -1.78:
            return 30 + (-1.78 - m) / (-1.78 + 2.22) * 40
        return max(0, 30 - (m + 1.78) * 50)

    def _calc_liquidity_score(self, balance: List[dict],
                              indicators: List[dict]) -> Optional[float]:
        if not balance or not indicators:
            return None
        b = balance[0]
        cur_assets = _safe(b.get("TOTAL_CURRENT_ASSETS"))
        cur_liab = _safe(b.get("TOTAL_CURRENT_LIAB"))
        if cur_liab <= 0:
            return None
        current_ratio = cur_assets / cur_liab
        # 流动比率 2.0 为 100 分；1.0 为 50 分；<0.5 为 10 分
        score = min(100, current_ratio / 2.0 * 100)
        # 趋势：5Y 流动比率是否稳定
        if len(indicators) >= 3:
            ratios = []
            for ind in indicators[:min(5, len(indicators))]:
                # ZYLB 指标可能没有，用流动比率字段名兜底
                r = _safe(ind.get("CURRENT_RATIO") or ind.get("LDBL"))
                if r > 0:
                    ratios.append(r)
            if len(ratios) >= 2:
                std = (sum((r - sum(ratios)/len(ratios))**2 for r in ratios) / len(ratios)) ** 0.5
                # 标准差越大扣分
                score -= min(20, std * 5)
        return max(0, min(100, score))

    def _calc_solvency_score(self, balance: List[dict],
                             income: List[dict],
                             indicators: List[dict]) -> Optional[float]:
        if not balance or not income:
            return None
        b = balance[0]
        i = income[0]
        debt_ratio = _safe(b.get("TOTAL_LIABILITIES")) / max(_safe(b.get("TOTAL_ASSETS")), 1)
        # 资产负债率：30% 为 100 分，60% 为 50 分，>80% 为 10 分
        if debt_ratio <= 0.3:
            score = 100
        elif debt_ratio <= 0.6:
            score = 50 + (0.6 - debt_ratio) / 0.3 * 50
        else:
            score = max(10, 50 - (debt_ratio - 0.6) / 0.4 * 40)
        # 利息保障倍数
        ebit = _safe(i.get("OPERATE_PROFIT")) + _safe(i.get("FINANCE_EXPENSE"))
        interest = _safe(i.get("FINANCE_EXPENSE"))
        if interest > 0:
            coverage = ebit / interest
            if coverage >= 10:
                score = min(100, score + 20)
            elif coverage >= 3:
                score = min(100, score + 10)
            elif coverage < 1:
                score = max(0, score - 30)
        return max(0, min(100, score))

    def _calc_cash_flow_quality_score(self, cashflow: List[dict],
                                      income: List[dict]) -> Optional[float]:
        if not cashflow or not income:
            return None
        cf = cashflow[0]
        i = income[0]
        cfo = _safe(cf.get("NETCASH_OPERATE"))
        netprofit = _safe(i.get("PARENT_NETPROFIT") or i.get("NETPROFIT"))
        if netprofit <= 0:
            return 50 if cfo > 0 else 20
        # OCF/NI 比率：>=1 为 100 分；0.5-1 为 60 分；<0 为 10 分
        ratio = cfo / netprofit
        if ratio >= 1.0:
            score = min(100, 80 + (ratio - 1) * 20)
        elif ratio >= 0.5:
            score = 40 + (ratio - 0.5) / 0.5 * 40
        else:
            score = max(0, ratio * 80)
        # FCF 趋势（5Y）
        if len(cashflow) >= 3:
            pos_count = sum(1 for c in cashflow[:min(5, len(cashflow))]
                            if _safe(c.get("NETCASH_OPERATE")) - _safe(c.get("BUY_FIX_ASSET_OTHER")) > 0)
            score = score * 0.7 + (pos_count / min(5, len(cashflow)) * 100) * 0.3
        return max(0, min(100, score))

    # ─────────────────────────────────────────────
    # 主入口
    # ─────────────────────────────────────────────
    def check(self, code: str, market_cap: float = 0.0,
              financials: Optional[dict] = None) -> HealthResult:
        """
        执行完整财务健康检查。

        Args:
            code: 股票代码
            market_cap: 股权市值（元）；用于 Altman Z 的 X4
            financials: 预取的财务数据（避免重复网络请求）；None 时自动获取
        """
        if financials is None:
            financials = {
                "income": fetch_income_statement(code, self.years),
                "balance": fetch_balance_sheet(code, self.years),
                "cashflow": fetch_cashflow_statement(code, self.years),
                "indicators": fetch_financial_indicators(code, self.years),
            }
        income = filter_recent_n_years(financials.get("income", []), self.years)
        balance = filter_recent_n_years(financials.get("balance", []), self.years)
        cashflow = filter_recent_n_years(financials.get("cashflow", []), self.years)
        indicators = filter_recent_n_years(financials.get("indicators", []), self.years)

        if not income or not balance:
            return HealthResult(code=code, insufficient_data=True,
                                evidence=["利润表或资产负债表数据不足"])

        # 三大模型
        altman_z = self.calc_altman_z(balance, income, market_cap)
        piotroski_f = self.calc_piotroski_f(indicators, balance, income, cashflow)
        beneish_m = self.calc_beneish_m(income, balance, cashflow)

        # 6 维子评分
        sub_scores: Dict[str, Optional[float]] = {
            "altman_z": self._altman_z_to_score(altman_z),
            "piotroski_f": self._piotroski_f_to_score(piotroski_f),
            "beneish_m": self._beneish_m_to_score(beneish_m),
            "liquidity": self._calc_liquidity_score(balance, indicators),
            "solvency": self._calc_solvency_score(balance, income, indicators),
            "cash_flow_quality": self._calc_cash_flow_quality_score(cashflow, income),
        }

        # 加权求和（仅用可用维度归一化）
        available = {k: v for k, v in sub_scores.items() if v is not None}
        if not available:
            return HealthResult(code=code, insufficient_data=True,
                                evidence=["6 个维度均无数据"])

        weight_sum = sum(self.WEIGHTS[k] for k in available)
        score = sum(self.WEIGHTS[k] * available[k] for k in available) / max(weight_sum, 1e-9)

        # 评级
        grade = "A" if score >= 80 else "B" if score >= 65 else "C" if score >= 50 else "D"

        # Red flags
        red_flags: List[str] = []
        if altman_z is not None and altman_z < 1.81:
            red_flags.append(f"Altman Z-score = {altman_z:.2f}，处于破产危险区（<1.81）")
        if piotroski_f is not None and piotroski_f <= 3:
            red_flags.append(f"Piotroski F-score = {piotroski_f}/9，财务质量弱（≤3）")
        if beneish_m is not None and beneish_m > -1.78:
            red_flags.append(f"Beneish M-score = {beneish_m:.2f}，疑似盈利操纵（>-1.78）")
        if cashflow:
            cfo = _safe(cashflow[0].get("NETCASH_OPERATE"))
            if cfo < 0:
                red_flags.append("最近一期经营现金流为负")
            # 连续 2 年 OCF 为负
            if len(cashflow) >= 2:
                cfo_prev = _safe(cashflow[1].get("NETCASH_OPERATE"))
                if cfo < 0 and cfo_prev < 0:
                    red_flags.append("连续 2 年经营现金流为负")
        if balance:
            goodwill = _safe(balance[0].get("GOODWILL"))
            total_assets = _safe(balance[0].get("TOTAL_ASSETS"))
            if total_assets > 0 and goodwill / total_assets > 0.3:
                red_flags.append(f"商誉占总资产 {goodwill/total_assets*100:.1f}%，>30% 减值风险高")

        evidence: List[str] = []
        if altman_z is not None:
            evidence.append(f"Altman Z = {altman_z:.2f} ({'安全' if altman_z >= 2.99 else '灰色' if altman_z >= 1.81 else '危险'})")
        if piotroski_f is not None:
            evidence.append(f"Piotroski F = {piotroski_f}/9 ({'强' if piotroski_f >= 8 else '中' if piotroski_f >= 5 else '弱'})")
        if beneish_m is not None:
            evidence.append(f"Beneish M = {beneish_m:.2f} ({'安全' if beneish_m <= -2.22 else '灰色' if beneish_m <= -1.78 else '疑似操纵'})")

        return HealthResult(
            code=code,
            score=round(score, 1),
            grade=grade,
            altman_z=round(altman_z, 2) if altman_z is not None else None,
            piotroski_f=piotroski_f,
            beneish_m=round(beneish_m, 2) if beneish_m is not None else None,
            sub_scores={k: round(v, 1) for k, v in available.items()},
            red_flags=red_flags,
            evidence=evidence,
            insufficient_data=False,
        )

    @staticmethod
    def format_report(result: HealthResult) -> str:
        """格式化输出报告"""
        if result.insufficient_data:
            return f"【{result.code}】财务健康检查：数据不足，跳过"
        lines = [
            f"【{result.code}】财务健康检查 - 评级 {result.grade}（{result.score}/100）",
            "",
            "■ 三大模型:",
        ]
        if result.altman_z is not None:
            lines.append(f"  • Altman Z-score: {result.altman_z} ({'✅安全' if result.altman_z >= 2.99 else '⚠️灰色' if result.altman_z >= 1.81 else '🚨危险'})")
        if result.piotroski_f is not None:
            lines.append(f"  • Piotroski F-score: {result.piotroski_f}/9 ({'✅强' if result.piotroski_f >= 8 else '⚠️中' if result.piotroski_f >= 5 else '🚨弱'})")
        if result.beneish_m is not None:
            lines.append(f"  • Beneish M-score: {result.beneish_m} ({'✅安全' if result.beneish_m <= -2.22 else '⚠️灰色' if result.beneish_m <= -1.78 else '🚨疑似操纵'})")
        lines.append("")
        lines.append("■ 6 维子评分:")
        for k, v in result.sub_scores.items():
            label = {"altman_z": "Altman Z", "piotroski_f": "Piotroski F",
                     "beneish_m": "Beneish M", "liquidity": "流动性",
                     "solvency": "偿债能力", "cash_flow_quality": "现金流质量"}.get(k, k)
            lines.append(f"  • {label}: {v}/100")
        if result.red_flags:
            lines.append("")
            lines.append("■ 🚨 风险提示:")
            for flag in result.red_flags:
                lines.append(f"  • {flag}")
        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/value_investing_management.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 管理层评估（v5.0 新增）
#
# 6 维度评估管理层质量：
# 1. ROE/ROIC 趋势（25%）- 杜邦分解定位驱动力
# 2. 资本配置（25%）- 回购/分红/再投资比例
# 3. 股本稀释（15%）- 增发频率与稀释程度
# 4. 股东结构（10%）- 实控人持股 + 机构持股
# 5. 治理代理（10%）- 独立董事占比 / 董事会规模
# 6. 信息披露质量（15%）- 商誉减值/非经常性损益/审计意见
#
# 输出 0-100 评分 + verdict (优秀/良好/一般/较差) + 证据链
# """

from stock_researcher.data_financial_statements import fetch_income_statement, fetch_balance_sheet, fetch_cashflow_statement, fetch_financial_indicators, fetch_f10_shareholders, fetch_f10_dividends, fetch_f10_management, filter_recent_n_years


@dataclass
class ManagementResult:
    """管理层评估结果"""
    code: str
    score: float = 0.0
    verdict: str = "一般"
    sub_scores: Dict[str, float] = field(default_factory=dict)
    dupont_breakdown: Dict = field(default_factory=dict)
    evidence: List[str] = field(default_factory=list)
    insufficient_data: bool = False


class ManagementAssessment:
    """管理层评估器"""

    WEIGHTS = {
        "roe_roic_trend": 0.25,
        "capital_allocation": 0.25,
        "share_dilution": 0.15,
        "shareholder_structure": 0.10,
        "governance": 0.10,
        "disclosure_quality": 0.15,
    }

    def __init__(self, years: int = 5):
        self.years = years

    # ─────────────────────────────────────────────
    # 1. ROE/ROIC 趋势 + 杜邦分解
    # ─────────────────────────────────────────────
    def _roe_roic_trend(self, indicators: List[dict],
                        income: List[dict], balance: List[dict]) -> Optional[Dict]:
        """
        ROE 5Y 均值 >15% 且趋势上升 -> 高分
        杜邦分解: ROE = 净利率 × 资产周转率 × 权益乘数
        """
        if len(indicators) < 3:
            return None
        roes = []
        for ind in indicators[:min(self.years, len(indicators))]:
            roe = _safe(ind.get("ROE") or ind.get("ROEJQ"))
            if roe != 0:
                roes.append(roe)
        if len(roes) < 3:
            return None
        mean_roe = sum(roes) / len(roes)
        # 均值 >15% 满分；<5% 低分
        mean_score = max(0, min(100, (mean_roe - 5) / 10 * 100))
        # 趋势：用线性回归斜率
        n = len(roes)
        mean_x = (n - 1) / 2
        num = sum((i - mean_x) * (roes[i] - mean_roe) for i in range(n))
        den = sum((i - mean_x) ** 2 for i in range(n))
        slope = num / den if den > 0 else 0
        trend_score = max(0, min(100, 50 + slope * 10))

        # 杜邦分解
        dupont = {}
        if income and balance:
            i, b = income[0], balance[0]
            netprofit = _safe(i.get("PARENT_NETPROFIT"))
            revenue = _safe(i.get("TOTAL_OPERATE_INCOME"))
            ta = _safe(b.get("TOTAL_ASSETS"))
            equity = _safe(b.get("TOTAL_PARENT_EQUITY"))
            if revenue > 0 and ta > 0 and equity > 0:
                dupont = {
                    "net_margin": round(netprofit / revenue * 100, 2),
                    "asset_turnover": round(revenue / ta, 3),
                    "equity_multiplier": round(ta / equity, 3),
                    "roe": round(netprofit / equity * 100, 2),
                }

        score = max(0, min(100, mean_score * 0.6 + trend_score * 0.4))
        return {
            "score": score,
            "mean_roe": round(mean_roe, 2),
            "trend_slope": round(slope, 3),
            "dupont": dupont,
        }

    # ─────────────────────────────────────────────
    # 2. 资本配置
    # ─────────────────────────────────────────────
    def _capital_allocation(self, income: List[dict],
                            balance: List[dict],
                            dividends: List[dict]) -> Optional[Dict]:
        """
        分红率稳定性 + 累计分红比例 + 回购识别
        """
        if not income or not balance:
            return None
        # 分红率（最近 5 年）
        payout_ratios = []
        div_by_year = {}
        for d in dividends[:min(self.years, len(dividends))]:
            rdate = str(d.get("report_date", ""))[:4]
            if rdate:
                div_by_year[rdate] = div_by_year.get(rdate, 0) + _safe(d.get("total_amount"))

        for row in income[:min(self.years, len(income))]:
            rdate = str(row.get("report_date", ""))[:4]
            netprofit = _safe(row.get("PARENT_NETPROFIT"))
            div = div_by_year.get(rdate, 0)
            if netprofit > 0:
                payout_ratios.append(div / netprofit * 100)

        if not payout_ratios:
            # 无分红数据：中性偏负（保守起见扣分）
            return {"score": 40, "avg_payout": 0, "stable": False, "note": "无分红记录"}

        avg_payout = sum(payout_ratios) / len(payout_ratios)
        # 分红率 30-60% 为优秀（稳健）；>80% 可能缺乏增长空间；<10% 偏低
        if 30 <= avg_payout <= 60:
            score = 90
        elif 20 <= avg_payout < 30 or 60 < avg_payout <= 80:
            score = 70
        elif avg_payout > 80:
            score = 50  # 高分红但可能缺乏增长投入
        else:
            score = max(0, avg_payout * 2)
        # 稳定性
        if len(payout_ratios) >= 3:
            std = (sum((r - avg_payout) ** 2 for r in payout_ratios) / len(payout_ratios)) ** 0.5
            if std < 10:
                score = min(100, score + 10)
            elif std > 25:
                score = max(0, score - 10)

        return {
            "score": score,
            "avg_payout": round(avg_payout, 2),
            "stable": len(payout_ratios) >= 3 and std < 10 if len(payout_ratios) >= 3 else False,
        }

    # ─────────────────────────────────────────────
    # 3. 股本稀释
    # ─────────────────────────────────────────────
    def _share_dilution(self, balance: List[dict]) -> Optional[Dict]:
        """5Y 总股本变化"""
        if len(balance) < 3:
            return None
        # 用归母权益 / 总股本近似每股净资产，反推股本变化
        # 或用 TOTAL_PARENT_EQUITY 的变化 vs 净利润累加
        equities = [_safe(b.get("TOTAL_PARENT_EQUITY")) for b in balance[:min(self.years, len(balance))]]
        equities = [e for e in equities if e > 0]
        if len(equities) < 3:
            return None
        # 5Y 权益变化率（粗略稀释代理）
        dilution = (equities[0] - equities[-1]) / equities[-1] * 100
        # 正值表示权益增长（可能来自利润留存，是好信号）
        # 但需要扣除利润贡献 - 这里简化处理
        if dilution >= 100:
            score = 60  # 大幅增长，需进一步判断是否来自增发
        elif dilution >= 50:
            score = 80
        elif dilution >= 20:
            score = 70
        elif dilution >= 0:
            score = 60
        else:
            score = max(0, 50 + dilution)  # 负增长扣分
        return {
            "score": score,
            "equity_growth_pct": round(dilution, 2),
        }

    # ─────────────────────────────────────────────
    # 4. 股东结构
    # ─────────────────────────────────────────────
    def _shareholder_structure(self, shareholders: dict) -> Optional[Dict]:
        """实控人持股 + 机构持股"""
        if not shareholders or "error" in shareholders:
            return None
        controller_pct = 0
        # 从 top10 中估算实控人持股（简化：取第一大股东）
        top10 = shareholders.get("top10", [])
        if top10:
            controller_pct = top10[0].get("pct", 0)
        inst_pct = shareholders.get("institutional_pct", 0)
        # 实控人持股 30-60% 为优（既稳定又不过度集中）；<10% 或 >80% 扣分
        if 30 <= controller_pct <= 60:
            controller_score = 90
        elif 20 <= controller_pct < 30 or 60 < controller_pct <= 80:
            controller_score = 70
        elif controller_pct > 80:
            controller_score = 50
        else:
            controller_score = max(0, controller_pct * 3)
        # 机构持股 10-40% 为优
        if 10 <= inst_pct <= 40:
            inst_score = 90
        elif inst_pct > 40:
            inst_score = 70
        else:
            inst_score = max(0, inst_pct * 5)
        score = controller_score * 0.6 + inst_score * 0.4
        return {
            "score": score,
            "controller_pct": round(controller_pct, 2),
            "institutional_pct": round(inst_pct, 2),
        }

    # ─────────────────────────────────────────────
    # 5. 治理代理
    # ─────────────────────────────────────────────
    def _governance(self, management_f10: dict) -> Optional[Dict]:
        """独立董事占比 / 董事会规模"""
        if not management_f10 or "error" in management_f10:
            return None
        board_size = management_f10.get("board_size", 0)
        indep_pct = management_f10.get("independent_pct", 0)
        if board_size == 0:
            return None
        # 董事会 7-15 人为合理
        if 7 <= board_size <= 15:
            board_score = 90
        elif 5 <= board_size < 7 or 15 < board_size <= 20:
            board_score = 70
        else:
            board_score = 50
        # 独立董事占比 >=33% 为合规（中国证监会要求 1/3）
        if indep_pct >= 40:
            indep_score = 90
        elif indep_pct >= 33:
            indep_score = 75
        else:
            indep_score = max(0, indep_pct * 2)
        score = board_score * 0.4 + indep_score * 0.6
        return {
            "score": score,
            "board_size": board_size,
            "independent_pct": round(indep_pct, 2),
        }

    # ─────────────────────────────────────────────
    # 6. 信息披露质量
    # ─────────────────────────────────────────────
    def _disclosure_quality(self, balance: List[dict],
                            income: List[dict]) -> Optional[Dict]:
        """商誉占比 + 非经常性损益代理"""
        if not balance or not income:
            return None
        b, i = balance[0], income[0]
        # 商誉占比
        goodwill = _safe(b.get("GOODWILL"))
        total_assets = _safe(b.get("TOTAL_ASSETS"))
        gw_pct = goodwill / max(total_assets, 1) * 100
        # 商誉 <10% 满分；>50% 严重扣分
        if gw_pct < 10:
            gw_score = 100
        elif gw_pct < 30:
            gw_score = 70
        elif gw_pct < 50:
            gw_score = 40
        else:
            gw_score = 10
        # 营业利润 / 利润总额比（衡量主营贡献度）
        op = _safe(i.get("OPERATE_PROFIT"))
        tp = _safe(i.get("TOTAL_PROFIT"))
        if tp > 0:
            main_ratio = op / tp * 100
            # 主营利润占比 >90% 满分；<50% 扣分
            if main_ratio >= 90:
                main_score = 100
            elif main_ratio >= 70:
                main_score = 70
            elif main_ratio >= 50:
                main_score = 40
            else:
                main_score = 10
        else:
            main_score = 50
        score = gw_score * 0.5 + main_score * 0.5
        return {
            "score": score,
            "goodwill_pct": round(gw_pct, 2),
            "main_profit_ratio": round(op / max(tp, 1) * 100, 2),
        }

    # ─────────────────────────────────────────────
    # 主入口
    # ─────────────────────────────────────────────
    def assess(self, code: str,
               financials: Optional[dict] = None) -> ManagementResult:
        if financials is None:
            financials = {
                "income": fetch_income_statement(code, self.years),
                "balance": fetch_balance_sheet(code, self.years),
                "cashflow": fetch_cashflow_statement(code, self.years),
                "indicators": fetch_financial_indicators(code, self.years),
                "shareholders": fetch_f10_shareholders(code),
                "dividends": fetch_f10_dividends(code),
                "management": fetch_f10_management(code),
            }
        income = filter_recent_n_years(financials.get("income", []), self.years)
        balance = filter_recent_n_years(financials.get("balance", []), self.years)
        indicators = filter_recent_n_years(financials.get("indicators", []), self.years)
        shareholders = financials.get("shareholders", {})
        dividends = financials.get("dividends", [])
        management_f10 = financials.get("management", {})

        if not income or not balance:
            return ManagementResult(code=code, insufficient_data=True,
                                    evidence=["利润表或资产负债表数据不足"])

        subs: Dict[str, Optional[Dict]] = {
            "roe_roic_trend": self._roe_roic_trend(indicators, income, balance),
            "capital_allocation": self._capital_allocation(income, balance, dividends),
            "share_dilution": self._share_dilution(balance),
            "shareholder_structure": self._shareholder_structure(shareholders),
            "governance": self._governance(management_f10),
            "disclosure_quality": self._disclosure_quality(balance, income),
        }

        available = {k: v for k, v in subs.items() if v is not None and "score" in v}
        if not available:
            return ManagementResult(code=code, insufficient_data=True,
                                    evidence=["6 个维度均无数据"])

        weight_sum = sum(self.WEIGHTS[k] for k in available)
        score = sum(self.WEIGHTS[k] * available[k]["score"] for k in available) / max(weight_sum, 1e-9)

        verdict = "优秀" if score >= 80 else "良好" if score >= 65 else "一般" if score >= 50 else "较差"

        # 证据
        evidence: List[str] = []
        if subs["roe_roic_trend"]:
            d = subs["roe_roic_trend"]
            evidence.append(f"5Y ROE 均值 {d['mean_roe']}%（斜率 {d['trend_slope']}）")
            if d.get("dupont"):
                dp = d["dupont"]
                evidence.append(f"  杜邦分解: 净利率 {dp.get('net_margin')}% × 周转 {dp.get('asset_turnover')} × 杠杆 {dp.get('equity_multiplier')}")
        if subs["capital_allocation"]:
            d = subs["capital_allocation"]
            evidence.append(f"分红率均值 {d.get('avg_payout', 0)}%（稳定性: {'是' if d.get('stable') else '否'}）")
        if subs["share_dilution"]:
            d = subs["share_dilution"]
            evidence.append(f"5Y 权益增长 {d['equity_growth_pct']}%")
        if subs["shareholder_structure"]:
            d = subs["shareholder_structure"]
            evidence.append(f"实控人持股 {d['controller_pct']}% / 机构持股 {d['institutional_pct']}%")
        if subs["governance"]:
            d = subs["governance"]
            evidence.append(f"董事会 {d['board_size']} 人 / 独立董事 {d['independent_pct']}%")
        if subs["disclosure_quality"]:
            d = subs["disclosure_quality"]
            evidence.append(f"商誉占比 {d['goodwill_pct']}% / 主营利润比 {d['main_profit_ratio']}%")

        # 杜邦分解
        dupont = subs["roe_roic_trend"].get("dupont", {}) if subs["roe_roic_trend"] else {}

        return ManagementResult(
            code=code,
            score=round(score, 1),
            verdict=verdict,
            sub_scores={k: round(v["score"], 1) for k, v in available.items()},
            dupont_breakdown=dupont,
            evidence=evidence,
            insufficient_data=False,
        )

    @staticmethod
    def format_report(result: ManagementResult) -> str:
        if result.insufficient_data:
            return f"【{result.code}】管理层评估：数据不足，跳过"
        lines = [
            f"【{result.code}】管理层评估 - {result.verdict}（{result.score}/100）",
            "",
            "■ 6 维子评分:",
        ]
        labels = {
            "roe_roic_trend": "ROE/ROIC 趋势",
            "capital_allocation": "资本配置",
            "share_dilution": "股本稀释",
            "shareholder_structure": "股东结构",
            "governance": "治理",
            "disclosure_quality": "信息披露",
        }
        for k, v in result.sub_scores.items():
            lines.append(f"  • {labels.get(k, k)}: {v}/100")
        if result.dupont_breakdown:
            lines.append("")
            lines.append("■ 杜邦分解:")
            dp = result.dupont_breakdown
            lines.append(f"  ROE = 净利率 {dp.get('net_margin')}% × 周转 {dp.get('asset_turnover')} × 杠杆 {dp.get('equity_multiplier')}")
            lines.append(f"  = {dp.get('roe')}%")
        lines.append("")
        lines.append("■ 证据链:")
        for ev in result.evidence:
            lines.append(f"  • {ev}")
        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/value_investing_industry_analysis.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 行业结构分析（v5.0 新增）
#
# 基于波特五力模型 + 行业生命周期 + 竞争结构（HHI）：
# - Porter 五力: 供应商议价权 / 客户议价权 / 新进入者威胁 / 替代品威胁 / 竞争强度
# - 行业生命周期: 新兴 / 成长 / 成熟 / 衰退
# - 竞争结构: HHI 指数（用行业内公司市值计算）
# - 行业吸引力: 0-100 综合评分
#
# 输出: attractiveness_score + lifecycle_stage + porter_5_forces + key_drivers + risks
# """

from stock_researcher.data_financial_statements import fetch_income_statement, filter_recent_n_years
from stock_researcher.data_market import MarketData
from stock_researcher.data_batch import fetch_batch_concurrent

# 申万一级行业成分股（简化版，每个行业取代表性公司）
# 复用 recommendation_engine.py 的 SECTOR_CODES 思路
SECTOR_REPS: Dict[str, List[str]] = {
    "银行": ["600036", "601398", "601288", "601939", "601318", "600000", "601166", "600016"],
    "白酒": ["600519", "000858", "000568", "002304", "000596", "600779", "000799", "603369"],
    "半导体": ["688981", "688012", "002049", "300760", "300142", "603501", "300661", "688036"],
    "医药生物": ["600276", "300760", "000538", "600436", "300015", "600196", "000963", "300003"],
    "新能源": ["300750", "002594", "601012", "601877", "300274", "600438", "002129", "688005"],
    "消费电子": ["002241", "300433", "002475", "000725", "603160", "300124", "002384", "300054"],
    "食品饮料": ["600887", "603288", "603899", "000876", "002714", "603345", "600872", "000895"],
    "家电": ["000333", "000651", "600690", "002508", "000100", "002032", "600859", "002959"],
    "汽车": ["600104", "601633", "000625", "600006", "601238", "000550", "600741", "600686"],
    "化工": ["600309", "002493", "600143", "000830", "600486", "000703", "002648", "300285"],
    "建材": ["600585", "000877", "600720", "601636", "600801", "000935", "002233", "603077"],
    "房地产": ["001979", "600048", "000002", "600340", "000069", "600376", "000671", "600208"],
    "钢铁": ["600019", "600010", "000709", "600022", "601899", "600282", "000761", "600507"],
    "有色金属": ["601899", "600547", "600489", "601600", "603993", "000831", "002460", "600516"],
    "计算机": ["000063", "002230", "600271", "000977", "002415", "300033", "600845", "002296"],
}


@dataclass
class IndustryResult:
    """行业分析结果"""
    code: str
    industry: str = ""
    attractiveness_score: float = 0.0
    lifecycle_stage: str = "成熟"  # 新兴/成长/成熟/衰退
    porter_5_forces: Dict[str, float] = field(default_factory=dict)
    hhi: float = 0.0
    industry_growth_rate: float = 0.0
    industry_avg_roe: float = 0.0
    key_drivers: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    insufficient_data: bool = False


def _guess_industry_by_code(code: str) -> str:
    """根据代码所属常见板块推断行业（简化版，完整推断需要 SW 行业分类）"""
    code = str(code).zfill(6)
    for industry, codes in SECTOR_REPS.items():
        if code in codes:
            return industry
    return ""


class IndustryAnalyzer:
    """行业结构分析器"""

    def __init__(self, years: int = 5):
        self.years = years
        self.market = MarketData()

    def _fetch_industry_data(self, codes: List[str]) -> List[Dict]:
        """批量获取行业内公司的基础数据（营收 + 市值）"""
        # 用实时行情获取市值
        rt = self.market.fetch_realtime(codes)
        # 用利润表获取营收（并发获取）
        from stock_researcher.data_batch import fetch_batch_concurrent
        from stock_researcher.data_financial_statements import fetch_income_statement, filter_recent_n_years

        def _get_one_income(code):
            try:
                inc = filter_recent_n_years(fetch_income_statement(code, 2), 2)
                if inc:
                    return inc
            except Exception:
                pass
            return []

        income_map = fetch_batch_concurrent(
            _get_one_income, codes, max_workers=3, sleep_between=0.3, timeout=20
        )

        results: List[Dict] = []
        for code in codes:
            code_str = str(code).zfill(6)
            info = rt.get(code_str, {})
            # 腾讯 mkt_cap 单位是亿元
            market_cap = _safe(info.get("mkt_cap")) * 1e8
            income = income_map.get(code_str, [])
            revenue = _safe(income[0].get("TOTAL_OPERATE_INCOME")) if income else 0
            prev_revenue = _safe(income[1].get("TOTAL_OPERATE_INCOME")) if len(income) > 1 else 0
            if market_cap > 0 or revenue > 0:
                results.append({
                    "code": code_str,
                    "name": info.get("name", ""),
                    "market_cap": market_cap,
                    "revenue": revenue,
                    "prev_revenue": prev_revenue,
                })
        return results

    # ─────────────────────────────────────────────
    # Porter 五力
    # ─────────────────────────────────────────────
    def _calc_porter_5_forces(self, industry_data: List[Dict],
                              target_market_cap: float = 0.0) -> Dict[str, float]:
        """
        计算 Porter 五力（每力 0-5 分，分数越高表示对在位企业越不利）。

        简化版（无供应商/客户集中度数据时用代理指标）:
        - 供应商议价权: 行业平均资产负债率代理（高负债 -> 议价权强）
        - 客户议价权: 行业内营收集中度代理（HHI 低 -> 客户分散 -> 议价权强）
        - 新进入者威胁: 行业平均资产规模门槛（规模大 -> 威胁低）
        - 替代品威胁: 默认中性 3，需外部输入
        - 竞争强度: HHI 指数（HHI 低 -> 竞争激烈）
        """
        forces = {
            "supplier_power": 3.0,
            "buyer_power": 3.0,
            "new_entrant_threat": 3.0,
            "substitute_threat": 3.0,
            "competitive_intensity": 3.0,
        }
        if len(industry_data) < 3:
            return forces

        # HHI（用市值计算）
        caps = [d["market_cap"] for d in industry_data if d["market_cap"] > 0]
        total_cap = sum(caps)
        if total_cap > 0 and len(caps) >= 3:
            shares = [c / total_cap for c in caps]
            hhi = sum(s * s for s in shares) * 10000  # 标准化到 0-10000
            # HHI <1500 低集中度（竞争激烈）；>2500 高集中度
            forces["competitive_intensity"] = max(1, min(5, (1500 - hhi) / 1500 * 5 + 1))
            # 客户议价权（HHI 低 -> 客户分散 -> 议价权强 -> 不利企业）
            forces["buyer_power"] = max(1, min(5, (1500 - hhi) / 1500 * 5 + 1))

        # 新进入者威胁：行业平均资产规模
        avg_cap = total_cap / max(len(caps), 1) if caps else 0
        # 100 亿以下 -> 威胁高；1000 亿以上 -> 威胁低
        if avg_cap < 1e10:
            forces["new_entrant_threat"] = 4.5
        elif avg_cap < 5e10:
            forces["new_entrant_threat"] = 3.5
        elif avg_cap < 1e11:
            forces["new_entrant_threat"] = 2.5
        else:
            forces["new_entrant_threat"] = 1.5

        return forces

    def _calc_hhi(self, industry_data: List[Dict]) -> float:
        """HHI 指数"""
        caps = [d["market_cap"] for d in industry_data if d["market_cap"] > 0]
        total = sum(caps)
        if total <= 0 or len(caps) < 2:
            return 0
        return sum((c / total) ** 2 for c in caps) * 10000

    def _calc_industry_growth(self, industry_data: List[Dict]) -> float:
        """行业营收增长率（中位数）"""
        growths = []
        for d in industry_data:
            if d["prev_revenue"] > 0 and d["revenue"] > 0:
                growths.append((d["revenue"] / d["prev_revenue"] - 1) * 100)
        if not growths:
            return 0
        growths.sort()
        n = len(growths)
        return growths[n // 2]  # 中位数

    def _determine_lifecycle(self, growth_rate: float, avg_roe: float) -> str:
        """判断行业生命周期（数据不足时默认成熟期，不轻易判衰退）"""
        if growth_rate == 0:
            # 无增长数据时默认成熟期（避免误判）
            return "成熟"
        if growth_rate > 20 and avg_roe > 15:
            return "新兴"
        if growth_rate > 10:
            return "成长"
        if growth_rate > 3:
            return "成熟"
        if growth_rate > -5:
            return "成熟"  # 微负增长仍视为成熟期
        return "衰退"

    # ─────────────────────────────────────────────
    # 主入口
    # ─────────────────────────────────────────────
    def analyze(self, code: str, industry: str = "",
                industry_data: Optional[List[Dict]] = None) -> IndustryResult:
        """
        Args:
            code: 股票代码（用于推断行业）
            industry: 指定行业名（如 "白酒"）；空则按代码推断
            industry_data: 预取的行业内公司数据；None 时自动获取
        """
        # 推断行业
        if not industry:
            industry = _guess_industry_by_code(code)
        if not industry or industry not in SECTOR_REPS:
            return IndustryResult(code=code, industry=industry or "未识别",
                                  insufficient_data=True)

        # 获取行业数据
        if industry_data is None:
            codes = SECTOR_REPS[industry]
            try:
                industry_data = self._fetch_industry_data(codes)
            except Exception:
                industry_data = []

        if len(industry_data) < 3:
            return IndustryResult(code=code, industry=industry,
                                  insufficient_data=True,
                                  risks=["行业数据不足，无法计算 HHI/五力"])

        # Porter 五力
        forces = self._calc_porter_5_forces(industry_data)

        # HHI
        hhi = self._calc_hhi(industry_data)

        # 行业增长率
        growth_rate = self._calc_industry_growth(industry_data)

        # 行业平均 ROE（简化：用营收/市值代理，完整版需取 ROE）
        avg_roe = 12.0  # 默认值，实际可扩展批量获取 ROE

        # 生命周期
        lifecycle = self._determine_lifecycle(growth_rate, avg_roe)

        # 行业吸引力评分（五力反向加权 + 增长率 + 集中度合理）
        # 五力越低（对在位企业越有利）-> 分数越高
        avg_force = sum(forces.values()) / len(forces)
        force_score = (5 - avg_force) / 5 * 100
        # 增长率 >15% 满分；<0% 低分
        growth_score = max(0, min(100, 50 + growth_rate * 3))
        # HHI 1500-2500 为合理集中度（既不垄断也不过度竞争）
        if 1500 <= hhi <= 2500:
            hhi_score = 80
        elif hhi < 1500:
            hhi_score = 50  # 过度竞争
        else:
            hhi_score = 60  # 高度集中，但可能面临反垄断

        # 生命周期调整
        lifecycle_adj = {"新兴": 1.1, "成长": 1.05, "成熟": 1.0, "衰退": 0.85}.get(lifecycle, 1.0)

        score = (force_score * 0.4 + growth_score * 0.4 + hhi_score * 0.2) * lifecycle_adj
        score = max(0, min(100, score))

        # 关键驱动因素与风险
        key_drivers: List[str] = []
        risks: List[str] = []
        if growth_rate > 10:
            key_drivers.append(f"行业营收增长 {growth_rate:.1f}%（高于 GDP 增速）")
        elif growth_rate < 0:
            risks.append(f"行业营收负增长 {growth_rate:.1f}%（行业收缩）")
        if hhi > 2500:
            key_drivers.append(f"行业集中度高（HHI={hhi:.0f}），龙头议价能力强")
        elif hhi < 1000:
            risks.append(f"行业过度分散（HHI={hhi:.0f}），竞争激烈")
        if forces["new_entrant_threat"] < 2.5:
            key_drivers.append("行业进入门槛高，新进入者威胁低")
        elif forces["new_entrant_threat"] > 3.5:
            risks.append("行业进入门槛低，新进入者威胁高")
        if lifecycle == "衰退":
            risks.append("行业处于衰退期")
        elif lifecycle == "新兴":
            key_drivers.append("行业处于新兴期，增长潜力大")

        return IndustryResult(
            code=code,
            industry=industry,
            attractiveness_score=round(score, 1),
            lifecycle_stage=lifecycle,
            porter_5_forces={k: round(v, 2) for k, v in forces.items()},
            hhi=round(hhi, 1),
            industry_growth_rate=round(growth_rate, 2),
            industry_avg_roe=round(avg_roe, 2),
            key_drivers=key_drivers,
            risks=risks,
            insufficient_data=False,
        )

    @staticmethod
    def format_report(result: IndustryResult) -> str:
        if result.insufficient_data:
            return f"【{result.code}】行业分析（{result.industry}）：数据不足，跳过"
        labels = {
            "supplier_power": "供应商议价权",
            "buyer_power": "客户议价权",
            "new_entrant_threat": "新进入者威胁",
            "substitute_threat": "替代品威胁",
            "competitive_intensity": "竞争强度",
        }
        hhi_label = "高度集中" if result.hhi > 2500 else "适度集中" if result.hhi > 1500 else "分散"
        lines = [
            f"【{result.code}】行业分析 - {result.industry}",
            f"■ 行业吸引力: {result.attractiveness_score}/100",
            f"■ 生命周期: {result.lifecycle_stage}",
            f"■ 行业增长率: {result.industry_growth_rate}%",
            f"■ HHI 指数: {result.hhi}（{hhi_label}）",
            "",
            "■ Porter 五力（分数越低越有利于在位企业）:",
        ]
        for k, v in result.porter_5_forces.items():
            lines.append(f"  • {labels.get(k, k)}: {v}/5")
        if result.key_drivers:
            lines.append("")
            lines.append("■ 关键驱动因素:")
            for d in result.key_drivers:
                lines.append(f"  • {d}")
        if result.risks:
            lines.append("")
            lines.append("■ 风险:")
            for r in result.risks:
                lines.append(f"  • {r}")
        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/value_investing_decision_integration.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 价值投资决策整合（v5.0 新增）⭐
#
# 整合 6 个价值投资子模块 + 量化因子，输出最终投资决策。
#
# 加权融合（数据完整时）:
# | 模块          | 权重 | 评分来源                          |
# |---------------|------|-----------------------------------|
# | DCF 估值      | 25%  | 安全边际映射到 0-100              |
# | 护城河        | 20%  | moat.MoatAnalyzer.moat_score      |
# | 财务健康      | 15%  | financial_health.score            |
# | 管理层        | 15%  | management.score                  |
# | 行业吸引力    | 15%  | industry_analysis.attractiveness   |
# | 量化因子      | 10%  | factor_analysis composite          |
#
# verdict 映射:
# - ≥80 强烈买入 / ≥65 买入 / ≥50 持有 / ≥35 卖出 / <35 强烈卖出
#
# confidence = 数据完整度（6 模块可用比例）× 信号一致性（6 模块方向同意度）
#
# 输出: DecisionReport(verdict, confidence, fair_value_range, margin_of_safety,
# weighted_score, breakdown, strengths, risks, catalysts, narrative)
# """

from stock_researcher.data_financial_statements import fetch_all_financials


@dataclass
class DecisionReport:
    """价值投资决策报告"""
    code: str
    name: str = ""
    verdict: str = "持有"               # 强烈买入/买入/持有/卖出/强烈卖出
    confidence: float = 0.0             # 0-100
    weighted_score: float = 0.0         # 0-100
    fair_value_range: tuple = (0.0, 0.0, 0.0)  # (low, mid, high)
    margin_of_safety: float = 0.0       # 百分比
    current_price: float = 0.0
    breakdown: Dict[str, Dict] = field(default_factory=dict)  # 各模块评分明细
    strengths: List[str] = field(default_factory=list)
    risks: List[str] = field(default_factory=list)
    catalysts: List[str] = field(default_factory=list)
    narrative: str = ""
    insufficient_data: bool = False
    raw_results: Dict = field(default_factory=dict)


class ValueInvestingDecision:
    """价值投资决策整合器"""

    # 6 模块权重
    WEIGHTS = {
        "dcf": 0.25,
        "moat": 0.20,
        "financial_health": 0.15,
        "management": 0.15,
        "industry": 0.15,
        "factor": 0.10,
    }

    def __init__(self, years: int = 5):
        self.years = years
        self.moat_analyzer = MoatAnalyzer(years=years)
        self.health_checker = FinancialHealthChecker(years=years)
        self.dcf_valuator = DCFValuation(forecast_years=5)
        self.mgmt_assessor = ManagementAssessment(years=years)
        self.industry_analyzer = IndustryAnalyzer(years=years)
        self.market = MarketData()

    # ─────────────────────────────────────────────
    # DCF 安全边际 -> 0-100 评分
    # ─────────────────────────────────────────────
    @staticmethod
    def _dcf_to_score(dcf: DCFResult) -> Optional[float]:
        if dcf.insufficient_data or dcf.intrinsic_value_per_share <= 0:
            return None
        # 安全边际 >50% 满分；<0% 严重高估
        m = dcf.margin_of_safety_pct
        if m > 50:
            return 100
        elif m > 30:
            return 90
        elif m > 10:
            return 70
        elif m > -10:
            return 50
        elif m > -30:
            return 30
        else:
            return 10

    # ─────────────────────────────────────────────
    # 因子评分（简化版，避免循环依赖）
    # ─────────────────────────────────────────────
    def _calc_factor_score(self, code: str, financials: dict) -> Optional[float]:
        """
        简化版因子评分：从财务指标提取 ROE/毛利率/营收增长等打分。
        完整版调用 quantitative.factor_analysis，但为避免循环依赖此处用简化版。
        """
        indicators = financials.get("indicators", [])
        if not indicators:
            return None
        ind = indicators[0] if isinstance(indicators, list) and indicators else {}
        roe = float(ind.get("ROE") or ind.get("ROEJQ") or 0)
        gm = float(ind.get("GROSS_PROFIT_RATIO") or ind.get("XSJLL") or 0)
        # 简化评分
        roe_score = max(0, min(100, roe * 4))
        gm_score = max(0, min(100, (gm - 10) / 30 * 100))
        return roe_score * 0.5 + gm_score * 0.5

    # ─────────────────────────────────────────────
    # 信号一致性（各模块方向同意度）
    # ─────────────────────────────────────────────
    @staticmethod
    def _signal_agreement(breakdown: Dict) -> float:
        """
        计算 6 模块信号一致性。
        每个模块方向: >65 看多 (+1), 35-65 中性 (0), <35 看空 (-1)
        一致性 = |Σdirection| / n（1 = 完全一致，0 = 完全分歧）
        """
        n = 0
        sum_dir = 0
        for k, v in breakdown.items():
            score = v.get("score")
            if score is None:
                continue
            n += 1
            if score >= 65:
                sum_dir += 1
            elif score < 35:
                sum_dir -= 1
        if n == 0:
            return 0
        return abs(sum_dir) / n

    # ─────────────────────────────────────────────
    # 主入口
    # ─────────────────────────────────────────────
    def analyze(self, code: str,
                current_price: float = 0.0,
                shares_outstanding: float = 0.0,
                market_cap: float = 0.0,
                stock_returns: Optional[List[float]] = None,
                benchmark_returns: Optional[List[float]] = None,
                financials: Optional[dict] = None) -> DecisionReport:
        """
        执行完整价值投资决策整合分析。

        Args:
            code: 股票代码
            current_price: 现价（用于 DCF 安全边际）
            shares_outstanding: 总股本
            market_cap: 市值
            stock_returns / benchmark_returns: 用于 WACC beta
            financials: 预取的财务数据；None 时自动一次性获取
        """
        # 获取现价（如果未提供）
        if current_price <= 0:
            try:
                rt = self.market.fetch_realtime([code])
                info = rt.get(str(code).zfill(6), {})
                current_price = float(info.get("price", 0))
                if market_cap <= 0:
                    # 腾讯 mkt_cap 字段单位是亿元（实测茅台 ~16218 亿）
                    market_cap = float(info.get("mkt_cap", 0)) * 1e8
                name = info.get("name", "")
            except Exception:
                name = ""
        else:
            name = ""

        # 一次性获取所有财务数据（避免重复网络请求）
        if financials is None:
            financials = fetch_all_financials(code, self.years)

        # 并行执行 6 模块分析（实际上 Python GIL 下顺序执行，但模块内部已并发获取数据）
        # 护城河
        try:
            moat_result = self.moat_analyzer.analyze(code, financials=financials)
        except Exception as e:
            moat_result = MoatResult(code=code, insufficient_data=True,
                                     evidence=[f"护城河分析失败: {e}"])

        # 财务健康
        try:
            health_result = self.health_checker.check(code, market_cap=market_cap,
                                                     financials=financials)
        except Exception as e:
            health_result = HealthResult(code=code, insufficient_data=True,
                                         evidence=[f"财务健康检查失败: {e}"])

        # DCF
        try:
            dcf_result = self.dcf_valuator.valuate(
                code, current_price=current_price,
                shares_outstanding=shares_outstanding,
                market_cap=market_cap,
                stock_returns=stock_returns,
                benchmark_returns=benchmark_returns,
                financials=financials,
            )
        except Exception as e:
            dcf_result = DCFResult(code=code, insufficient_data=True, error=str(e))

        # 管理层
        try:
            mgmt_result = self.mgmt_assessor.assess(code, financials=financials)
        except Exception as e:
            mgmt_result = ManagementResult(code=code, insufficient_data=True,
                                           evidence=[f"管理层评估失败: {e}"])

        # 行业
        try:
            industry_result = self.industry_analyzer.analyze(code)
        except Exception as e:
            industry_result = IndustryResult(code=code, insufficient_data=True)

        # 因子评分
        factor_score = self._calc_factor_score(code, financials)

        # 各模块 0-100 评分
        scores: Dict[str, Optional[float]] = {
            "dcf": self._dcf_to_score(dcf_result),
            "moat": moat_result.moat_score if not moat_result.insufficient_data else None,
            "financial_health": health_result.score if not health_result.insufficient_data else None,
            "management": mgmt_result.score if not mgmt_result.insufficient_data else None,
            "industry": industry_result.attractiveness_score if not industry_result.insufficient_data else None,
            "factor": factor_score,
        }

        # 加权求和（仅用可用维度归一化）
        available = {k: v for k, v in scores.items() if v is not None}
        if not available:
            return DecisionReport(code=code, name=name, insufficient_data=True,
                                  narrative="所有 6 个模块均无数据，无法做出决策")

        weight_sum = sum(self.WEIGHTS[k] for k in available)
        weighted_score = sum(self.WEIGHTS[k] * available[k] for k in available) / max(weight_sum, 1e-9)

        # 数据完整度
        completeness = len(available) / len(self.WEIGHTS)
        # 信号一致性
        breakdown_dict = {k: {"score": v, "weight": self.WEIGHTS[k]} for k, v in available.items()}
        agreement = self._signal_agreement(breakdown_dict)
        # confidence = 完整度 × 一致性
        confidence = completeness * agreement * 100

        # verdict
        if weighted_score >= 80:
            verdict = "强烈买入"
        elif weighted_score >= 65:
            verdict = "买入"
        elif weighted_score >= 50:
            verdict = "持有"
        elif weighted_score >= 35:
            verdict = "卖出"
        else:
            verdict = "强烈卖出"

        # 公允价值区间
        fair_range = dcf_result.fair_value_range if not dcf_result.insufficient_data else (0, 0, 0)
        # 按 confidence 收窄区间
        if confidence > 0 and fair_range[1] > 0:
            mid = fair_range[1]
            shrink = max(0.5, confidence / 100)  # confidence 越高区间越窄
            low = mid * (1 - (mid - fair_range[0]) / mid * shrink) if mid > 0 else 0
            high = mid * (1 + (fair_range[2] - mid) / mid * shrink) if mid > 0 else 0
            fair_range = (round(low, 2), round(mid, 2), round(high, 2))

        margin = dcf_result.margin_of_safety_pct if not dcf_result.insufficient_data else 0

        # 优势 / 风险 / 催化剂
        strengths: List[str] = []
        risks: List[str] = []
        catalysts: List[str] = []

        if scores["moat"] and scores["moat"] >= 70:
            strengths.append(f"护城河稳固（{moat_result.moat_type}，{scores['moat']}分）")
        elif scores["moat"] and scores["moat"] < 40:
            risks.append(f"护城河薄弱（{scores['moat']}分）")

        if scores["financial_health"] and scores["financial_health"] >= 75:
            strengths.append(f"财务健康优秀（{health_result.grade}级）")
        elif scores["financial_health"] and scores["financial_health"] < 50:
            risks.append(f"财务健康堪忧（{health_result.grade}级）")
        if health_result.red_flags:
            risks.extend(health_result.red_flags[:3])  # 最多取 3 条

        if scores["dcf"] and scores["dcf"] >= 70:
            strengths.append(f"估值有吸引力（安全边际 {margin:.1f}%）")
        elif scores["dcf"] and scores["dcf"] < 40:
            risks.append(f"估值偏高（安全边际 {margin:.1f}%）")

        if scores["management"] and scores["management"] >= 70:
            strengths.append(f"管理层质量 {mgmt_result.verdict}（{scores['management']}分）")
        elif scores["management"] and scores["management"] < 50:
            risks.append(f"管理层质量堪忧（{mgmt_result.verdict}）")

        if scores["industry"] and scores["industry"] >= 70:
            catalysts.append(f"行业处于{industry_result.lifecycle_stage}期，吸引力强")
        elif scores["industry"] and scores["industry"] < 40:
            risks.append(f"行业吸引力弱（{industry_result.lifecycle_stage}期）")
        if industry_result.key_drivers:
            catalysts.extend(industry_result.key_drivers[:2])

        # 推演叙述
        narrative_parts: List[str] = []
        narrative_parts.append(f"综合 {len(available)}/6 模块分析，{code} 加权评分 {weighted_score:.1f}/100，")
        narrative_parts.append(f"数据完整度 {completeness*100:.0f}%，信号一致性 {agreement*100:.0f}%，")
        narrative_parts.append(f"整体置信度 {confidence:.0f}/100。")
        if verdict in ("强烈买入", "买入"):
            narrative_parts.append(f"基于 DCF 公允价值区间 ¥{fair_range[0]}-{fair_range[2]}，现价 ¥{current_price}，")
            narrative_parts.append(f"安全边际 {margin:.1f}%。")
            if strengths:
                narrative_parts.append(f"主要优势：{'; '.join(strengths[:2])}。")
        elif verdict == "持有":
            narrative_parts.append("估值基本合理，建议持有等待催化剂。")
        else:
            narrative_parts.append("估值偏高或基本面存在隐忧，建议谨慎。")
            if risks:
                narrative_parts.append(f"主要风险：{'; '.join(risks[:2])}。")

        return DecisionReport(
            code=code,
            name=name,
            verdict=verdict,
            confidence=round(confidence, 1),
            weighted_score=round(weighted_score, 1),
            fair_value_range=fair_range,
            margin_of_safety=round(margin, 1),
            current_price=current_price,
            breakdown={k: {"score": v, "weight": self.WEIGHTS[k]}
                       for k, v in available.items()},
            strengths=strengths,
            risks=risks,
            catalysts=catalysts,
            narrative="".join(narrative_parts),
            insufficient_data=False,
            raw_results={
                "moat": moat_result.__dict__,
                "health": health_result.__dict__,
                "dcf": dcf_result.__dict__,
                "management": mgmt_result.__dict__,
                "industry": industry_result.__dict__,
            },
        )

    @staticmethod
    def format_report(result: DecisionReport) -> str:
        """格式化输出报告（文本 + 末尾 JSON 段）"""
        if result.insufficient_data:
            return f"【{result.code}】价值投资决策：数据不足，跳过\n原因: {result.narrative}"
        labels = {
            "dcf": "DCF 估值",
            "moat": "护城河",
            "financial_health": "财务健康",
            "management": "管理层",
            "industry": "行业吸引力",
            "factor": "量化因子",
        }
        lines = [
            f"【{result.code} {result.name}】价值投资决策 - {result.verdict}",
            f"■ 加权评分: {result.weighted_score}/100   置信度: {result.confidence}/100",
            f"■ 现价: ¥{result.current_price}   公允价值区间: ¥{result.fair_value_range[0]} - ¥{result.fair_value_range[2]}",
            f"■ 安全边际: {result.margin_of_safety}%",
            "",
            "■ 6 模块评分明细:",
        ]
        for k, v in result.breakdown.items():
            score = v.get("score", 0)
            weight = v.get("weight", 0)
            lines.append(f"  • {labels.get(k, k)}: {score}/100（权重 {weight*100:.0f}%）")
        if result.strengths:
            lines.append("")
            lines.append("■ ✅ 核心优势:")
            for s in result.strengths:
                lines.append(f"  • {s}")
        if result.risks:
            lines.append("")
            lines.append("■ ⚠️ 主要风险:")
            for r in result.risks:
                lines.append(f"  • {r}")
        if result.catalysts:
            lines.append("")
            lines.append("■ 🚀 催化剂:")
            for c in result.catalysts:
                lines.append(f"  • {c}")
        lines.append("")
        lines.append("■ 推演叙述:")
        lines.append(f"  {result.narrative}")
        # 末尾追加机器可读 JSON 段
        lines.append("")
        lines.append("<!-- JSON_START")
        json_payload = {
            "code": result.code,
            "name": result.name,
            "verdict": result.verdict,
            "weighted_score": result.weighted_score,
            "confidence": result.confidence,
            "current_price": result.current_price,
            "fair_value_range": list(result.fair_value_range),
            "margin_of_safety": result.margin_of_safety,
            "breakdown": result.breakdown,
            "strengths": result.strengths,
            "risks": result.risks,
            "catalysts": result.catalysts,
        }
        lines.append(json.dumps(json_payload, ensure_ascii=False, indent=2))
        lines.append("JSON_END -->")
        return "\n".join(lines)
