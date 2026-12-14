"""
全球智能投研模块 v9.7
Professional Global Investment Research Module

覆盖12个全球主流市场 + 黄金/商品期货。
纯 Python 标准库核心，零 pip install。

v9.8 新增（主流知识库全覆盖）：
- knowledge_sync 扩展至 12 适配器：新增 RAGFlow / FastGPT / MaxKB（开源 RAG）、
    语雀 / 飞书知识库 / Notion（文档协作）、思源笔记 / Logseq（本地笔记）；
    统一 available/push/search/read 接口，multipart 零依赖上传，凭证环境变量。

v9.7 新增（知识库双向交互）：
  - knowledge_sync：主流知识库适配器（腾讯 IMA OpenAPI / Dify Knowledge /
    Obsidian Vault / 本地兜底库），分析结果 → 知识笔记（内嵌机读 JSON）
    保存到知识库；从知识库回读价格序列 → 离线量化体检 + 形态匹配预测。
    凭证全部走环境变量，零新依赖；CLI --kb 命令族 + 语音意图接入。

v9.6 新增（两条标红限制固化）：
  - 代理防护（data/proxy_guard）：数据源为腾讯/东财国内接口，装无代理 opener
    强制国内直连（开代理/VPN 反而会失败）+ 中文排障提示
    ※ v13 起不再"导入即安装"，改为显式开关 STOCK_RESEARCHER_DIRECT_CONNECT=1
  - 评分免责声明：constants.SCORE_MEANING 固化“评分≠盈利保证，仅历史相似条件
    上涨概率”文案，预测输出/JSON 均携带；修复 source_manager 缓存键 list 参数 bug

v9.5 新增：
  - 大佬策略参考面板（agents/master_council）：索罗斯/费雪/达利欧/马克斯/
    格林布拉特/利弗莫尔六位大佬统一快照评分 + 圆桌加权共识 + 分析性能优化（并行拉取）

v9.4 新增：
  - 高级量化统计与计算（quantitative/advanced_stats）：滚动指标/回撤剖析/
    凯利仓位/波动率目标/统计检验（JB·Ljung-Box）/业绩归因/相关矩阵 + 语音交互

v9.2 新增：
  - 定期报告解读（年报/半年报/季报 同比环比 + 亮点风险 + 中文报告）

v9.0 三大支柱：
  - 深度板块：RPS 相对强度 / 板块宽度 / 横截面离散度 / 主题概念 / 轮动周期
  - 深度指数：市场体制 / 波动率体制 / 市场结构 / 市场内含 / 真实 PE 分位
  - 体制感知预测：regime 条件化权重 / 信号共识度 / 宏观情景 / 置信度校准

历史：
  v8.0 全资产量化入口 quant_analyze_asset + 真实数据 + 组合优化 + MC 增强 + ML 接入
  v7.4 统一量化绩效指标 QuantMetrics（收益/波动/Sharpe/Sortino/Calmar/VaR/胜率/Beta/Alpha）
  v7.3 腾讯行情字段映射 + 基金/ETF 资产类型识别
  v7.2 数据质量四级标记 + 严格模式 + PE/PB 真实历史分位
  v7.1 五维信息聚合 + 多资产涨跌推演

注：交付包为两级目录扁平结构，原子包模块平铺为 <sub>_<mod>.py 命名。
"""
import sys
sys.dont_write_bytecode = True

# v13：导入本包不再改写全局 urllib opener。国内直连是宿主进程的全局副作用，
# 会连带改变同进程其他库的请求走向，所以改成显式开关
# STOCK_RESEARCHER_DIRECT_CONNECT=1，并在真正联网的那条路径上才生效
# （data_multi_source / research_data 请求前调用 enable_direct_connection_from_env）。
# 需要无条件直连的脚本入口请显式 from ...data_proxy_guard import ensure_direct_connection。

from stock_researcher.core_analyzer import StockResearcher

# v7.0 新模块导出
from stock_researcher.data_market_classifier import MarketClassifier, detect_market, normalize_code
from stock_researcher.data_global_market import (fetch_global_quote, fetch_global_kline,
                                                 get_global_risk_appetite, analyze_gold_factors,
                                                 get_market_correlation, GLOBAL_INDICES,
                                                 GLOBAL_MARKETS)

