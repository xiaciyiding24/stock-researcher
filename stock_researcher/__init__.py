"""
全球智能投研模块 v17.0
Professional Global Investment Research Module

覆盖12个全球市场 + 黄金/商品期货。
纯 Python 标准库核心，零 pip install。

v17.0 瘦身重构：
  - 把 v16 平铺的 <族>_<名>.py 原子模块按职责合并回单文件（agents / value_investing /
    index_analysis / sector_analysis / sentiment / advisor / analysis / fusion / core / policy），
    函数与类逐节点等价，仅去掉重复 import 与同名同体助手；tracker / evolution 两族保留原文件。
  - 旧的扁平模块名（如 stock_researcher.agents_buffett）仍可导入：由下方「旧名代理」
    （一个仅处理 stock_researcher.<旧名> 的 meta_path finder）转发到合并后的真实模块，
    属性读写都落在真实模块上，因此 monkeypatch / mock.patch 打桩依旧生效。
  - 顶层 __getattr__ 改为表驱动懒加载，导出面与 v16 完全一致。

历史能力（保留）：
  v16 案例预测 + 数据完整性 + 跟踪/行为分析；v15 组合级研究；v14 批量研究 + 报告差异；
  v13 数据真实性 + 概率预测 + Word/PPT/PDF 导出；v12 研究智能中枢 + 证据链；
  v9.8 知识库 12 适配器双向同步；v9.5 大佬圆桌；v9.0 深度板块/指数/体制感知预测；
  v7.4 统一量化体检 QuantMetrics；v7.2 数据质量四级标记；v7.1 五维信息聚合 + 多资产推演。

注：交付包为两级目录扁平结构。导入本包不改写全局 urllib opener、不起进程、不触网；
国内直连需显式 STOCK_RESEARCHER_DIRECT_CONNECT=1（见 data_proxy_guard）。
"""
import importlib
import importlib.util
import sys
from types import ModuleType

sys.dont_write_bytecode = True

