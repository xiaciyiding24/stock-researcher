# -*- coding: utf-8 -*-
"""
GARCH 波动率预测模型
GARCH Volatility Forecasting Model

基于 arch 库实现 GARCH(1,1) / EGARCH / GJR-GARCH 波动率建模。
适用于 A 股市场的波动率预测和风险管理。

模型说明：
- GARCH(1,1): 标准波动率聚集模型，适合大多数情况
- EGARCH: 非对称波动率模型，捕捉"坏消息冲击 > 好消息冲击"的杠杆效应
- GJR-GARCH: 门限 GARCH，同样捕捉非对称性但更简洁

使用示例：
```python
from quantitative.garch_model import GarchForecaster

forecaster = GarchForecaster()
result = forecaster.forecast(prices, horizon=5)
print(f"未来5日年化波动率预测: {result['forecast_vol']:.2%}")
```
"""

import math
import warnings
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field

import numpy as np

try:
    from arch import arch_model
    HAS_ARCH = True
except ImportError:
    HAS_ARCH = False


@dataclass
class GarchResult:
    """GARCH 模型结果"""
    model_type: str                          # 模型类型: GARCH/EGARCH/GJR-GARCH
    params: Dict[str, float]                 # 模型参数 {omega, alpha, beta, gamma}
    log_likelihood: float                    # 对数似然
    aic: float                               # AIC 信息准则
    bic: float                               # BIC 信息准则
    forecast_vol: List[float]                # 预测波动率（日度，按 horizon）
    forecast_annual_vol: float              # 年化预测波动率
    current_vol: float                       # 当前条件波动率
    long_run_vol: float                      # 长期无条件波动率
    half_life: float                         # 波动率半衰期（天）
    convergence_ok: bool = True              # 模型是否收敛
    metadata: Dict = field(default_factory=dict)


