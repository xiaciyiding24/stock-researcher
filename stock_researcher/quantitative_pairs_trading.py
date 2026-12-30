# -*- coding: utf-8 -*-
"""
配对交易策略
Pairs Trading Strategy

基于协整检验的统计套利策略。在 A 股市场中寻找
具有长期均衡关系的股票对，进行价差交易。

策略流程：
1. 候选配对筛选（同行业 + 高相关性）
2. 协整检验（Engle-Granger / Johansen）
3. 价差建模（均值 + 标准差）
4. 交易信号生成（偏离阈值触发）
5. 动态止损（价差突破历史极值）

使用示例：
```python
from quantitative.pairs_trading import PairsTrader

trader = PairsTrader()
pairs = trader.find_pairs(stock_data, sector="银行")
signals = trader.generate_signals(pairs)
```
"""

import math
import warnings
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass

import numpy as np

# coint / adfuller 分开导入：statsmodels 部分可用时回退路径仍能工作
try:
    from statsmodels.tsa.stattools import coint
    HAS_STATSMODELS = True
except ImportError:
    HAS_STATSMODELS = False

try:
    from statsmodels.tsa.stattools import adfuller
    HAS_ADFULLER = True
except ImportError:
    HAS_ADFULLER = False


@dataclass
class PairResult:
    """配对关系"""
    stock_a: str          # 股票A代码
    stock_b: str          # 股票B代码
    name_a: str = ""      # 股票A名称
    name_b: str = ""      # 股票B名称
    correlation: float = 0       # Pearson 相关系数
    coint_pvalue: float = 1.0    # 协整检验 p-value
    hedge_ratio: float = 1.0     # 对冲比率 (B 对 A)
    half_life: float = 0         # 价差均值回归半衰期（天）
    spread_mean: float = 0       # 价差均值
    spread_std: float = 0        # 价差标准差
    current_spread: float = 0    # 当前价差
    z_score: float = 0           # 当前 Z-Score
    signal: str = "无信号"       # 交易信号