# ── 表驱动懒加载：导出名 -> 所在模块 ─────────────────────────────────────────
# 与 v16 的 __getattr__ 分支一一对应；同名时以先出现的模块为准（detect_asset_type
# 归 analysis，与 v16 一致）。
_LAZY_GROUPS = {
    "core_analyzer": "StockResearcher",
    "data_market_classifier": "MarketClassifier detect_market normalize_code",
    "data_global_market": ("fetch_global_quote fetch_global_kline get_global_risk_appetite "
                           "analyze_gold_factors get_market_correlation GLOBAL_INDICES GLOBAL_MARKETS"),    "analysis": ("FiveDimAnalyzer quick_five_dim AssetForecaster quick_forecast "
                 "detect_asset_type TopDownReport build_topdown"),
    "data_data_quality": "DataQuality mark_field is_estimated is_unavailable unwrap build_quality_report",
    "quantitative_metrics": "QuantMetrics compute_quant_metrics daily_returns max_drawdown format_quant_metrics",
    "quantitative_asset_quant": "quant_analyze_asset",
    "sector_analysis": ("SectorRelativeStrength rps_ranking SectorBreadth analyze_breadth "
                        "SectorDispersion analyze_dispersion list_themes analyze_theme "
                        "RotationCycleDetector detect_cycle_stage"),
    "index_analysis": ("MarketRegimeClassifier classify_market_regime VolatilityRegimeAnalyzer analyze_volatility "
                       "MarketStructureAnalyzer analyze_market_structure MarketInternalsAnalyzer analyze_market_internals "
                       "IndexValuation classify_index_valuation"),
    "quantitative_scenario_engine": "MacroScenarioEngine analyze_scenarios",
    "evolution_calibration": "PredictionCalibrator calibrate_confidence",
    "research_financial_report": "FinancialReportInterpreter ReportInterpretation interpret_report format_report",
    "quantitative_pattern_predictor": "HistoricalPatternPredictor quick_pattern_forecast pattern_direction_label",
    "quantitative_advanced_stats": ("rolling_metrics rolling_stability drawdown_report kelly_fraction "
                                    "fixed_fractional_size vol_target_weight skewness kurtosis jarque_bera "
                                    "autocorrelation ljung_box tracking_error information_ratio "
                                    "up_down_capture correlation_matrix quick_advanced_stats"),
    "voice_command": "parse_voice_command summarize_for_speech",
    "voice_interface": "VoiceResearchChat",
    "agents": ("MasterInput MasterResult score_to_signal SorosAnalyzer FisherAnalyzer DalioAnalyzer "
               "MarksAnalyzer GreenblattAnalyzer LivermoreAnalyzer MasterCouncil CouncilReport quick_master_council"),
    "knowledge_sync": ("KnowledgeBaseError KnowledgeNote LocalKnowledgeAdapter ObsidianAdapter ImaAdapter DifyAdapter "
                       "RagflowAdapter FastGPTAdapter MaxKBAdapter YuqueAdapter FeishuAdapter NotionAdapter "
                       "SiyuanAdapter LogseqAdapter get_adapter build_analysis_note save_analysis_to_kb "
                       "search_knowledge load_kb_data kb_quant_forecast kb_status"),
    "data_multi_source": ("get_router reset_router DataSource DataCategory DataFreshness QueryResult "
                          "MultiSourceRouter ExternalMCPAdapter"),
    "ai_analysis_engine": "get_engine analyze LLMConfig AnalysisResult AIAnalysisEngine PROMPT_TEMPLATES",
    "prediction_v1100": "predict_multi_horizon predict_horizon calibrate_probability HorizonPrediction MultiHorizonResult",
    "mcp_external_bridge": "get_bridge ExternalMCPBridge ExternalMCPSession load_external_mcp_config ExternalMCPTool",
    "research_hub": "ResearchHub quick_research research_report",
    "research_analysis": "ResearchAnalyzer EmpiricalForecastEngine AnalysisBundle compute_technical_metrics build_scenarios",
    "research_data": ("LiveDataProvider DatasetLoader Dataset CollectedData FundDataClient FuturesDataClient "
                      "AnnouncementClient EastmoneyClient normalize_quote_data infer_market DataAccessError "
                      "assess_freshness validate_quote merge_price_series"),
    "constants": "RESEARCH_CAPABILITY_VERSION",
    "research_contracts": ("ResearchReport AssetAnalysis Evidence EvidenceLedger ForecastDistribution MarketQuote "
                           "PriceSeries FundSnapshot FuturesCurve FuturesContract NewsItem Factor Scenario "
                           "DataQualityReport report_to_markdown"),
    "report_ir": ("Heading Paragraph Bullets MetricGrid CodeBlock Callout Section ReportDocument "
                  "build_document coerce_document"),
    "research_export": "EXPORT_VERSION ALL_FORMATS ExportError normalize_format available_formats engines_for",
    "research_case_forecasting": "CaseBasedForecastEngine CaseLibrary HistoricalCase",
    "research_batch": ("BatchResearcher BatchResult BatchRow ReportDiff parse_symbols quality_rank meets_quality "
                       "load_report research_many diff_reports compare_report_files"),
    "research_portfolio": ("PortfolioResearcher PortfolioResult PortfolioRow Holding parse_holdings "
                           "research_portfolio_many holdings_from_file"),
    "asset_profiles": ("AssetProfile ASSET_PROFILES normalize_asset_type get_asset_profile profile_to_dict "
                       "confidence_level apply_asset_guardrails apply_guardrails_to_many"),
    "research_sharing": ("ShareStore ShareError ShareValidationError ShareNotFoundError "
                         "SharePermissionError ShareConflictError SHARE_SCHEMA_VERSION ROLES "
                         "VISIBILITIES STATUSES default_share_store default_actor_id "
                         "normalize_share_payload share_to_markdown"),
}

# 导出名与真实属性名不一致的少数别名（与 v16 一致）。
_EXPORT_ALIASES = {
    "export_report": ("research_export", "export"),
    "export_report_bytes": ("research_export", "export_bytes"),
    "report_export_status": ("research_export", "self_check"),
    "RESEARCH_SCHEMA_VERSION": ("research_contracts", "SCHEMA_VERSION"),
}

_EXPORT_MODULE = {}
for _mod, _names in _LAZY_GROUPS.items():
    for _name in _names.split():
        _EXPORT_MODULE.setdefault(_name, _mod)