# v7.1 起的模块通过 __getattr__ 懒加载，保持轻量导入
def __getattr__(name):
    # v7.1 五维分析 + 多资产推演
    if name in ("FiveDimAnalyzer", "quick_five_dim",
                "AssetForecaster", "quick_forecast", "detect_asset_type"):
        from stock_researcher.analysis_five_dim_analyzer import (
            FiveDimAnalyzer, quick_five_dim)
        from stock_researcher.analysis_asset_forecaster import (
            AssetForecaster, quick_forecast, detect_asset_type)
        return {"FiveDimAnalyzer": FiveDimAnalyzer,
                "quick_five_dim": quick_five_dim,
                "AssetForecaster": AssetForecaster,
                "quick_forecast": quick_forecast,
                "detect_asset_type": detect_asset_type}[name]
    # v7.2 数据质量模块懒加载
    if name in ("DataQuality", "mark_field", "is_estimated", "is_unavailable",
                "unwrap", "build_quality_report"):
        from stock_researcher import data_data_quality as _dq
        return getattr(_dq, name)
    # v7.3 统一量化体检（纯标准库，不触发 numpy）
    if name in ("QuantMetrics", "compute_quant_metrics", "daily_returns",
                "max_drawdown", "format_quant_metrics"):
        from stock_researcher import quantitative_metrics as _q
        return getattr(_q, name)
    # v8.0 统一全资产量化入口
    if name == "quant_analyze_asset":
        from stock_researcher.quantitative_asset_quant import quant_analyze_asset
        return quant_analyze_asset
    # v9.0 深度板块/指数/体制感知预测（懒加载，保持轻量导入）
    if name in ("SectorRelativeStrength", "rps_ranking", "SectorBreadth",
                "analyze_breadth", "SectorDispersion", "analyze_dispersion",
                "list_themes", "analyze_theme", "RotationCycleDetector",
                "detect_cycle_stage"):
        from stock_researcher.sector_analysis_relative_strength import (
            SectorRelativeStrength, rps_ranking)
        from stock_researcher.sector_analysis_breadth import (
            SectorBreadth, analyze_breadth)
        from stock_researcher.sector_analysis_dispersion import (
            SectorDispersion, analyze_dispersion)
        from stock_researcher.sector_analysis_themes import (
            list_themes, analyze_theme)
        from stock_researcher.sector_analysis_rotation_cycle import (
            RotationCycleDetector, detect_cycle_stage)
        return {
            "SectorRelativeStrength": SectorRelativeStrength,
            "rps_ranking": rps_ranking,
            "SectorBreadth": SectorBreadth,
            "analyze_breadth": analyze_breadth,
            "SectorDispersion": SectorDispersion,
            "analyze_dispersion": analyze_dispersion,
            "list_themes": list_themes,
            "analyze_theme": analyze_theme,
            "RotationCycleDetector": RotationCycleDetector,
            "detect_cycle_stage": detect_cycle_stage,
        }[name]
    if name in ("MarketRegimeClassifier", "classify_market_regime",
                "VolatilityRegimeAnalyzer", "analyze_volatility",
                "MarketStructureAnalyzer", "analyze_market_structure",
                "MarketInternalsAnalyzer", "analyze_market_internals",
                "IndexValuation", "classify_index_valuation"):
        from stock_researcher.index_analysis_market_regime import (
            MarketRegimeClassifier, classify_market_regime)
        from stock_researcher.index_analysis_volatility_regime import (
            VolatilityRegimeAnalyzer, analyze_volatility)
        from stock_researcher.index_analysis_market_structure import (
            MarketStructureAnalyzer, analyze_market_structure)
        from stock_researcher.index_analysis_market_internals import (
            MarketInternalsAnalyzer, analyze_market_internals)
        from stock_researcher.index_analysis_index_valuation import (
            IndexValuation, classify_index_valuation)
        return {
            "MarketRegimeClassifier": MarketRegimeClassifier,
            "classify_market_regime": classify_market_regime,
            "VolatilityRegimeAnalyzer": VolatilityRegimeAnalyzer,
            "analyze_volatility": analyze_volatility,
            "MarketStructureAnalyzer": MarketStructureAnalyzer,
            "analyze_market_structure": analyze_market_structure,
            "MarketInternalsAnalyzer": MarketInternalsAnalyzer,
            "analyze_market_internals": analyze_market_internals,
            "IndexValuation": IndexValuation,
            "classify_index_valuation": classify_index_valuation,
        }[name]
    if name in ("MacroScenarioEngine", "analyze_scenarios",
                "PredictionCalibrator", "calibrate_confidence",
                "TopDownReport", "build_topdown"):
        if name in ("MacroScenarioEngine", "analyze_scenarios"):
            from stock_researcher.quantitative_scenario_engine import MacroScenarioEngine, analyze_scenarios
            return {"MacroScenarioEngine": MacroScenarioEngine,
                    "analyze_scenarios": analyze_scenarios}[name]
        if name in ("PredictionCalibrator", "calibrate_confidence"):
            from stock_researcher.evolution_calibration import PredictionCalibrator, calibrate_confidence
            return {"PredictionCalibrator": PredictionCalibrator,
                    "calibrate_confidence": calibrate_confidence}[name]
        from stock_researcher.analysis_top_down import TopDownReport, build_topdown
        return {"TopDownReport": TopDownReport, "build_topdown": build_topdown}[name]
    # v9.2 定期报告解读（年报/半年报/季报 同比环比 + 亮点风险）
    if name in ("FinancialReportInterpreter", "ReportInterpretation",
                "interpret_report", "format_report"):
        from stock_researcher.research_financial_report import (FinancialReportInterpreter,
                                                                ReportInterpretation,
                                                                interpret_report,
                                                                format_report)
        return {"FinancialReportInterpreter": FinancialReportInterpreter,
                "ReportInterpretation": ReportInterpretation,
                "interpret_report": interpret_report,
                "format_report": format_report}[name]
    # v9.3 历史形态匹配预测（股票/基金/期货通用，纯标准库）
    if name in ("HistoricalPatternPredictor", "quick_pattern_forecast",
                "pattern_direction_label"):
        from stock_researcher.quantitative_pattern_predictor import (
            HistoricalPatternPredictor, quick_pattern_forecast,
            pattern_direction_label)
        return {"HistoricalPatternPredictor": HistoricalPatternPredictor,
                "quick_pattern_forecast": quick_pattern_forecast,
                "pattern_direction_label": pattern_direction_label}[name]
    # v9.4 高级量化统计与计算（滚动指标/回撤剖析/仓位计算/统计检验/业绩归因）
    if name in ("rolling_metrics", "rolling_stability", "drawdown_report",
                "kelly_fraction", "fixed_fractional_size", "vol_target_weight",
                "skewness", "kurtosis", "jarque_bera", "autocorrelation",
                "ljung_box", "tracking_error", "information_ratio",
                "up_down_capture", "correlation_matrix", "quick_advanced_stats"):
        from stock_researcher import quantitative_advanced_stats as _adv
        return getattr(_adv, name)
    # v9.4 口语指令解析（纯文本，交付包内含）；VoiceResearchChat 走 SAPI，
    # 上架包剔除 voice_interface，所以只有显式取它才会触碰 shell 支路。
    if name in ("parse_voice_command", "summarize_for_speech"):
        from stock_researcher.voice_command import (parse_voice_command,
                                                   summarize_for_speech)
        return {"parse_voice_command": parse_voice_command,
                "summarize_for_speech": summarize_for_speech}[name]
    if name == "VoiceResearchChat":
        from stock_researcher.voice_interface import VoiceResearchChat
        return VoiceResearchChat
    # v9.5 大佬策略参考面板（六位大佬 + 圆桌共识，纯标准库）
    if name in ("MasterInput", "MasterResult", "score_to_signal",
                "SorosAnalyzer", "FisherAnalyzer", "DalioAnalyzer",
                "MarksAnalyzer", "GreenblattAnalyzer", "LivermoreAnalyzer",
                "MasterCouncil", "CouncilReport", "quick_master_council"):
        from stock_researcher.agents_master_input import (
            MasterInput, MasterResult, score_to_signal)
        from stock_researcher.agents_soros import SorosAnalyzer
        from stock_researcher.agents_fisher import FisherAnalyzer
        from stock_researcher.agents_dalio import DalioAnalyzer
        from stock_researcher.agents_marks import MarksAnalyzer
        from stock_researcher.agents_greenblatt import GreenblattAnalyzer
        from stock_researcher.agents_livermore import LivermoreAnalyzer
        from stock_researcher.agents_master_council import (
            MasterCouncil, CouncilReport, quick_master_council)
        return {"MasterInput": MasterInput,
                "MasterResult": MasterResult,
                "score_to_signal": score_to_signal,
                "SorosAnalyzer": SorosAnalyzer,
                "FisherAnalyzer": FisherAnalyzer,
                "DalioAnalyzer": DalioAnalyzer,
                "MarksAnalyzer": MarksAnalyzer,
                "GreenblattAnalyzer": GreenblattAnalyzer,
                "LivermoreAnalyzer": LivermoreAnalyzer,
                "MasterCouncil": MasterCouncil,
                "CouncilReport": CouncilReport,
                "quick_master_council": quick_master_council}[name]
    # v9.7 知识库交互（12 适配器，双向存取）
    if name in ("KnowledgeBaseError", "KnowledgeNote",
                "LocalKnowledgeAdapter", "ObsidianAdapter",
                "ImaAdapter", "DifyAdapter",
                "RagflowAdapter", "FastGPTAdapter", "MaxKBAdapter",
                "YuqueAdapter", "FeishuAdapter", "NotionAdapter",
                "SiyuanAdapter", "LogseqAdapter", "get_adapter",
                "build_analysis_note", "save_analysis_to_kb",
                "search_knowledge", "load_kb_data", "kb_quant_forecast",
                "kb_status"):
        from stock_researcher import knowledge_sync as _kb
        return getattr(_kb, name)
    # v10.0 多源金融数据路由 + AI 分析引擎
    if name in ("get_router", "reset_router", "DataSource", "DataCategory",
                "DataFreshness", "QueryResult", "MultiSourceRouter",
                "ExternalMCPAdapter"):
        from stock_researcher import data_multi_source as _ms
        return getattr(_ms, name)
    if name in ("get_engine", "analyze", "LLMConfig", "AnalysisResult",
                "AIAnalysisEngine", "PROMPT_TEMPLATES"):
        from stock_researcher import ai_analysis_engine as _ai
        return getattr(_ai, name)
    # v11.0 多周期预测器 + 外部 MCP 桥接
    if name in ("predict_multi_horizon", "predict_horizon",
                "detect_asset_type", "calibrate_probability",
                "HorizonPrediction", "MultiHorizonResult"):
        from stock_researcher import prediction_v1100 as _p
        return getattr(_p, name)
    if name in ("get_bridge", "ExternalMCPBridge", "ExternalMCPSession",
                "load_external_mcp_config", "ExternalMCPTool"):
        from stock_researcher import mcp_external_bridge as _bridge
        return getattr(_bridge, name)
    # v12 Research Intelligence Hub（统一获取/汇总/分析/概率预测/证据链）
    if name in ("ResearchHub", "quick_research", "research_report"):
        from stock_researcher.research_hub import ResearchHub, quick_research, research_report
        return {"ResearchHub": ResearchHub, "quick_research": quick_research,
                "research_report": research_report}[name]
    if name in ("ResearchAnalyzer", "EmpiricalForecastEngine", "AnalysisBundle",
                "compute_technical_metrics", "build_scenarios"):
        from stock_researcher import research_analysis as _ra
        return getattr(_ra, name)
    if name in ("LiveDataProvider", "DatasetLoader", "Dataset", "CollectedData",
                "FundDataClient", "FuturesDataClient", "AnnouncementClient", "EastmoneyClient",
                "normalize_quote_data", "infer_market", "DataAccessError"):
        from stock_researcher import research_data as _rd
        return getattr(_rd, name)
    if name == "RESEARCH_CAPABILITY_VERSION":
        from stock_researcher.constants import RESEARCH_CAPABILITY_VERSION
        return RESEARCH_CAPABILITY_VERSION
    if name in ("ResearchReport", "AssetAnalysis", "Evidence", "EvidenceLedger",
                "ForecastDistribution", "MarketQuote", "PriceSeries", "FundSnapshot",
                "FuturesCurve", "FuturesContract", "NewsItem", "Factor", "Scenario",
                "DataQualityReport", "report_to_markdown", "RESEARCH_SCHEMA_VERSION"):
        from stock_researcher import research_contracts as _rc
        if name == "RESEARCH_SCHEMA_VERSION":
            return _rc.SCHEMA_VERSION
        return getattr(_rc, name)
    # v13 报告导出层：IR 树 + Word/PPT/PDF/Markdown/JSON 注册表
    if name in ("Heading", "Paragraph", "Bullets", "MetricGrid", "CodeBlock",
                "Callout", "Section", "ReportDocument", "build_document",
                "coerce_document"):
        from stock_researcher import report_ir as _ir
        return getattr(_ir, name)
    if name in ("EXPORT_VERSION", "ALL_FORMATS", "ExportError", "normalize_format",
                "available_formats", "engines_for"):
        from stock_researcher import research_export as _rx
        return getattr(_rx, name)
    if name in ("export_report", "export_report_bytes", "report_export_status"):
        from stock_researcher import research_export as _rx
        return {"export_report": _rx.export,
                "export_report_bytes": _rx.export_bytes,
                "report_export_status": _rx.self_check}[name]
    # v14 研究闭环：批量研究 + 报告差异
    if name in ("BatchResearcher", "BatchResult", "BatchRow", "ReportDiff",
                "parse_symbols", "quality_rank", "meets_quality",
                "load_report", "research_many", "diff_reports",
                "compare_report_files"):
        from stock_researcher import research_batch as _rb
        return getattr(_rb, name)
    # v15 组合级研究
    if name in ("PortfolioResearcher", "PortfolioResult", "PortfolioRow",
                "Holding", "parse_holdings", "research_portfolio_many",
                "holdings_from_file"):
        from stock_researcher import research_portfolio as _rp
        return getattr(_rp, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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
    # v14 研究闭环（批量研究 / 报告差异）
    "BatchResearcher", "BatchResult", "BatchRow", "ReportDiff",
    "parse_symbols", "quality_rank", "meets_quality", "load_report",
    "research_many", "diff_reports", "compare_report_files",
    # v15 组合级研究
    "PortfolioResearcher", "PortfolioResult", "PortfolioRow", "Holding",
    "parse_holdings", "research_portfolio_many", "holdings_from_file",
]
__version__ = "15.0.0"