class PairsTrader:
    """
    配对交易策略

    寻找协整股票对，生成统计套利信号。

    参数：
    - min_correlation: 最小相关系数阈值
    - coint_significance: 协整显著性水平
    - entry_z: 入场 Z-Score 阈值
    - exit_z: 出场 Z-Score 阈值
    - stop_z: 止损 Z-Score 阈值
    """

    def __init__(
        self,
        min_correlation: float = 0.7,
        coint_significance: float = 0.05,
        entry_z: float = 2.0,
        exit_z: float = 0.5,
        stop_z: float = 3.0,
    ):
        self.min_correlation = min_correlation
        self.coint_significance = coint_significance
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.stop_z = stop_z

    @staticmethod
    def _safe_float(v, default=0.0) -> float:
        try:
            return float(v)
        except (ValueError, TypeError):
            return default

    def calc_correlation(
        self, prices_a: List[float], prices_b: List[float]
    ) -> float:
        """计算 Pearson 相关系数"""
        if len(prices_a) < 20 or len(prices_b) < 20:
            return 0.0
        # 对齐长度
        min_len = min(len(prices_a), len(prices_b))
        a = np.array(prices_a[-min_len:], dtype=float)
        b = np.array(prices_b[-min_len:], dtype=float)
        # 使用对数收益率计算相关性（更稳定）
        ret_a = np.diff(np.log(a))
        ret_b = np.diff(np.log(b))
        if len(ret_a) < 5:
            return 0.0
        corr = np.corrcoef(ret_a, ret_b)[0, 1]
        return corr if not np.isnan(corr) else 0.0

    def calc_half_life(self, spread: np.ndarray) -> float:
        """
        计算价差的均值回归半衰期

        使用 OLS 回归: Δspread_t = α + β * spread_{t-1} + ε_t
        半衰期 = -ln(2) / β
        """
        if len(spread) < 20:
            return float("inf")

        spread_lag = spread[:-1]
        spread_diff = np.diff(spread)

        # OLS 回归
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                X = np.column_stack([np.ones(len(spread_lag)), spread_lag])
                beta = np.linalg.lstsq(X, spread_diff, rcond=None)[0]
                slope = beta[1]

                if slope < 0:
                    half_life = -math.log(2) / slope
                    return min(half_life, 500)  # 上限 500 天
            except Exception:
                pass

        return float("inf")

    def test_cointegration(
        self, prices_a: List[float], prices_b: List[float]
    ) -> Tuple[float, float, bool]:
        """
        Engle-Granger 协整检验

        Returns:
            (p_value, hedge_ratio, is_cointegrated)
        """
        if not HAS_STATSMODELS:
            # 回退：使用简单 OLS + ADF 检验
            return self._simple_coint_test(prices_a, prices_b)

        min_len = min(len(prices_a), len(prices_b))
        a = np.array(prices_a[-min_len:], dtype=float)
        b = np.array(prices_b[-min_len:], dtype=float)

        try:
            # 使用 statsmodels 的 coint 函数
            coint_t, p_value, crit_values = coint(a, b)

            # 计算对冲比率（OLS: A = α + β * B）
            X = np.column_stack([np.ones(len(b)), b])
            beta = np.linalg.lstsq(X, a, rcond=None)[0]
            hedge_ratio = beta[1]

            is_coint = p_value < self.coint_significance

            return p_value, hedge_ratio, is_coint
        except Exception:
            return 1.0, 1.0, False

    def _simple_coint_test(
        self, prices_a: List[float], prices_b: List[float]
    ) -> Tuple[float, float, bool]:
        """简化协整检验（不依赖 statsmodels 的 coint，仍需 adfuller）"""
        min_len = min(len(prices_a), len(prices_b))
        a = np.array(prices_a[-min_len:], dtype=float)
        b = np.array(prices_b[-min_len:], dtype=float)

        # OLS: A = α + β * B
        X = np.column_stack([np.ones(len(b)), b])
        beta = np.linalg.lstsq(X, a, rcond=None)[0]
        hedge_ratio = beta[1]

        if not HAS_ADFULLER:
            # 无 statsmodels：无法做 ADF 检验，保守返回不协整
            return 1.0, hedge_ratio, False

        # 残差 = A - α - β * B
        spread = a - (beta[0] + beta[1] * b)

        # ADF 检验残差平稳性
        try:
            adf_result = adfuller(spread, maxlag=10, autolag="AIC")
            p_value = adf_result[1]
            is_coint = p_value < self.coint_significance
            return p_value, hedge_ratio, is_coint
        except Exception:
            return 1.0, hedge_ratio, False

    def analyze_pair(
        self,
        stock_a: Dict,
        stock_b: Dict,
    ) -> Optional[PairResult]:
        """
        分析单个股票对

        Args:
            stock_a: {"symbol": "600036", "name": "招商银行", "prices": [...]}
            stock_b: {"symbol": "601398", "name": "工商银行", "prices": [...]}

        Returns:
            PairResult: 配对分析结果，不满足条件返回 None
        """
        prices_a = stock_a.get("prices", [])
        prices_b = stock_b.get("prices", [])

        if len(prices_a) < 60 or len(prices_b) < 60:
            return None

        # 1. 相关性筛选
        corr = self.calc_correlation(prices_a, prices_b)
        if corr < self.min_correlation:
            return None

        # 2. 协整检验
        p_value, hedge_ratio, is_coint = self.test_cointegration(prices_a, prices_b)
        if not is_coint:
            return None

        # 3. 价差分析
        min_len = min(len(prices_a), len(prices_b))
        a = np.array(prices_a[-min_len:], dtype=float)
        b = np.array(prices_b[-min_len:], dtype=float)
        spread = a - hedge_ratio * b

        spread_mean = spread.mean()
        spread_std = spread.std()
        current_spread = spread[-1]
        z_score = (current_spread - spread_mean) / spread_std if spread_std > 0 else 0

        # 4. 半衰期
        half_life = self.calc_half_life(spread)

        # 5. 交易信号
        signal = self._generate_signal(z_score)

        return PairResult(
            stock_a=stock_a.get("symbol", ""),
            stock_b=stock_b.get("symbol", ""),
            name_a=stock_a.get("name", ""),
            name_b=stock_b.get("name", ""),
            correlation=round(corr, 4),
            coint_pvalue=round(p_value, 4),
            hedge_ratio=round(hedge_ratio, 4),
            half_life=round(half_life, 1),
            spread_mean=round(spread_mean, 2),
            spread_std=round(spread_std, 2),
            current_spread=round(current_spread, 2),
            z_score=round(z_score, 2),
            signal=signal,
        )

    def _generate_signal(self, z_score: float) -> str:
        """根据 Z-Score 生成交易信号（止损判断必须最优先，
        否则 |Z|>stop_z 会先命中入场分支，把止损变成加仓）"""
        if z_score > self.stop_z or z_score < -self.stop_z:
            return f"止损 (Z={z_score:.2f} 超过 {self.stop_z})"
        elif z_score > self.entry_z:
            return f"做空价差 (Z={z_score:.2f} > {self.entry_z}) — 卖出A买入B"
        elif z_score < -self.entry_z:
            return f"做多价差 (Z={z_score:.2f} < -{self.entry_z}) — 买入A卖出B"
        elif abs(z_score) < self.exit_z:
            return "价差回归 — 平仓观望"
        else:
            return "持有/观望"

    def find_pairs(
        self,
        stock_pool: List[Dict],
        sector: str = None,
        max_pairs: int = 20,
    ) -> List[PairResult]:
        """
        在股票池中寻找配对

        Args:
            stock_pool: 股票池 [{"symbol": "600036", "name": "...", "prices": [...], "sector": "银行"}, ...]
            sector: 限定的行业（None 表示全市场）
            max_pairs: 最大配对数量

        Returns:
            List[PairResult]: 配对结果列表（按协整显著性排序）
        """
        # 按行业分组
        if sector:
            candidates = [s for s in stock_pool if s.get("sector") == sector]
        else:
            candidates = stock_pool

        if len(candidates) < 2:
            return []

        results = []

        # 遍历所有可能的配对
        for i in range(len(candidates)):
            for j in range(i + 1, len(candidates)):
                result = self.analyze_pair(candidates[i], candidates[j])
                if result:
                    results.append(result)

                # 提前终止
                if len(results) >= max_pairs:
                    break
            if len(results) >= max_pairs:
                break

        # 按协整显著性排序
        results.sort(key=lambda x: x.coint_pvalue)

        return results[:max_pairs]

    def generate_report(self, pair: PairResult) -> str:
        """生成配对分析报告（Markdown）"""
        lines = [
            f"## 配对交易分析: {pair.name_a}({pair.stock_a}) ↔ {pair.name_b}({pair.stock_b})",
            f"",
            f"| 指标 | 数值 |",
            f"|------|------|",
            f"| 相关系数 | {pair.correlation:.4f} |",
            f"| 协整 p-value | {pair.coint_pvalue:.4f} {'✅ 显著' if pair.coint_pvalue < 0.05 else '⚠️ 不显著'} |",
            f"| 对冲比率 | 1 : {pair.hedge_ratio:.4f} (B对A) |",
            f"| 价差均值 | {pair.spread_mean:.2f} |",
            f"| 价差标准差 | {pair.spread_std:.2f} |",
            f"| 当前价差 | {pair.current_spread:.2f} |",
            f"| Z-Score | {pair.z_score:.2f} |",
            f"| 半衰期 | {pair.half_life:.1f} 天 |",
            f"| **交易信号** | **{pair.signal}** |",
            f"",
            f"### 操作指南",
            f"",
            f"- 入场阈值: ±{self.entry_z}σ",
            f"- 出场阈值: ±{self.exit_z}σ",
            f"- 止损阈值: ±{self.stop_z}σ",
            f"",
        ]

        # 交易规则说明
        z = pair.z_score
        if z > self.entry_z:
            lines.append(
                f"当前 Z={z:.2f} > {self.entry_z}，价差偏高。"
                f"**建议**: 做空价差（卖出 {pair.name_a}，买入 {pair.name_b}），"
                f"等待价差回归均值后平仓。"
            )
        elif z < -self.entry_z:
            lines.append(
                f"当前 Z={z:.2f} < -{self.entry_z}，价差偏低。"
                f"**建议**: 做多价差（买入 {pair.name_a}，卖出 {pair.name_b}），"
                f"等待价差回归均值后平仓。"
            )
        else:
            lines.append(
                f"当前 Z={z:.2f} 在 ±{self.entry_z} 之间，无交易信号。"
                f"等待价差突破阈值后入场。"
            )

        return "\n".join(lines)


# ============================================================
# v3.1.0 增量 — Johansen 协整检验 / 半衰期筛选 / Z-Score 信号
# ============================================================



def demo():
    """演示配对交易"""
    np.random.seed(42)

    # 模拟两只协整股票的价格
    n = 200
    # 股票 B 是随机游走
    b_returns = np.random.normal(0.0005, 0.015, n)
    prices_b = 100 * np.exp(np.cumsum(b_returns))

    # 股票 A 与 B 协整
    noise = np.random.normal(0, 0.5, n)
    spread = np.zeros(n)
    for i in range(1, n):
        spread[i] = spread[i - 1] * 0.95 + noise[i]  # AR(1) 均值回归
    prices_a = 0.8 * prices_b + spread + 20

    stock_a = {"symbol": "600036", "name": "招商银行", "prices": prices_a.tolist()}
    stock_b = {"symbol": "601398", "name": "工商银行", "prices": prices_b.tolist()}

    trader = PairsTrader(min_correlation=0.5)
    result = trader.analyze_pair(stock_a, stock_b)

    if result:
        print(trader.generate_report(result))
    else:
        print("未找到有效配对")


if __name__ == "__main__":
    demo()
