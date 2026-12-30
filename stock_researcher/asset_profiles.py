# -*- coding: utf-8 -*-
"""股票、基金、期货的统一资产画像与预测口径。

本模块只做契约和约束，不生成行情数据。所有资产共享同一套预测字段，
但基金净值时效、期货合约期限等专属风险会在输出中显式体现。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from stock_researcher.research_contracts import (
    DISCLAIMER,
    ForecastDistribution,
    FundSnapshot,
    FuturesCurve,
    PriceSeries,
    safe_float
)


@dataclass(frozen=True)
class AssetProfile:
    asset_type: str
    display_name: str
    analysis_focus: tuple
    minimum_history: int
    forecast_assumptions: tuple
    risk_notes: tuple
    data_notes: tuple


ASSET_PROFILES: Dict[str, AssetProfile] = {
    "stock": AssetProfile(
        asset_type="stock",
        display_name="股票",
        analysis_focus=("趋势与动量", "基本面与估值", "资金流", "新闻公告", "风险与反方证据"),
        minimum_history=20,
        forecast_assumptions=(
            "历史价格序列连续，复权口径一致；未披露事件不在模型输入中。",
            "未来波动率与历史条件具有可比性；区间不构成最大损失边界。",
        ),
        risk_notes=("财报与公告", "政策变化", "流动性", "市场风险偏好"),
        data_notes=("公开行情可能有延迟，非交易时段返回最近收盘价。",),
    ),
    "fund": AssetProfile(
        asset_type="fund",
        display_name="基金",
        analysis_focus=("净值绩效", "相对基准", "风险回撤", "费率与集中度", "经理与规模"),
        minimum_history=20,
        forecast_assumptions=(
            "预测基于历史净值或ETF市价；场外基金净值按披露节奏更新，并非实时。",
            "盘中估值只作参考，不能作为申购赎回成交价；预测不包含未来费率或经理变更。",
        ),
        risk_notes=("跟踪误差", "费率", "规模与流动性", "经理变更", "风格漂移"),
        data_notes=("场外基金无实时净值，盘中估值仅作参考。",),
    ),
    "futures": AssetProfile(
        asset_type="futures",
        display_name="期货",
        analysis_focus=("趋势与波动", "期限结构", "基差", "持仓变化", "展期与交割"),
        minimum_history=20,
        forecast_assumptions=(
            "预测基于单合约或连续合约历史；未计入换月跳空、保证金与交易成本。",
            "杠杆会放大盈亏；价格收益预测不等同于实际账户收益。",
        ),
        risk_notes=("杠杆", "夜盘跳空", "涨跌停", "流动性", "展期与交割"),
        data_notes=("合约到期日前需评估展期；不同合约不可直接拼接为连续价格。",),
    ),
    "index": AssetProfile(
        asset_type="index",
        display_name="指数",
        analysis_focus=("市场体制", "趋势与广度", "波动率", "估值分位", "成分结构"),
        minimum_history=20,
        forecast_assumptions=("指数不可直接交易，预测不包含跟踪误差与产品费用。",),
        risk_notes=("成分调整", "市场结构变化", "估值与盈利周期"),
        data_notes=("指数点位不等于可投资产品收益。",),
    ),
}

_GENERIC_PROFILE = AssetProfile(
    asset_type="other",
    display_name="资产",
    analysis_focus=("趋势", "波动", "风险", "证据"),
    minimum_history=20,
    forecast_assumptions=("预测基于可用历史数据，未来市场环境可能发生变化。",),
    risk_notes=("市场风险", "流动性风险", "数据风险"),
    data_notes=("数据来源与时效以输出字段为准。",),
)


def normalize_asset_type(asset_type: Any) -> str:
    value = str(asset_type or "stock").strip().lower()
    if value in ("etf", "lof", "money_fund", "bond_fund"):
        return "fund"
    if value in ("future", "commodity"):
        return "futures"
    return value or "stock"


def get_asset_profile(asset_type: Any) -> AssetProfile:
    return ASSET_PROFILES.get(normalize_asset_type(asset_type), _GENERIC_PROFILE)


def profile_to_dict(asset_type: Any) -> Dict[str, Any]:
    profile = get_asset_profile(asset_type)
    return {
        "asset_type": profile.asset_type,
        "display_name": profile.display_name,
        "analysis_focus": list(profile.analysis_focus),
        "minimum_history": profile.minimum_history,
        "forecast_assumptions": list(profile.forecast_assumptions),
        "risk_notes": list(profile.risk_notes),
        "data_notes": list(profile.data_notes),
    }


def confidence_level(value: Any, abstain: bool = False) -> str:
    if abstain:
        return "abstain"
    number = safe_float(value, 0.0) or 0.0
    if number >= 0.75:
        return "high"
    if number >= 0.50:
        return "medium"
    return "low"


def _unique_append(items: List[str], value: str) -> None:
    if value and value not in items:
        items.append(value)


def _history_as_of(history: Optional[PriceSeries]) -> str:
    if not history:
        return ""
    if history.as_of:
        return str(history.as_of)
    if history.dates:
        return str(history.dates[-1])
    return ""


def apply_asset_guardrails(
    forecast: ForecastDistribution,
    asset_type: Any,
    history: Optional[PriceSeries] = None,
    fund_snapshot: Optional[FundSnapshot] = None,
    futures_curve: Optional[FuturesCurve] = None,
) -> ForecastDistribution:
    """在统一预测结果上应用资产专属约束，并补齐可展示口径。"""
    normalized = normalize_asset_type(asset_type)
    profile = get_asset_profile(normalized)
    forecast.asset_type = normalized
    forecast.as_of = str(forecast.as_of or _history_as_of(history))
    forecast.period_start = str(forecast.period_start or forecast.as_of)
    forecast.period_end = str(forecast.period_end or "")
    forecast.time_basis = forecast.time_basis or "trading_days"
    forecast.interval_level = 0.90
    forecast.disclaimer = DISCLAIMER
    forecast.assumptions = list(dict.fromkeys(list(forecast.assumptions) + list(profile.forecast_assumptions)))

    if normalized == "fund" and fund_snapshot is not None:
        if fund_snapshot.fund_type == "otc":
            _unique_append(forecast.warnings, "场外基金净值为披露值，预测起点不是实时价格；盘中估值仅作参考")
            forecast.confidence = min(forecast.confidence, 0.75)
        if fund_snapshot.estimated_nav and not fund_snapshot.official_nav and not fund_snapshot.market_price:
            _unique_append(forecast.warnings, "当前仅有盘中估值，缺少已确认净值，预测置信度已下调")
            forecast.confidence = min(forecast.confidence, 0.55)

    if normalized == "futures" and futures_curve and futures_curve.contracts:
        front = next((c for c in futures_curve.contracts if c.is_main), futures_curve.contracts[0])
        days = front.days_to_expiry
        if days is not None:
            _unique_append(
                forecast.warnings,
                f"预测标的 {front.contract} 剩余约 {days} 个日历日到期；未计入换月跳空与展期成本",
            )
            if front.is_main and forecast.horizon_days >= max(1, int(days)):
                forecast.abstain = True
                forecast.direction = "neutral"
                forecast.quality = "insufficient"
                forecast.confidence = min(forecast.confidence, 0.20)
                forecast.probability_up = 0.0
                forecast.probability_down = 0.0
                forecast.probability_flat = 0.0
                forecast.median_return_pct = 0.0
                forecast.mean_return_pct = 0.0
                forecast.quantiles = {}
                _unique_append(
                    forecast.warnings,
                    f"{forecast.horizon} 预测期达到或超过 {front.contract} 剩余期限，单合约预测弃权；请使用连续合约或更短周期",
                )
            elif forecast.horizon_days * 2 >= int(days):
                forecast.confidence = min(forecast.confidence, 0.65)
                _unique_append(forecast.warnings, "预测窗口接近合约到期，展期与交割不确定性较高")

    if not forecast.time_range:
        if forecast.period_start:
            forecast.time_range = (
                f"自数据截止日 {forecast.period_start} 起未来 {forecast.horizon_days} 个交易日"
                "（具体目标日需按交易所交易日历确定）"
            )
        else:
            forecast.time_range = (
                f"未来 {forecast.horizon_days} 个交易日（缺少数据日期，无法换算具体起止日期）"
            )

    forecast.confidence_level = confidence_level(forecast.confidence, forecast.abstain)
    if forecast.abstain:
        reason = forecast.warnings[0] if forecast.warnings else "样本、校准或资产期限约束不足"
        forecast.confidence_explanation = (
            f"预测弃权：{reason}。不输出方向概率、收益中位数与预测区间。"
        )
    else:
        parts = [
            f"置信度 {forecast.confidence:.0%}（{forecast.confidence_level}）",
            f"条件样本 {forecast.sample_size} 个",
            f"有效样本约 {forecast.effective_sample_size:.1f} 个",
        ]
        validation = forecast.validation or {}
        evaluated = int(validation.get("evaluated", 0) or 0)
        if evaluated:
            parts.append(f"样本外验证 {evaluated} 个窗口")
        if forecast.skill_score is not None:
            parts.append(f"Brier 技能 {forecast.skill_score:+.3f}")
        if forecast.stability_score is not None:
            parts.append(f"分折稳定性 {forecast.stability_score:.2f}")
        parts.append("区间为 P05–P95 的 90% 经验预测区间")
        parts.append("置信度由样本量、有效性、样本外技能、稳定性与区间宽度合成，不等于上涨概率或收益保证")
        forecast.confidence_explanation = "；".join(parts) + "。"
    return forecast


def apply_guardrails_to_many(
    forecasts: Sequence[ForecastDistribution],
    asset_type: Any,
    history: Optional[PriceSeries] = None,
    fund_snapshot: Optional[FundSnapshot] = None,
    futures_curve: Optional[FuturesCurve] = None,
) -> List[ForecastDistribution]:
    return [
        apply_asset_guardrails(
            forecast,
            asset_type,
            history=history,
            fund_snapshot=fund_snapshot,
            futures_curve=futures_curve,
        )
        for forecast in forecasts
    ]


__all__ = [
    "AssetProfile",
    "ASSET_PROFILES",
    "normalize_asset_type",
    "get_asset_profile",
    "profile_to_dict",
    "confidence_level",
    "apply_asset_guardrails",
    "apply_guardrails_to_many",
]