# ── 旧扁平模块名 -> 合并后的真实模块（v17 瘦身；tracker/evolution 保留原文件不在此列）──
_LEGACY_GROUPS = {
    "agents": ("agents_master_input agents_buffett agents_graham agents_lynch agents_technical agents_sentiment "
               "agents_soros agents_fisher agents_dalio agents_marks agents_greenblatt agents_livermore agents_master_council"),
    "value_investing": ("value_investing_wacc value_investing_dcf_valuation value_investing_moat "
                        "value_investing_financial_health value_investing_management "
                        "value_investing_industry_analysis value_investing_decision_integration"),
    "index_analysis": ("index_analysis_indices index_analysis_market_regime index_analysis_volatility_regime "
                       "index_analysis_market_structure index_analysis_market_internals index_analysis_index_valuation "
                       "index_analysis_index_forecast index_analysis_global_trends"),
    "sector_analysis": ("sector_analysis_sectors sector_analysis_relative_strength sector_analysis_breadth "
                        "sector_analysis_dispersion sector_analysis_themes sector_analysis_rotation "
                        "sector_analysis_rotation_cycle sector_analysis_sector_forecast"),
    "sentiment": ("sentiment_sentiment_keywords sentiment_news_impact sentiment_hk_news sentiment_us_news "
                  "data_sentiment_forum_crawler sentiment_forum_sentiment sentiment_sentiment_engine"),
    "advisor": "advisor_user_profile advisor_portfolio_analyzer",
    "analysis": "analysis_five_dim_analyzer analysis_asset_forecaster analysis_top_down",
    "fusion": "fusion_signal_consensus fusion_regime_overlay fusion_signal_collector fusion_multi_horizon_forecaster",
    "core": "core_valuation core_technical core_prediction_engine",
}
_LEGACY_MODULES = {}
for _merged, _olds in _LEGACY_GROUPS.items():
    for _old in _olds.split():
        _LEGACY_MODULES[_old] = _merged


class _LegacyModule(ModuleType):
    """旧模块名的轻量代理：属性读写都转发到合并后的真实模块（打桩也生效）。"""

    def __getattr__(self, name):
        target = self.__dict__.get("_target")
        if target is None:
            raise AttributeError(name)
        return getattr(target, name)

    def __setattr__(self, name, value):
        if name == "_target" or (name.startswith("__") and name.endswith("__")):
            object.__setattr__(self, name, value)
        else:
            target = self.__dict__.get("_target")
            if target is None:
                object.__setattr__(self, name, value)
            else:
                setattr(target, name, value)

    def __delattr__(self, name):
        if name == "_target" or (name.startswith("__") and name.endswith("__")):
            object.__delattr__(self, name)
        else:
            delattr(self.__dict__["_target"], name)

    def __dir__(self):
        target = self.__dict__.get("_target")
        return sorted(set(dir(target)) | {"_target"}) if target is not None else ["_target"]


class _LegacyLoader:
    """create_module 返回代理壳；exec_module 把它指向合并后的真实模块。"""

    def create_module(self, spec):
        return _LegacyModule(spec.name)

    def exec_module(self, module):
        short = module.__name__.rsplit(".", 1)[1]
        module._target = importlib.import_module(__name__ + "." + _LEGACY_MODULES[short])
        object.__setattr__(module, "__file__", getattr(module._target, "__file__", None))
        object.__setattr__(module, "__doc__", getattr(module._target, "__doc__", None))


class _LegacyFinder:
    """让 v16 及以前的扁平模块名继续可导入，无需为它们保留 shim 文件。

    只处理 stock_researcher.<旧名>；其余一律返回 None，交回标准导入机制。
    """

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith(__name__ + "."):
            return None
        short = fullname.rsplit(".", 1)[1]
        if short not in _LEGACY_MODULES:
            return None
        return importlib.util.spec_from_loader(fullname, _LegacyLoader())


if not any(isinstance(f, _LegacyFinder) for f in sys.meta_path):
    sys.meta_path.append(_LegacyFinder())


# v7.0 常用符号同样走懒加载：import stock_researcher 不再连带导入 reportlab/core 全家桶


def __getattr__(name):
    if name in _EXPORT_ALIASES:
        mod, attr = _EXPORT_ALIASES[name]
        return getattr(importlib.import_module(__name__ + "." + mod), attr)
    mod = _EXPORT_MODULE.get(name)
    if mod is not None:
        return getattr(importlib.import_module(__name__ + "." + mod), name)
    if name in _LEGACY_MODULES:
        return importlib.import_module(__name__ + "." + name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_EXPORT_MODULE) | set(_EXPORT_ALIASES) | set(_LEGACY_MODULES))