class GarchForecaster:
    """
    GARCH 波动率预测器

    使用 GARCH 族模型对价格收益率序列建模，
    预测未来 N 日的波动率。

    参数：
    - default_model: 默认 GARCH 类型
    - auto_select: 是否自动选择最佳模型（基于 AIC）
    """

    # 模型类型说明
    MODEL_TYPES = {
        "GARCH": "标准 GARCH(1,1) — 对称波动率聚集",
        "EGARCH": "指数 GARCH — 非对称，捕捉杠杆效应（坏消息冲击更大）",
        "GJR-GARCH": "门限 GARCH — 非对称，负收益率引入额外波动项",
    }

    def __init__(self, default_model: str = "GARCH", auto_select: bool = True):
        if not HAS_ARCH:
            raise ImportError(
                "arch 库未安装。请运行: pip install arch"
            )
        self.default_model = default_model
        self.auto_select = auto_select

    def _calc_returns(self, prices: List[float], log_returns: bool = True) -> np.ndarray:
        """计算收益率序列"""
        prices_arr = np.array(prices, dtype=float)
        if log_returns:
            returns = np.diff(np.log(prices_arr))
        else:
            returns = np.diff(prices_arr) / prices_arr[:-1]
        # 去均值（GARCH 要求均值为 0 的残差）
        returns = returns - returns.mean()
        return returns * 100  # 转换为百分比，提高数值稳定性

    def _fit_garch(
        self,
        returns: np.ndarray,
        model_type: str = "GARCH",
        p: int = 1,
        q: int = 1,
        mean: str = "Zero",
    ) -> Optional[Dict]:
        """拟合单个 GARCH 模型"""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                if model_type == "EGARCH":
                    model = arch_model(
                        returns, mean=mean, vol="EGARCH", p=p, q=q,
                        dist="normal"
                    )
                elif model_type == "GJR-GARCH":
                    model = arch_model(
                        returns, mean=mean, vol="GARCH", p=p, q=q,
                        o=1, dist="normal"  # o=1 adds the asymmetry term
                    )
                else:
                    model = arch_model(
                        returns, mean=mean, vol="GARCH", p=p, q=q,
                        dist="normal"
                    )

                result = model.fit(disp="off", show_warning=False)

                return {
                    "model": model,
                    "result": result,
                    "aic": result.aic,
                    "bic": result.bic,
                    "log_likelihood": result.loglikelihood,
                    "params": dict(result.params),
                    "converged": result.convergence_flag == 0,
                }
            except Exception:
                return None

    def _select_best_model(self, returns: np.ndarray) -> Tuple[str, Dict]:
        """自动选择最佳 GARCH 模型（最小 AIC）"""
        candidates = ["GARCH", "EGARCH"]
        best_fit = None
        best_aic = float("inf")
        best_type = "GARCH"

        for model_type in candidates:
            fit_result = self._fit_garch(returns, model_type=model_type)
            if fit_result and fit_result["converged"]:
                if fit_result["aic"] < best_aic:
                    best_aic = fit_result["aic"]
                    best_fit = fit_result
                    best_type = model_type

        if best_fit is None:
            # 回退到标准 GARCH
            best_fit = self._fit_garch(returns, model_type="GARCH")
            best_type = "GARCH"

        return best_type, best_fit

    def forecast(
        self,
        prices: List[float],
        horizon: int = 5,
        model_type: str = None,
        log_returns: bool = True,
    ) -> GarchResult:
        """
        预测未来波动率

        Args:
            prices: 历史价格序列（至少需要 50 个数据点）
            horizon: 预测天数
            model_type: GARCH 类型，None 则自动选择
            log_returns: 是否使用对数收益率

        Returns:
            GarchResult: 波动率预测结果
        """
        if len(prices) < 50:
            raise ValueError(f"需要至少 50 个价格数据点，当前仅 {len(prices)} 个")

        # 计算收益率
        returns = self._calc_returns(prices, log_returns=log_returns)

        # 选择模型
        if model_type is None:
            if self.auto_select:
                model_type, best_fit = self._select_best_model(returns)
            else:
                model_type = self.default_model
                best_fit = self._fit_garch(returns, model_type=model_type)
        else:
            best_fit = self._fit_garch(returns, model_type=model_type)

        if best_fit is None or not best_fit.get("converged", False):
            # 回退：使用历史波动率简单外推
            return self._historical_fallback(returns, horizon, model_type or "GARCH")

        result = best_fit["result"]

        # 预测波动率
        try:
            forecasts = result.forecast(horizon=horizon)
            # forecasts.variance 是 DataFrame: index=horizon, columns=params
            variance_forecast = forecasts.variance.values[-1]  # 取最后一行
        except Exception:
            variance_forecast = [result.conditional_volatility[-1] ** 2] * horizon

        # 日度波动率预测
        daily_vols = [math.sqrt(max(0, v)) for v in variance_forecast]

        # 年化波动率（sqrt(252) 换算）
        # 使用预测期间的平均日波动率进行年化
        avg_daily_vol = sum(daily_vols) / len(daily_vols)
        annual_vol = avg_daily_vol * math.sqrt(252) / 100  # 收益率是百分比

        # 长期无条件波动率
        params = best_fit["params"]
        omega = params.get("omega", 0)
        alpha = params.get("alpha[1]", params.get("alpha.1", 0))
        beta = params.get("beta[1]", params.get("beta.1", 0))

        persist = alpha + beta
        if persist < 1 and persist > 0:
            long_run_var = omega / (1 - persist) if omega > 0 else 0
            long_run_daily = math.sqrt(max(0, long_run_var))
            long_run_annual = long_run_daily * math.sqrt(252) / 100
            # 半衰期
            half_life = math.log(0.5) / math.log(persist) if 0 < persist < 1 else float("inf")
        else:
            long_run_annual = annual_vol
            half_life = float("inf")

        # 当前条件波动率
        current_cond_vol = result.conditional_volatility[-1]
        current_annual = current_cond_vol * math.sqrt(252) / 100

        return GarchResult(
            model_type=model_type,
            params=params,
            log_likelihood=best_fit["log_likelihood"],
            aic=best_fit["aic"],
            bic=best_fit["bic"],
            forecast_vol=[round(v / 100, 6) for v in daily_vols],
            forecast_annual_vol=round(annual_vol, 4),
            current_vol=round(current_annual, 4),
            long_run_vol=round(long_run_annual, 4),
            half_life=round(half_life, 1),
            convergence_ok=best_fit["converged"],
            metadata={
                "model_desc": self.MODEL_TYPES.get(model_type, ""),
                "persistence": round(persist, 4),
            }
        )

    def _historical_fallback(
        self, returns: np.ndarray, horizon: int, model_type: str
    ) -> GarchResult:
        """历史波动率回退（当 GARCH 不收敛时）"""
        daily_std = returns.std()  # 已经是百分比形式
        annual_vol = daily_std * math.sqrt(252) / 100

        return GarchResult(
            model_type=f"{model_type}(回退-历史波动率)",
            params={},
            log_likelihood=0,
            aic=float("inf"),
            bic=float("inf"),
            forecast_vol=[round(daily_std / 100, 6)] * horizon,
            forecast_annual_vol=round(annual_vol, 4),
            current_vol=round(annual_vol, 4),
            long_run_vol=round(annual_vol, 4),
            half_life=float("inf"),
            convergence_ok=False,
            metadata={"warning": "GARCH 不收敛，使用历史波动率回退"}
        )

    def analyze_volatility_regime(
        self,
        prices: List[float],
        lookback: int = 252,
    ) -> Dict:
        """
        分析波动率状态

        将当前波动率与历史分位数比较，判断高/中/低波动状态。

        Args:
            prices: 历史价格序列
            lookback: 回看天数

        Returns:
            Dict: 波动率状态分析
        """
        if len(prices) < 20:
            return {"regime": "数据不足", "current_vol": 0}

        returns = self._calc_returns(prices)
        daily_vol = returns.std()
        annual_vol = daily_vol * math.sqrt(252) / 100

        # 滚动波动率分位数
        rolling_vols = []
        window = min(20, len(prices) - 1)
        for i in range(window, len(prices)):
            segment = prices[i - window : i + 1]
            seg_returns = self._calc_returns(segment)
            rolling_vols.append(seg_returns.std() * math.sqrt(252) / 100)

        if rolling_vols:
            percentile = sum(1 for v in rolling_vols if v <= annual_vol) / len(rolling_vols) * 100

            if percentile > 80:
                regime = "高波动"
                suggestion = "建议减仓/对冲，控制风险敞口"
            elif percentile > 60:
                regime = "偏高波动"
                suggestion = "可适当降低仓位，注意止损"
            elif percentile < 20:
                regime = "低波动"
                suggestion = "低波动环境，趋势策略可能收益有限"
            elif percentile < 40:
                regime = "偏低波动"
                suggestion = "波动适中偏低，可正常持仓"
            else:
                regime = "正常波动"
                suggestion = "波动正常，按策略执行"

            return {
                "regime": regime,
                "percentile": round(percentile, 1),
                "current_vol": round(annual_vol, 4),
                "median_vol": round(np.median(rolling_vols), 4),
                "max_vol": round(max(rolling_vols), 4),
                "min_vol": round(min(rolling_vols), 4),
                "suggestion": suggestion,
            }

        return {"regime": "计算失败", "current_vol": round(annual_vol, 4)}