__all__ = [
    "StockResearcher",
    "MarketClassifier", "detect_market", "normalize_code",
    "fetch_global_quote", "fetch_global_kline",
    "get_global_risk_appetite", "analyze_gold_factors",
    "get_market_correlation", "GLOBAL_INDICES", "GLOBAL_MARKETS",
    # v7.1
    "FiveDimAnalyzer", "quick_five_dim",
    "AssetForecaster", "quick_forecast", "detect_asset_type",
    # v7.2 数据质量
    "DataQuality", "mark_field", "is_estimated", "is_unavailable",
    "unwrap", "build_quality_report",
    # v7.3 统一量化体检
    "QuantMetrics", "compute_quant_metrics", "daily_returns",
    "max_drawdown", "format_quant_metrics",
    # v9.2 定期报告解读
    "FinancialReportInterpreter", "ReportInterpretation",
    "interpret_report", "format_report",
    # v9.3 历史形态匹配预测
    "HistoricalPatternPredictor", "quick_pattern_forecast",
    "pattern_direction_label",
    # v9.4 高级量化统计与计算
    "rolling_metrics", "rolling_stability", "drawdown_report",
    "kelly_fraction", "fixed_fractional_size", "vol_target_weight",
    "skewness", "kurtosis", "jarque_bera", "autocorrelation", "ljung_box",
    "tracking_error", "information_ratio", "up_down_capture",
    "correlation_matrix", "quick_advanced_stats",
    # v9.4 语音交互
    "VoiceResearchChat", "parse_voice_command", "summarize_for_speech",
    # v9.5 大佬策略参考面板 + 圆桌共识
    "MasterInput", "MasterResult", "score_to_signal",
    "SorosAnalyzer", "FisherAnalyzer", "DalioAnalyzer",
    "MarksAnalyzer", "GreenblattAnalyzer", "LivermoreAnalyzer",
    "MasterCouncil", "CouncilReport", "quick_master_council",
    # v9.7 知识库交互（ima/dify/Obsidian/本地）
    "KnowledgeBaseError", "KnowledgeNote",
    "LocalKnowledgeAdapter", "ObsidianAdapter",
    "ImaAdapter", "DifyAdapter",
    "RagflowAdapter", "FastGPTAdapter", "MaxKBAdapter",
    "YuqueAdapter", "FeishuAdapter", "NotionAdapter",
    "SiyuanAdapter", "LogseqAdapter", "get_adapter",
    "build_analysis_note", "save_analysis_to_kb",
    "search_knowledge", "load_kb_data", "kb_quant_forecast",
    "kb_status",
    # v12 Research Intelligence Hub
    "ResearchHub", "quick_research", "research_report",
    "ResearchAnalyzer", "EmpiricalForecastEngine", "AnalysisBundle",
    "compute_technical_metrics", "build_scenarios",
    "LiveDataProvider", "DatasetLoader", "Dataset", "CollectedData",
    "FundDataClient", "FuturesDataClient", "AnnouncementClient", "EastmoneyClient",
    "normalize_quote_data", "infer_market", "DataAccessError",
    "ResearchReport", "AssetAnalysis", "Evidence", "EvidenceLedger",
    "ForecastDistribution", "MarketQuote", "PriceSeries", "FundSnapshot",
    "FuturesCurve", "FuturesContract", "NewsItem", "Factor", "Scenario",
    "DataQualityReport", "report_to_markdown", "RESEARCH_SCHEMA_VERSION",
    "RESEARCH_CAPABILITY_VERSION",
    # v13 报告导出（Word / PPT / PDF / Markdown / JSON，双引擎）
    "Heading", "Paragraph", "Bullets", "MetricGrid", "CodeBlock",
    "Callout", "Section", "ReportDocument", "build_document", "coerce_document",
    "EXPORT_VERSION", "ALL_FORMATS", "ExportError", "normalize_format",
    "available_formats", "engines_for",
    "export_report", "export_report_bytes", "report_export_status",
    # v16 历史案例预测 / 数据完整性
    "CaseBasedForecastEngine", "CaseLibrary", "HistoricalCase",
    "assess_freshness", "validate_quote", "merge_price_series",
    # v14 研究闭环（批量研究 / 报告差异）
    "BatchResearcher", "BatchResult", "BatchRow", "ReportDiff",
    "parse_symbols", "quality_rank", "meets_quality", "load_report",
    "research_many", "diff_reports", "compare_report_files",
    # v15 组合级研究
    "PortfolioResearcher", "PortfolioResult", "PortfolioRow", "Holding",
    "parse_holdings", "research_portfolio_many", "holdings_from_file",
    # v17.2 资产画像、预测口径与分享管理
    "AssetProfile", "ASSET_PROFILES", "normalize_asset_type", "get_asset_profile",
    "profile_to_dict", "confidence_level", "apply_asset_guardrails", "apply_guardrails_to_many",
    "ShareStore", "ShareError", "ShareValidationError", "ShareNotFoundError",
    "SharePermissionError", "ShareConflictError", "SHARE_SCHEMA_VERSION", "ROLES",
    "VISIBILITIES", "STATUSES", "default_share_store", "default_actor_id",
    "normalize_share_payload", "share_to_markdown",
]
__version__ = "17.2.1"