def demo():
    """演示 GARCH 预测"""
    # 模拟价格数据
    np.random.seed(42)
    n = 200
    returns_sim = np.random.normal(0, 1.5, n)  # 日收益 ~1.5% std
    # 注入波动率聚集
    for i in range(50, 80):
        returns_sim[i] *= 2.5
    prices = 100 * np.exp(np.cumsum(returns_sim / 100))

    forecaster = GarchForecaster()
    result = forecaster.forecast(prices.tolist(), horizon=5)

    print(f"模型: {result.model_type}")
    print(f"AIC: {result.aic:.2f}  BIC: {result.bic:.2f}")
    print(f"当前年化波动率: {result.current_vol:.2%}")
    print(f"预测年化波动率: {result.forecast_annual_vol:.2%}")
    print(f"长期波动率: {result.long_run_vol:.2%}")
    print(f"波动率半衰期: {result.half_life} 天")
    print(f"未来5日日波动率: {[f'{v:.4%}' for v in result.forecast_vol]}")

    # 波动率状态
    regime = forecaster.analyze_volatility_regime(prices.tolist())
    print(f"\n波动率状态: {regime['regime']} (分位数: {regime.get('percentile', 'N/A')}%)")


if __name__ == "__main__":
    demo()

# ============================================================
# v3.1.0 增量（GARCH 残差诊断 / 稳健选择 / 区间预测）
# ============================================================
