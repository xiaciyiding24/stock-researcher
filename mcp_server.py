#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
stock-researcher MCP Server v11.0 kernel + v17.2 capability layer (29 tools)
===================================

v16.0：research_brief 默认启用案例预测，并支持 regime / track / client_id；
输出样本外验证、相似案例与条件化复核计划，工具总数保持 27。

🆕 v15.0 新增 1 工具（26 → 27）：
  - research_portfolio     组合级研究（多持仓加权聚合/集中度/风险标记）

🆕 v17.2 新增 2 工具（27 → 29）：
  - publish_research_share 发布行情、观点、预测与证据链分享
  - manage_research_share  分享查询/更新/撤回/可见性/授权/审计

🆕 v14.0 新增 2 工具（24 → 26）：
  - research_batch         多标的批量研究 + 对比表 + 数据质量门槛
  - diff_research_reports  两份研究简报差异，识别实质性变化

把全球智能投研能力通过 MCP 协议暴露给 Claude Code / Claude Desktop 等客户端。

🆕 v11.0 新增 6 工具（14 → 20）：
  - ai_analyze_futures     AI 期货专项（持仓/基差/龙虎榜/跨期套利）
  - ai_analyze_money_flow  AI 资金流（主力/北向/融资/ETF申赎）
  - ai_analyze_index_forecast AI 指数预测（PE分位/RS评分/多周期）
  - ai_analyze_portfolio   AI 组合诊断（业绩归因/再平衡/集中度）
  - get_futures_quote      期货行情查询（含夜盘）
  - predict_multi_horizon  多周期预测（1d/5d/1M/3M/6M）

支持的能力（按工具分类）：

1. 数据查询类（多源自动降级 + 交叉验证）：
   - get_stock_quote     A 股/港股/美股实时行情
   - get_fund_nav        基金净值
   - get_macro_data      宏观经济数据
   - get_futures_quote   期货行情（含夜盘）🆕
   - list_data_sources   数据源状态

2. AI 分析类（需配置 DEEPSEEK_API_KEY，11 类模板）：
   - ai_analyze_stock          股票深度解读
   - ai_analyze_fund           基金深度解读
   - ai_analyze_market_regime  市场体制判断
   - ai_analyze_master_council 大师圆桌综合
   - ai_analyze_macro_outlook  宏观环境解读
   - ai_analyze_risk_report    组合风险评估
   - ai_analyze_sector_rotation 板块轮动分析
   - ai_analyze_futures        期货专项分析 🆕
   - ai_analyze_money_flow     资金流分析 🆕
   - ai_analyze_index_forecast 指数预测 🆕
   - ai_analyze_portfolio      组合诊断 🆕

3. 量化分析类：
   - run_master_council        六位投资大师圆桌评分
   - quick_predict             单股量化预测评分（v7.0 七维）
   - predict_multi_horizon     多周期预测（1d/5d/1M/3M/6M）🆕

4. 研究闭环类（v12/v13/v14）：
   - research_brief          一键统一研究（多资产 + 证据链 + 概率区间）
   - analyze_local_dataset   本地 CSV/JSON/XLSX/PDF/文本摄入分析
   - export_report           导出 Word/PPT/PDF/Markdown/JSON
   - list_export_formats     查询当前环境可用的导出格式
   - research_batch          多标的批量研究 + 对比表 🆕
   - research_portfolio      组合级研究（加权聚合/集中度/风险标记）🆕
   - diff_research_reports   两份研究简报差异 🆕

5. 系统类：
   - get_skill_status    技能状态/版本/能力

启动方式（Claude Code mcpServers 配置）：
{
  "mcpServers": {
    "stock-researcher": {
      "command": "python",
      "args": ["./mcp_server.py"],
      "env": {
        "DEEPSEEK_API_KEY": "sk-...",
        "PYTHONDONTWRITEBYTECODE": "1"
      }
    }
  }
}
"""
from __future__ import annotations

import sys
import json
import logging
import asyncio
import inspect
from importlib import import_module
from pathlib import Path
from typing import Any, Dict, List, Optional

# 禁止生成 .pyc
sys.dont_write_bytecode = True

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("stock_researcher_mcp")

# MCP SDK 导入：兼容 mcp 1.x 的 FastMCP 与 mcp 2.x 的 MCPServer
try:
    from mcp.server.fastmcp import FastMCP
    HAS_MCP = True
except ImportError:
    try:
        from mcp.server.mcpserver import MCPServer as FastMCP
        HAS_MCP = True
    except ImportError as e:
        log.error(f"MCP SDK 不可用: {e}")
        log.error("请运行: pip install 'mcp>=1.0.0,<2' 或使用兼容的 mcp 2.x")
        HAS_MCP = False
        sys.exit(1)

# 加载 stock_researcher 各模块（延迟加载，避免循环依赖）
def _safe_import(module_name: str, items: list):
    """安全导入模块，缺失时返回 None 占位。"""
    try:
        mod = __import__(module_name, fromlist=items)
        return {item: getattr(mod, item, None) for item in items}
    except Exception as e:
        log.warning(f"导入 {module_name} 失败: {e}")
        return {item: None for item in items}


# 顶层导入核心模块
data_multi_source = _safe_import("stock_researcher.data_multi_source", [
    "get_router", "DataSource", "DataCategory", "DataFreshness",
    "QueryResult", "self_check", "ExternalMCPAdapter", "SOURCE_ROUTING",
])
ai_analysis_engine = _safe_import("stock_researcher.ai_analysis_engine", [
    "get_engine", "analyze", "self_check", "LLMConfig",
])
agents_master_council = _safe_import("stock_researcher.agents", [
    "MasterCouncil", "CouncilReport", "quick_master_council",
])
agents_master_input = _safe_import("stock_researcher.agents", [
    "MasterInput",
])
core_analyzer = _safe_import("stock_researcher.core_analyzer", [
    "StockResearcher",
])
prediction_v1100 = _safe_import("stock_researcher.prediction_v1100", [
    "predict_multi_horizon", "predict_horizon", "detect_asset_type",
    "calibrate_probability", "self_check",
])
research_hub_module = _safe_import("stock_researcher.research_hub", [
    "ResearchHub", "quick_research",
])
research_data_module = _safe_import("stock_researcher.research_data", [
    "DatasetLoader", "LiveDataProvider", "FundDataClient", "FuturesDataClient",
    "normalize_quote_data", "infer_market",
])
research_export_module = _safe_import("stock_researcher.research_export", [
    "export", "export_bytes", "render_text", "available_formats", "engines_for",
    "normalize_format", "self_check",
])
research_batch_module = _safe_import("stock_researcher.research_batch", [
    "BatchResearcher", "diff_reports", "compare_report_files", "parse_symbols",
])
research_portfolio_module = _safe_import("stock_researcher.research_portfolio", [
    "PortfolioResearcher", "parse_holdings", "research_portfolio_many",
    "holdings_from_file",
])
research_sharing_module = _safe_import("stock_researcher.research_sharing", [
    "ShareStore", "ShareError", "ShareValidationError", "ShareNotFoundError",
    "SharePermissionError", "ShareConflictError", "share_to_markdown",
])
constants = _safe_import("stock_researcher.constants", [
    "VERSION", "MARKET_CN", "MARKET_HK", "MARKET_US",
    "DISCLAIMER", "DOMESTIC_DIRECT_REQUIRED", "SCORE_MEANING",
])

server = FastMCP("stock-researcher")

VERSION = "17.2.1"

def _bounded_json(obj: Dict[str, Any], limit: int = 8000) -> str:
    """输出可解析且不超过 limit 的 JSON。

    直接对 JSON 字符串切片会切出半个文档，客户端解析失败后连 error 字段都读不到，
    所以放不下时退化成"只保留标量字段 + 如实说明省略了哪些键"。
    """
    for indent in (2, None):
        text = json.dumps(obj, ensure_ascii=False, indent=indent, default=str)
        if len(text) <= limit:
            return text
    slim: Dict[str, Any] = {}
    for key, value in obj.items():
        if isinstance(value, str):
            slim[key] = value[:120]
        elif isinstance(value, (bool, int, float)):
            slim[key] = value
    slim["truncated"] = True
    slim["omitted_keys"] = [k for k in obj if k not in slim]
    return json.dumps(slim, ensure_ascii=False, default=str)


def _clip_text(text: str, limit: int = 20000) -> str:
    """截断可读文本时留标记，免得调用方以为拿到了全文。"""
    return text if len(text) <= limit else text[:limit] + "\n\n…[已截断，完整内容请用 export_report 落盘]"


def _report_json(report: Any, limit: int = 20000) -> str:
    """返回可解析的研究简报 JSON；放不下时退化成同样可解析的瘦身信封。

    对 JSON 切片会让客户端一个字段都读不出来，不如如实说明超限并指向 export_report。
    """
    data = report.to_dict()
    for kwargs in ({"indent": 2}, {"separators": (",", ":")}):
        text = json.dumps(data, ensure_ascii=False, default=str, **kwargs)
        if len(text) <= limit:
            return text
    slim = {k: v[:120] if isinstance(v, str) else v
            for k, v in data.items() if isinstance(v, (bool, int, float, str))}
    slim.update(truncated=True, full_bytes=len(text),
                omitted_keys=[k for k in data if k not in slim],
                hint="简报超出返回长度，请用 export_report 落盘后读取")
    return json.dumps(slim, ensure_ascii=False, default=str)


def _module_error(module_name: str) -> str:
    return f"❌ 模块 {module_name} 未正确加载"


def _factory(mod: Dict[str, Any], key: str):
    """调用 _safe_import 取回的工厂函数，任何失败都收敛成 None。

    _safe_import 在模块导入失败时把符号置为 None；此时 mod[key]() 会抛 TypeError，
    而工厂函数本身也可能在构造阶段报错。MCP 工具需要返回结构化错误文本，
    让异常穿透会打断 stdio 帧，所以这里统一吞成 None，由调用方走 _module_error。
    """
    fn = mod.get(key)
    if not callable(fn):
        return None
    try:
        return fn()
    except Exception as e:
        log.warning(f"{key}() 构造失败: {e}")
        return None


# ============================================================================
# 1. 数据查询类工具
# ============================================================================

@server.tool()
async def get_stock_quote(code: str = "", market: str = "cn",
                          preferred_source: str = "") -> str:
    """v10.0 多源股票行情查询（akshare/东方财富API/新浪/yfinance 自动降级）。

    Args:
        code: 股票代码（A股：600519；港股：00700；美股：AAPL/TSLA/NVDA）
        market: 市场标识 (cn/hk/us)
        preferred_source: 优先数据源 (akshare/yfinance/finnhub/eastmoney_api)
    """
    router = _factory(data_multi_source, "get_router")
    if router is None:
        return _module_error("data_multi_source")

    try:
        result = await asyncio.to_thread(
            router.query_stock_quote,
            code=code, market=market,
            preferred=preferred_source or None,
        )
        output = {
            "success": result.success,
            "source": result.source,
            "market": result.market,
            "code": code,
            "latency_ms": result.latency_ms,
            "tried": result.tried_sources,
            "timestamp": result.timestamp,
        }
        if result.success:
            normalizer = research_data_module.get("normalize_quote_data")
            if normalizer:
                quote = normalizer(result.data, code, "stock", market, result.source)
                output["data"] = quote.to_dict()
                output["normalized"] = True
            else:
                output["data"] = result.data if isinstance(result.data, (dict, list)) else str(result.data)[:2000]
        else:
            output["error"] = result.error
        return _bounded_json(output, 6000)
    except Exception as e:
        return f"❌ 查询异常: {str(e)[:200]}"


@server.tool()
async def get_fund_nav(code: str = "", preferred_source: str = "") -> str:
    """v10.0 多源基金净值查询（akshare/东方财富API 自动降级）。

    Args:
        code: 基金代码（如 110011、000001）
        preferred_source: 优先数据源
    """
    router = _factory(data_multi_source, "get_router")
    if router is None:
        return _module_error("data_multi_source")

    try:
        result = await asyncio.to_thread(
            router.query_fund_nav,
            code=code,
            preferred=preferred_source or None,
        )
        output = {
            "success": result.success,
            "source": result.source,
            "code": code,
            "latency_ms": result.latency_ms,
            "tried": result.tried_sources,
            "timestamp": result.timestamp,
        }
        if result.success:
            data = result.data
            if hasattr(data, "to_dict"):
                data = data.to_dict("records")[:60]
            output["data"] = data if isinstance(data, (dict, list)) else str(data)[:2000]
        else:
            output["error"] = result.error
        FundClient = research_data_module.get("FundDataClient")
        if FundClient is not None:
            try:
                snapshot = await asyncio.to_thread(FundClient.snapshot, code)
                output["fund_snapshot"] = snapshot.to_dict()
                history = await asyncio.to_thread(FundClient.history, code, 30)
                if history:
                    output["recent_nav"] = {
                        "dates": history.dates[-10:], "navs": history.closes[-10:],
                        "source": history.source, "quality": history.quality,
                        "as_of": history.as_of,
                    }
            except Exception as exc:
                output["normalization_warning"] = str(exc)[:160]
        return _bounded_json(output, 8000)
    except Exception as e:
        return f"❌ 查询异常: {str(e)[:200]}"


@server.tool()
async def get_macro_data(macro_type: str = "gdp") -> str:
    """v10.0 宏观经济数据查询（GDP/CPI/PPI/PMI/M2）。

    Args:
        macro_type: 宏观数据类型
            gdp=GDP, cpi=CPI, ppi=PPI, pmi=PMI, m2=货币供应量M2
    """
    router = _factory(data_multi_source, "get_router")
    if router is None:
        return _module_error("data_multi_source")

    try:
        result = await asyncio.to_thread(router.query_macro, macro_type=macro_type)
        output = {
            "success": result.success,
            "macro_type": macro_type,
            "source": result.source,
            "latency_ms": result.latency_ms,
            "tried": result.tried_sources,
            "timestamp": result.timestamp,
        }
        if result.success:
            data = result.data
            if hasattr(data, "to_dict"):
                data = data.to_dict("records")[:40]
            output["data"] = data if isinstance(data, (dict, list)) else str(data)[:2000]
        else:
            output["error"] = result.error
        return _bounded_json(output, 6000)
    except Exception as e:
        return f"❌ 宏观查询异常: {str(e)[:200]}"


@server.tool()
async def list_data_sources() -> str:
    """v11.0 列出所有可用金融数据源状态与能力（含 v11.0 新增源）。无需参数。"""
    router = _factory(data_multi_source, "get_router")
    if router is None:
        return _module_error("data_multi_source")

    try:
        sources = await asyncio.to_thread(router.list_available_sources)
        health = await asyncio.to_thread(router.get_health_status)
        output = {
            "available_sources": {k: v for k, v in sources.items() if v},
            "source_health": health,
            "routing_rules": sum(1 for k in data_multi_source.get("SOURCE_ROUTING", {})),
            "categories": [c.value for c in data_multi_source["DataCategory"]],
            "v11_new_sources": ["sina", "xueqiu", "futures_exchange", "gtimg", "external_mcp"],
            "v11_new_categories": ["futures_history", "money_flow", "sentiment"],
            "v11_features": [
                "ETag/If-Modified-Since 缓存",
                "时效分级 (realtime/delayed_15m/closing/estimated)",
                "多源交叉验证 (query_with_validation)",
                "3σ 异常值检测 (detect_anomaly)",
            ],
            "v12_features": [
                "统一研究编排 research_brief",
                "CSV/JSON/XLSX/PDF 数据集摄入",
                "新闻去重/事件抽取/冲突合成",
                "股票/基金/期货因子与期限结构",
                "经验分布概率预测 + 样本外 Brier + 弃权",
                "可审计证据链与 Markdown/JSON 报告",
            ],
            "v13_features": [
                "格式无关 IR 文档树",
                "Word/PPT/PDF 纯标准库渲染器",
                "python-docx / python-pptx / reportlab 可选增强",
            ],
        }
        # 工具数与导出格式都按运行时真实状态反查，写死的数字会随版本漂移
        try:
            output["total_tools"] = len(await server.list_tools())
        except Exception:
            output["total_tools"] = 0
        check = research_export_module.get("self_check")
        if check is not None:
            try:
                output["export_formats"] = check().get("available", [])
            except Exception:
                output["export_formats"] = []
        return _bounded_json(output, 6000)
    except Exception as e:
        return f"❌ 查询失败: {str(e)}"


@server.tool()
async def get_futures_quote(code: str = "", preferred_source: str = "") -> str:
    """v11.0 期货行情查询（含主力/次主力/夜盘）。

    Args:
        code: 期货品种代码（如 AU、AU2502、CU.mian）
        preferred_source: 优先数据源（akshare / futures_exchange）
    """
    router = _factory(data_multi_source, "get_router")
    if router is None:
        return _module_error("data_multi_source")

    try:
        FClient = research_data_module.get("FuturesDataClient")

        async def _route() -> Any:
            return await asyncio.to_thread(
                router.query,
                "cn",
                data_multi_source["DataCategory"].FUTURES,
                preferred_source=preferred_source or None,
                code=code,
            )

        async def _normalize() -> Any:
            if FClient is None:
                return None
            return await asyncio.to_thread(FClient.quote, code)

        # 两条链路各自带多源降级，串行会把两倍超时叠成分钟级假死；并发跑取最大值。
        result, normalized = await asyncio.gather(_route(), _normalize(), return_exceptions=True)
        if isinstance(result, BaseException):
            raise result
        output = {
            "success": result.success,
            "source": result.source,
            "code": code,
            "latency_ms": result.latency_ms,
            "tried": result.tried_sources,
            "freshness": result.freshness,
            "timestamp": result.timestamp,
            "source_count": result.source_count,
            "confidence": result.confidence,
        }
        if result.success:
            data = result.data
            if hasattr(data, "to_dict"):
                data = data.to_dict("records")[:40]
            output["data"] = data if isinstance(data, (dict, list)) else str(data)[:2000]
        else:
            output["error"] = result.error
        if isinstance(normalized, BaseException):
            output["normalization_warning"] = str(normalized)[:160]
        elif normalized is not None and getattr(normalized, "valid", False):
            output["normalized_quote"] = normalized.to_dict()
        return _bounded_json(output, 8000)
    except Exception as e:
        return f"❌ 期货查询异常: {str(e)[:200]}"


# ============================================================================
# 2. AI 分析类工具
# ============================================================================

@server.tool()
async def ai_analyze_stock(
    code: str = "",
    name: str = "",
    price: str = "",
    change_pct: str = "",
    high: str = "",
    low: str = "",
    volume: str = "",
    amount: str = "",
    pe_ttm: str = "",
    pb: str = "",
    div_yield: str = "",
    roe: str = "",
    gross_margin: str = "",
    net_margin: str = "",
    revenue_yoy: str = "",
    profit_yoy: str = "",
    ma_status: str = "",
    macd: str = "",
    rsi: str = "",
    trend: str = "",
    score: str = "",
    short_term_view: str = "",
    medium_term_view: str = "",
    bull_count: str = "",
    bear_count: str = "",
    neutral_count: str = "",
) -> str:
    """v10.0 AI 深度解读股票（需配置 DEEPSEEK_API_KEY）。基于实时行情+财务+技术+预测数据生成专业研判。

    Args:
        code: 股票代码
        name: 股票名称
        price/current price, change_pct: 涨跌幅
        high/low: 今日最高/最低
        volume/amount: 成交量/成交额
        pe_ttm/pb/div_yield: 估值三件套
        roe/gross_margin/net_margin: 财务质量
        revenue_yoy/profit_yoy: 同比增长
        ma_status/macd/rsi/trend: 技术面
        score: 综合评分
        short_term_view/medium_term_view: 短中期方向
        bull_count/bear_count/neutral_count: 大师共识统计
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    context = {
        "code": code, "name": name or code, "market": "A股",
        "price": price, "change_pct": change_pct,
        "high": high, "low": low,
        "volume": volume, "amount": amount,
        "pe_ttm": pe_ttm, "pb": pb, "div_yield": div_yield,
        "roe": roe, "gross_margin": gross_margin, "net_margin": net_margin,
        "revenue_yoy": revenue_yoy, "profit_yoy": profit_yoy,
        "ma_status": ma_status or "N/A", "macd": macd or "N/A",
        "rsi": rsi or "N/A", "trend": trend or "N/A",
        "score": score, "short_term_view": short_term_view,
        "medium_term_view": medium_term_view,
        "bull_count": bull_count, "bear_count": bear_count,
        "neutral_count": neutral_count,
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "stock_analysis", context)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
            "tokens_used": result.tokens_used,
            "latency_ms": result.latency_ms,
            "code": code, "name": name,
            "timestamp": result.timestamp,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ AI 分析异常: {str(e)}"


@server.tool()
async def ai_analyze_fund(
    code: str = "",
    name: str = "",
    fund_type: str = "",
    ret_1m: str = "", ret_3m: str = "", ret_6m: str = "",
    ret_1y: str = "", ret_3y: str = "", ret_inception: str = "",
    vol: str = "", max_dd: str = "", sharpe: str = "", sortino: str = "",
    benchmark: str = "", alpha: str = "", beta: str = "", ir: str = "",
    top10_pct: str = "", industry_concentration: str = "", avg_pe: str = "",
    manager_name: str = "", manager_years: str = "",
    aum: str = "", rep_funds: str = "",
) -> str:
    """v10.0 AI 深度解读基金（需配置 DEEPSEEK_API_KEY）。

    Args:
        code: 基金代码
        name: 基金名称
        fund_type: 基金类型（股票/混合/债券/指数等）
        ret_1m/3m/6m/1y/3y/inception: 各阶段收益率
        vol: 年化波动率, max_dd: 最大回撤, sharpe/sortino: 风险调整收益
        benchmark/alpha/beta/ir: 相对基准
        top10_pct: 前十大持仓占比, industry_concentration: 行业集中度, avg_pe: 平均PE
        manager_name/manager_years: 经理姓名/从业年限
        aum: 管理规模（亿元）, rep_funds: 代表作品
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    context = {
        "code": code, "name": name or code, "fund_type": fund_type or "N/A",
        "ret_1m": ret_1m, "ret_3m": ret_3m, "ret_6m": ret_6m,
        "ret_1y": ret_1y, "ret_3y": ret_3y, "ret_inception": ret_inception,
        "vol": vol, "max_dd": max_dd, "sharpe": sharpe, "sortino": sortino,
        "benchmark": benchmark, "alpha": alpha, "beta": beta, "ir": ir,
        "top10_pct": top10_pct, "industry_concentration": industry_concentration, "avg_pe": avg_pe,
        "manager_name": manager_name, "manager_years": manager_years,
        "aum": aum, "rep_funds": rep_funds,
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "fund_analysis", context)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
            "tokens_used": result.tokens_used,
            "code": code, "name": name,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ AI 基金分析异常: {str(e)}"


@server.tool()
async def ai_analyze_market_regime(
    sh_close: str = "", sh_chg: str = "",
    sz_close: str = "", sz_chg: str = "",
    gem_close: str = "", gem_chg: str = "",
    hs300_close: str = "", hs300_chg: str = "",
    star50_close: str = "", star50_chg: str = "",       # v11.0 新增
    pct_above_ma20: str = "", pct_above_ma60: str = "",
    new_high_low_ratio: str = "", mcclellan: str = "",
    ad_ratio: str = "",                                  # v11.0 新增
    hs300_vol: str = "", cn_vix: str = "",
    vol_skew: str = "", pcr: str = "",                   # v11.0 新增
    north_bound: str = "", margin_change: str = "", margin_total: str = "",
    etf_flow: str = "",                                  # v11.0 新增
    ah_premium: str = "", hsi_chg: str = "",             # v11.0 新增
    usdcny_change: str = "",                             # v11.0 新增
    hurst: str = "", trend_structure: str = "", momentum_score: str = "",
    regime_label: str = "",                              # v11.0 新增
) -> str:
    """v11.0 AI 市场体制判断（牛/熊/震荡 + 多维证据：PCR/波动率曲面/AH 折溢价）。

    Args:
        sh_close/chg: 上证指数收盘/涨跌幅
        sz_close/chg: 深证成指
        gem_close/chg: 创业板指
        hs300_close/chg: 沪深300
        star50_close/chg: 科创50（v11.0 新增）
        pct_above_ma20/60: 站上 20/60 日均线个股占比
        new_high_low_ratio: 新高-新低比
        mcclellan: McClellan 指标
        ad_ratio: A/D 比率（v11.0 新增）
        hs300_vol: 沪深300 波动率
        cn_vix: 中国 ETF 期权隐含波动率
        vol_skew: 波动率曲面 skew（v11.0 新增）
        pcr: 期权看跌/看涨比率（v11.0 新增）
        north_bound: 北向资金 5 日累计
        margin_change/total: 融资余额变化/总量
        etf_flow: ETF 当日净申赎（v11.0 新增）
        ah_premium: AH 折溢价指数（v11.0 新增）
        hsi_chg: 港股恒生涨跌幅（v11.0 新增）
        usdcny_change: 美元/人民币变化（v11.0 新增）
        hurst: Hurst 指数
        trend_structure: 趋势结构评分
        momentum_score: 动量评分
        regime_label: 当前体制分类（v11.0 新增）
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    context = {
        "sh_close": sh_close, "sh_chg": sh_chg,
        "sz_close": sz_close, "sz_chg": sz_chg,
        "gem_close": gem_close, "gem_chg": gem_chg,
        "hs300_close": hs300_close, "hs300_chg": hs300_chg,
        "star50_close": star50_close or "N/A", "star50_chg": star50_chg or "N/A",
        "pct_above_ma20": pct_above_ma20, "pct_above_ma60": pct_above_ma60,
        "new_high_low_ratio": new_high_low_ratio, "mcclellan": mcclellan,
        "ad_ratio": ad_ratio or "N/A",
        "hs300_vol": hs300_vol, "cn_vix": cn_vix,
        "vol_skew": vol_skew or "N/A", "pcr": pcr or "N/A",
        "north_bound": north_bound, "margin_change": margin_change, "margin_total": margin_total,
        "etf_flow": etf_flow or "N/A",
        "ah_premium": ah_premium or "N/A", "hsi_chg": hsi_chg or "N/A",
        "usdcny_change": usdcny_change or "N/A",
        "hurst": hurst, "trend_structure": trend_structure, "momentum_score": momentum_score,
        "regime_label": regime_label or "未分类",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "market_regime", context)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 市场体制分析异常: {str(e)}"


@server.tool()
async def ai_analyze_master_council(
    target: str = "",
    buffett_view: str = "", graham_view: str = "",
    lynch_view: str = "", soros_view: str = "",
    fisher_view: str = "", marks_view: str = "",
    bull_count: str = "", bear_count: str = "",
    neutral_count: str = "", avg_confidence: str = "",
    context: str = "",
) -> str:
    """v10.0 AI 大师圆桌综合（基于 6 位大师观点 + 量化数据）。

    Args:
        target: 分析标的
        buffett_view/graham_view/lynch_view/soros_view/fisher_view/marks_view: 6 位大师观点
        bull_count/bear_count/neutral_count: 多空中性统计
        avg_confidence: 平均置信度
        context: 综合数据（如量化评分、估值等）
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    ctx = {
        "target": target,
        "buffett_view": buffett_view or "未提供",
        "graham_view": graham_view or "未提供",
        "lynch_view": lynch_view or "未提供",
        "soros_view": soros_view or "未提供",
        "fisher_view": fisher_view or "未提供",
        "marks_view": marks_view or "未提供",
        "bull_count": bull_count, "bear_count": bear_count,
        "neutral_count": neutral_count, "avg_confidence": avg_confidence,
        "context": context or "无额外数据",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "master_council", ctx)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
            "target": target,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 圆桌分析异常: {str(e)}"


@server.tool()
async def ai_analyze_macro_outlook(
    gdp_yoy: str = "", pmi_mfg: str = "", pmi_non_mfg: str = "",
    industrial_yoy: str = "",                            # v11.0 新增
    real_estate_yoy: str = "", retail_yoy: str = "",     # v11.0 新增
    export_yoy: str = "",                                # v11.0 新增
    cpi_yoy: str = "", ppi_yoy: str = "",
    core_cpi_yoy: str = "",                              # v11.0 新增
    m2_yoy: str = "", tsf_yoy: str = "", new_loans: str = "",
    new_deposits: str = "",                              # v11.0 新增
    lpr_1y: str = "", lpr_5y: str = "", bond_10y: str = "",
    dr007: str = "",                                     # v11.0 新增
    dxy: str = "", usdcny: str = "", cn_us_spread: str = "",
    cn_us_short_spread: str = "",                        # v11.0 新增
    fed_funds: str = "",                                 # v11.0 新增
) -> str:
    """v11.0 AI 宏观环境解读（增强房地产/社零/出口/DR007）。

    Args:
        gdp_yoy: GDP 同比
        pmi_mfg/non_mfg: 制造业/非制造业 PMI
        industrial_yoy: 工业增加值同比（v11.0 新增）
        real_estate_yoy: 房地产销售面积同比（v11.0 新增）
        retail_yoy: 社零同比（v11.0 新增）
        export_yoy: 出口同比（v11.0 新增）
        cpi_yoy/ppi_yoy: CPI/PPI 同比
        core_cpi_yoy: 核心 CPI（v11.0 新增）
        m2_yoy: M2 同比, tsf_yoy: 社融存量同比, new_loans: 新增贷款
        new_deposits: 新增人民币存款（v11.0 新增）
        lpr_1y/5y: 1 年/5 年期 LPR
        bond_10y: 10 年期国债收益率
        dr007: DR007（v11.0 新增）
        dxy: 美元指数, usdcny: 人民币汇率, cn_us_spread: 中美利差
        cn_us_short_spread: 中美短端利差（v11.0 新增）
        fed_funds: 美联储隔夜利率（v11.0 新增）
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    ctx = {
        "gdp_yoy": gdp_yoy, "pmi_mfg": pmi_mfg, "pmi_non_mfg": pmi_non_mfg,
        "industrial_yoy": industrial_yoy or "N/A",
        "real_estate_yoy": real_estate_yoy or "N/A",
        "retail_yoy": retail_yoy or "N/A", "export_yoy": export_yoy or "N/A",
        "cpi_yoy": cpi_yoy, "ppi_yoy": ppi_yoy,
        "core_cpi_yoy": core_cpi_yoy or "N/A",
        "m2_yoy": m2_yoy, "tsf_yoy": tsf_yoy, "new_loans": new_loans,
        "new_deposits": new_deposits or "N/A",
        "lpr_1y": lpr_1y, "lpr_5y": lpr_5y, "bond_10y": bond_10y,
        "dr007": dr007 or "N/A",
        "dxy": dxy, "usdcny": usdcny, "cn_us_spread": cn_us_spread,
        "cn_us_short_spread": cn_us_short_spread or "N/A",
        "fed_funds": fed_funds or "N/A",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "macro_outlook", ctx)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 宏观分析异常: {str(e)}"


@server.tool()
async def ai_analyze_risk_report(
    total_value: str = "", holdings_count: str = "", cash_pct: str = "",
    industry_hhi: str = "", max_weight_pct: str = "",
    last_rebalance_days: str = "", style_drift: str = "",  # v11.0 新增
    portfolio_vol: str = "", max_dd_1y: str = "", max_dd_3y: str = "",
    var_95: str = "", var_99: str = "", es_95: str = "",
    stress_2008: str = "", stress_covid: str = "", ir_shock: str = "",
    inflation_shock: str = "",                              # v11.0 新增
    beta_market: str = "", beta_size: str = "", beta_value: str = "",
    beta_momentum: str = "", beta_quality: str = "",
    avg_daily_turnover: str = "",                           # v11.0 新增
    days_to_liquidate: str = "", limit_up_holding_pct: str = "",  # v11.0 新增
    suspended_holding: str = "",                            # v11.0 新增
    highest_corr_pair: str = "", highest_corr_value: str = "",  # v11.0 新增
    lowest_corr_pair: str = "", lowest_corr_value: str = "",     # v11.0 新增
) -> str:
    """v11.0 AI 组合风险评估报告（增强流动性风险 / 相关性矩阵 / 通胀冲击）。

    Args:
        total_value/holdings_count/cash_pct: 组合规模/数量/现金比例
        industry_hhi: 行业集中度
        max_weight_pct: 个股最大权重
        last_rebalance_days: 上次调仓天数（v11.0 新增）
        style_drift: 风格漂移指标（v11.0 新增）
        portfolio_vol: 组合波动率
        max_dd_1y/3y: 1年/3年最大回撤
        var_95/99: VaR 95%/99%
        es_95: Expected Shortfall 95%
        stress_2008/covid: 2008/2020 压力测试
        ir_shock: 利率+100bp冲击
        inflation_shock: 通胀+200bp冲击（v11.0 新增）
        beta_market/size/value/momentum/quality: 因子暴露
        avg_daily_turnover: 持仓平均日成交额（v11.0 新增）
        days_to_liquidate: 变现 5% 用时（v11.0 新增）
        limit_up_holding_pct: 涨停板持仓占比（v11.0 新增）
        suspended_holding: 停牌/退市风险持仓（v11.0 新增）
        highest_corr_pair/value: 最高相关对（v11.0 新增）
        lowest_corr_pair/value: 最低相关对（v11.0 新增）
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    ctx = {
        "total_value": total_value, "holdings_count": holdings_count, "cash_pct": cash_pct,
        "industry_hhi": industry_hhi, "max_weight_pct": max_weight_pct,
        "last_rebalance_days": last_rebalance_days or "N/A",
        "style_drift": style_drift or "N/A",
        "portfolio_vol": portfolio_vol, "max_dd_1y": max_dd_1y, "max_dd_3y": max_dd_3y,
        "var_95": var_95, "var_99": var_99, "es_95": es_95,
        "stress_2008": stress_2008, "stress_covid": stress_covid, "ir_shock": ir_shock,
        "inflation_shock": inflation_shock or "N/A",
        "beta_market": beta_market, "beta_size": beta_size, "beta_value": beta_value,
        "beta_momentum": beta_momentum, "beta_quality": beta_quality,
        "avg_daily_turnover": avg_daily_turnover or "N/A",
        "days_to_liquidate": days_to_liquidate or "N/A",
        "limit_up_holding_pct": limit_up_holding_pct or "N/A",
        "suspended_holding": suspended_holding or "N/A",
        "highest_corr_pair": highest_corr_pair or "N/A",
        "highest_corr_value": highest_corr_value or "N/A",
        "lowest_corr_pair": lowest_corr_pair or "N/A",
        "lowest_corr_value": lowest_corr_value or "N/A",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "risk_report", ctx)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 风险评估异常: {str(e)}"


@server.tool()
async def ai_analyze_sector_rotation(
    rps_top10: str = "", rps_bottom10: str = "",
    inflow_top5: str = "", outflow_bottom5: str = "",
    smart_money_inflow_top3: str = "",                       # v11.0 新增
    smart_money_outflow_top3: str = "",                      # v11.0 新增
    etf_inflow_top3: str = "", etf_outflow_top3: str = "",   # v11.0 新增
    all_pe_pct: str = "", all_pb_pct: str = "",
    hot_themes: str = "",
) -> str:
    """v11.0 AI 板块轮动分析（增强聪明钱动向 + ETF 申赎方向）。

    Args:
        rps_top10: RPS 排名前 10 行业
        rps_bottom10: RPS 排名后 10 行业
        inflow_top5: 5日资金流入前 5
        outflow_bottom5: 5日资金流处前 5
        smart_money_inflow_top3: 聪明钱净流入前 3（v11.0 新增）
        smart_money_outflow_top3: 聪明钱净流出前 3（v11.0 新增）
        etf_inflow_top3: ETF 净申购前 3（v11.0 新增）
        etf_outflow_top3: ETF 净赎回前 3（v11.0 新增）
        all_pe_pct/all_pb_pct: 全A PE/PB 历史分位
        hot_themes: 当前热门主题
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    ctx = {
        "rps_top10": rps_top10 or "无数据",
        "rps_bottom10": rps_bottom10 or "无数据",
        "inflow_top5": inflow_top5 or "无数据",
        "outflow_bottom5": outflow_bottom5 or "无数据",
        "smart_money_inflow_top3": smart_money_inflow_top3 or "无数据",
        "smart_money_outflow_top3": smart_money_outflow_top3 or "无数据",
        "etf_inflow_top3": etf_inflow_top3 or "无数据",
        "etf_outflow_top3": etf_outflow_top3 or "无数据",
        "all_pe_pct": all_pe_pct, "all_pb_pct": all_pb_pct,
        "hot_themes": hot_themes or "无数据",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "sector_rotation", ctx)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 板块轮动分析异常: {str(e)}"


# ============================================================================
# 2.5 v11.0 新增 AI 工具（4 个）
# ============================================================================

@server.tool()
async def ai_analyze_futures(
    contract: str = "",
    symbol: str = "",
    exchange: str = "SHFE",
    delivery_month: str = "",
    price: str = "", change: str = "", change_pct: str = "",
    open: str = "", high: str = "", low: str = "", prev_settlement: str = "",
    open_interest: str = "", volume: str = "", oi_change: str = "",
    turnover: str = "",
    spot_price: str = "", basis: str = "", basis_pct: str = "",
    spread_near_far: str = "", roll_yield: str = "",
    top5_long: str = "", top5_short: str = "",
    oi_concentration: str = "", long_short_ratio: str = "",
    inventory: str = "", inventory_chg: str = "", spot_premium: str = "",
    atr: str = "", vol_20d: str = "", vol_60d: str = "",
    forecast_5d: str = "", forecast_20d: str = "",
) -> str:
    """v11.0 AI 期货专项分析（持仓/基差/龙虎榜/跨期套利/展期收益）。

    Args:
        contract: 合约代码（如 AU2502）
        symbol: 品种（AU/CU/AG 等）
        exchange: 交易所（SHFE/DCE/CZCE/CFFEX）
        delivery_month: 交割月份
        price/change/change_pct: 最新价/涨跌/涨跌幅
        open/high/low/prev_settlement: 今开/最高/最低/昨结
        open_interest/volume/oi_change/turnover: 持仓量/成交量/日增仓/成交额
        spot_price/basis/basis_pct: 现货价/基差/基差率
        spread_near_far: 近月-远月价差
        roll_yield: 展期收益年化
        top5_long/top_short: 前 5 多/空持仓
        oi_concentration/long_short_ratio: 净持仓集中度/多空比
        inventory/inventory_chg/spot_premium: 库存/库存环比/现货升贴水
        atr/vol_20d/vol_60d: ATR/20日波动率/60日波动率
        forecast_5d/forecast_20d: 5日/20日预测置信区间
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    context = {
        "contract": contract, "symbol": symbol, "exchange": exchange,
        "delivery_month": delivery_month or "主力",
        "price": price, "change": change, "change_pct": change_pct,
        "open": open, "high": high, "low": low,
        "prev_settlement": prev_settlement or "N/A",
        "open_interest": open_interest, "volume": volume,
        "oi_change": oi_change or "N/A", "turnover": turnover or "N/A",
        "spot_price": spot_price or "N/A",
        "basis": basis or "N/A", "basis_pct": basis_pct or "N/A",
        "spread_near_far": spread_near_far or "N/A",
        "roll_yield": roll_yield or "N/A",
        "top5_long": top5_long or "N/A", "top5_short": top5_short or "N/A",
        "oi_concentration": oi_concentration or "N/A",
        "long_short_ratio": long_short_ratio or "N/A",
        "inventory": inventory or "N/A", "inventory_chg": inventory_chg or "N/A",
        "spot_premium": spot_premium or "N/A",
        "atr": atr or "N/A", "vol_20d": vol_20d or "N/A", "vol_60d": vol_60d or "N/A",
        "forecast_5d": forecast_5d or "N/A",
        "forecast_20d": forecast_20d or "N/A",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "futures_analysis", context)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
            "contract": contract,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 期货分析异常: {str(e)}"


@server.tool()
async def ai_analyze_money_flow(
    code: str = "", name: str = "",
    main_net_inflow: str = "", super_large_net: str = "",
    large_net: str = "", medium_net: str = "",
    small_net: str = "", main_pct: str = "",
    north_1d: str = "", north_5d: str = "", north_20d: str = "",
    north_holding_pct: str = "",
    margin_balance: str = "", margin_1d: str = "", margin_5d: str = "",
    short_balance: str = "", margin_buy_pct: str = "",
    etf_name: str = "", etf_flow_1d: str = "", etf_flow_5d: str = "",
    etf_premium: str = "",
    smart_money_score: str = "", abnormal_orders: str = "",
    smart_money_direction: str = "",
    limit_up_count: str = "", limit_down_count: str = "",
    abnormal_amplitude_count: str = "", abnormal_volume_count: str = "",
) -> str:
    """v11.0 AI 资金流分析（主力+北向+融资+ETF+聪明钱）。

    Args:
        code/name: 标的代码/名称
        main_net_inflow/super_large_net/large_net/medium_net/small_net: 各级资金净流入
        main_pct: 主力净流入占比
        north_1d/5d/20d: 北向持股 1/5/20日变化
        north_holding_pct: 北向持股比例
        margin_balance/1d/5d: 融资余额及变化
        short_balance: 融券余额
        margin_buy_pct: 融资买入额占比
        etf_name/flow_1d/flow_5d: 对应 ETF 名称及净申赎
        etf_premium: ETF 折溢价率
        smart_money_score: 聪明钱评分 0-100
        abnormal_orders: 异常订单笔数
        smart_money_direction: 大单净买入方向（买入/卖出/中性）
        limit_up_count/limit_down_count: 5日涨停/跌停次数
        abnormal_amplitude_count: 振幅异常次数
        abnormal_volume_count: 成交量异动次数
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    context = {
        "code": code, "name": name or code,
        "main_net_inflow": main_net_inflow, "super_large_net": super_large_net,
        "large_net": large_net, "medium_net": medium_net,
        "small_net": small_net, "main_pct": main_pct,
        "north_1d": north_1d or "N/A", "north_5d": north_5d or "N/A",
        "north_20d": north_20d or "N/A",
        "north_holding_pct": north_holding_pct or "N/A",
        "margin_balance": margin_balance or "N/A",
        "margin_1d": margin_1d or "N/A", "margin_5d": margin_5d or "N/A",
        "short_balance": short_balance or "N/A",
        "margin_buy_pct": margin_buy_pct or "N/A",
        "etf_name": etf_name or "N/A", "etf_flow_1d": etf_flow_1d or "N/A",
        "etf_flow_5d": etf_flow_5d or "N/A",
        "etf_premium": etf_premium or "N/A",
        "smart_money_score": smart_money_score or "N/A",
        "abnormal_orders": abnormal_orders or "N/A",
        "smart_money_direction": smart_money_direction or "中性",
        "limit_up_count": limit_up_count or "0",
        "limit_down_count": limit_down_count or "0",
        "abnormal_amplitude_count": abnormal_amplitude_count or "0",
        "abnormal_volume_count": abnormal_volume_count or "0",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "money_flow_analysis", context)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
            "code": code, "name": name,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 资金流分析异常: {str(e)}"


@server.tool()
async def ai_analyze_index_forecast(
    code: str = "", name: str = "",
    price: str = "", change_pct: str = "",
    pe_ttm: str = "", pe_pct_10y: str = "", pe_pct_5y: str = "",
    pb_pct_10y: str = "", div_yield: str = "",
    ma20: str = "", ma60: str = "", ma120: str = "",
    ma_position: str = "", rsi: str = "", macd: str = "",
    rs_20d_vs_hs300: str = "", rs_60d_vs_hs300: str = "", rps_pct: str = "",
    adx: str = "", trend_score: str = "", momentum_score: str = "",
    tsf_yoy: str = "", bond_10y: str = "",
    industrial_yoy: str = "", dxy: str = "",
    forecast_1m_direction: str = "", forecast_1m_prob: str = "",
    forecast_3m_direction: str = "", forecast_3m_prob: str = "",
    forecast_6m_direction: str = "", forecast_6m_prob: str = "",
) -> str:
    """v11.0 AI 指数预测（PE分位+RS评分+多周期方向）。

    Args:
        code/name: 指数代码/名称
        price/change_pct: 最新点位/涨跌幅
        pe_ttm: PE-TTM
        pe_pct_10y/pe_pct_5y: 10年/5年 PE 分位
        pb_pct_10y: PB 分位
        div_yield: 股息率
        ma20/60/120: 20/60/120 日均线
        ma_position: 当前相对位置
        rsi/macd: 技术指标
        rs_20d_vs_hs300/rs_60d_vs_hs300: 相对沪深 300 强度
        rps_pct: RPS 百分位
        adx: 趋势强度
        trend_score/momentum_score: 趋势/动量评分 0-100
        tsf_yoy: 社融存量同比
        bond_10y: 10 年期国债收益率
        industrial_yoy: 工业增加值同比
        dxy: 美元指数
        forecast_1m/3m/6m_direction/prob: 多周期方向预测
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    context = {
        "code": code, "name": name or code,
        "price": price, "change_pct": change_pct,
        "pe_ttm": pe_ttm, "pe_pct_10y": pe_pct_10y, "pe_pct_5y": pe_pct_5y,
        "pb_pct_10y": pb_pct_10y, "div_yield": div_yield,
        "ma20": ma20, "ma60": ma60, "ma120": ma120,
        "ma_position": ma_position or "N/A",
        "rsi": rsi or "N/A", "macd": macd or "N/A",
        "rs_20d_vs_hs300": rs_20d_vs_hs300 or "N/A",
        "rs_60d_vs_hs300": rs_60d_vs_hs300 or "N/A",
        "rps_pct": rps_pct or "N/A",
        "adx": adx or "N/A", "trend_score": trend_score or "N/A",
        "momentum_score": momentum_score or "N/A",
        "tsf_yoy": tsf_yoy or "N/A", "bond_10y": bond_10y or "N/A",
        "industrial_yoy": industrial_yoy or "N/A", "dxy": dxy or "N/A",
        "forecast_1m_direction": forecast_1m_direction or "中性",
        "forecast_1m_prob": forecast_1m_prob or "50",
        "forecast_3m_direction": forecast_3m_direction or "中性",
        "forecast_3m_prob": forecast_3m_prob or "50",
        "forecast_6m_direction": forecast_6m_direction or "中性",
        "forecast_6m_prob": forecast_6m_prob or "50",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "index_forecast", context)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
            "code": code,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 指数预测异常: {str(e)}"


@server.tool()
async def ai_analyze_portfolio(
    total_value: str = "", holdings_count: str = "", cash_pct: str = "",
    annual_return: str = "", benchmark_return: str = "", alpha: str = "",
    allocation_contribution: str = "", selection_contribution: str = "",
    interaction_contribution: str = "",
    holdings_detail: str = "",
    industry_hhi: str = "", max_weight_pct: str = "", top3_pct: str = "",
    size_exposure: str = "", value_growth_exposure: str = "",
    quality_score: str = "", momentum_score: str = "",
    last_rebalance_days: str = "", target_drift: str = "",
    suggested_turnover: str = "", rebalance_method: str = "",
    current_dd: str = "", max_dd_1y: str = "", dd_recovery_days: str = "",
) -> str:
    """v11.0 AI 组合诊断（业绩归因+再平衡+风格漂移+集中度）。

    Args:
        total_value/holdings_count/cash_pct: 组合规模/数量/现金比例
        annual_return/benchmark_return/alpha: 收益/基准/alpha
        allocation_contribution: 行业配置贡献
        selection_contribution: 个股选择贡献
        interaction_contribution: 交互作用贡献
        holdings_detail: 持仓明细（前 10）
        industry_hhi/max_weight_pct/top3_pct: 集中度
        size_exposure/value_growth_exposure: 风格暴露
        quality_score/momentum_score: 质量/动量得分 0-10
        last_rebalance_days: 上次调仓天数
        target_drift: 目标偏离度
        suggested_turnover: 建议调仓幅度
        rebalance_method: 再平衡方式（定期/阈值/智能）
        current_dd/max_dd_1y: 当前/最大回撤
        dd_recovery_days: 回撤恢复天数
    """
    engine = _factory(ai_analysis_engine, "get_engine")
    if engine is None:
        return _module_error("ai_analysis_engine")

    ctx = {
        "total_value": total_value, "holdings_count": holdings_count, "cash_pct": cash_pct,
        "annual_return": annual_return or "N/A",
        "benchmark_return": benchmark_return or "N/A",
        "alpha": alpha or "N/A",
        "allocation_contribution": allocation_contribution or "N/A",
        "selection_contribution": selection_contribution or "N/A",
        "interaction_contribution": interaction_contribution or "N/A",
        "holdings_detail": holdings_detail or "无明细",
        "industry_hhi": industry_hhi, "max_weight_pct": max_weight_pct,
        "top3_pct": top3_pct or "N/A",
        "size_exposure": size_exposure or "0.5",
        "value_growth_exposure": value_growth_exposure or "0.5",
        "quality_score": quality_score or "N/A", "momentum_score": momentum_score or "N/A",
        "last_rebalance_days": last_rebalance_days or "N/A",
        "target_drift": target_drift or "N/A",
        "suggested_turnover": suggested_turnover or "N/A",
        "rebalance_method": rebalance_method or "N/A",
        "current_dd": current_dd or "N/A", "max_dd_1y": max_dd_1y or "N/A",
        "dd_recovery_days": dd_recovery_days or "N/A",
    }
    try:
        result = await asyncio.to_thread(engine.analyze, "portfolio_diagnosis", ctx)
        output = {
            "success": result.success,
            "is_fallback": result.is_fallback,
            "model": result.model,
        }
        if result.error:
            output["error"] = result.error
        output["analysis"] = _clip_text(result.content, 8000)
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 组合诊断异常: {str(e)}"


# ============================================================================
# 3. 量化分析类工具
# ============================================================================

@server.tool()
async def run_master_council(code: str = "") -> str:
    """v9.5 大师圆桌共识评分（6位投资大师加权共识）。

    Args:
        code: 股票代码（A股 6位数字）
    """
    quick = agents_master_council["quick_master_council"]
    if quick is None:
        return _module_error("agents_master_council")

    try:
        report = await asyncio.to_thread(quick, code)
        if report is None:
            return f"❌ 无法获取 {code} 数据（数据源可能不可用）"

        # 格式化输出
        output = {
            "code": report.code,
            "name": report.name,
            "price": report.price,
            "consensus_score": getattr(report, "consensus_score", None),
            "consensus_signal": getattr(report, "consensus_signal", None),
            "agreement_ratio": getattr(report, "agreement_ratio", None),
            "bull_count": sum(1 for r in report.results if getattr(r, "score", 0) > 20),
            "bear_count": sum(1 for r in report.results if getattr(r, "score", 0) < -20),
            "neutral_count": sum(1 for r in report.results if -20 <= getattr(r, "score", 0) <= 20),
            "master_views": [
                {
                    "master": r.master,
                    "score": getattr(r, "score", None),
                    "signal": getattr(r, "signal", None),
                    "key_points": getattr(r, "key_points", [])[:3],
                } for r in report.results
            ],
        }
        return _bounded_json(output, 6000)
    except Exception as e:
        return f"❌ 圆桌评分异常: {str(e)}"


@server.tool()
async def quick_predict(code: str = "") -> str:
    """v7.0 量化预测评分（七维评分 + 多周期预测）。

    Args:
        code: 股票代码
    """
    try:
        Researcher = core_analyzer["StockResearcher"]
        if Researcher is None:
            return _module_error("core_analyzer")
        researcher = await asyncio.to_thread(Researcher, code)
        result = await asyncio.to_thread(researcher.full_analysis)
        return _bounded_json({"result": result if isinstance(result, dict)
                              else str(result)}, 6000)
    except Exception as e:
        return f"❌ 预测异常: {str(e)}"


@server.tool()
async def predict_multi_horizon(code: str = "", prices: str = "",
                                 regime: str = "", horizons: str = "",
                                 calibrate: bool = False) -> str:
    """v11.0 多周期预测（1d/5d/1M/3M/6M，股票/基金/期货/指数通用）。

    Args:
        code: 资产代码（如 600519、000001、AU2502、idx:000300）
        prices: 可选历史价格序列（逗号分隔，如 "100,101,102,...，留空自动拉取）
        regime: 当前市场体制（bullish/bearish/neutral，可选）
        horizons: 周期列表（逗号分隔，如 "1d,5d,1M"，留空用全部）
        calibrate: 是否用本地已解析的历史预测校准概率；无落盘记录时自动退回原始值
    """
    predict_fn = prediction_v1100["predict_multi_horizon"]
    if predict_fn is None:
        return _module_error("prediction_v1100")

    try:
        # 解析价格序列
        price_list: Optional[List[float]] = None
        if prices:
            try:
                price_list = [float(x.strip()) for x in prices.split(",") if x.strip()]
            except ValueError:
                return f"❌ prices 参数格式错误，应为逗号分隔的数字"

        # 解析周期
        h_list: Optional[List[str]] = None
        if horizons:
            h_list = [h.strip() for h in horizons.split(",") if h.strip()]

        result = await asyncio.to_thread(
            predict_fn, code=code,
            prices=price_list,
            regime=regime or None,
            horizons=h_list,
            calibrate=bool(calibrate),
        )
        output = {
            "code": result.code,
            "name": result.name,
            "asset_type": result.asset_type,
            "horizons": {k: v.to_dict() for k, v in result.horizons.items()},
            "overall_signal": result.overall_signal,
            "overall_confidence": result.overall_confidence,
            "timestamp": result.timestamp,
            "latency_ms": result.latency_ms,
            "disclaimer": result.disclaimer,
        }
        return _bounded_json(output, 10000)
    except Exception as e:
        return f"❌ 多周期预测异常: {str(e)}"


# ============================================================================
# 4. 统一研究、导出与系统类工具
# ============================================================================

@server.tool()
async def research_brief(symbol: str = "", question: str = "",
                         asset_type: str = "", market: str = "",
                         days: int = 250, include_news: bool = True,
                         include_flow: bool = True,
                         include_fundamentals: bool = True,
                         futures_contracts: str = "", spot_price: str = "",
                         output_format: str = "json", regime: str = "unknown",
                         track: bool = False, client_id: str = "") -> str:
    """一键统一研究：实时/历史数据 + 新闻/资金/基本面 + 多资产分析 + 概率区间 + 证据链。

    Args:
        symbol: 标的代码（600519 / hk:00700 / us:AAPL / 110022 / AU2502 / idx:000300）
        question: 研究问题，可为空
        asset_type: stock/fund/index/futures；留空自动识别
        market: cn/hk/us/global；留空自动识别
        days: 历史窗口
        include_news/include_flow/include_fundamentals: 是否并行获取对应信息
        futures_contracts: 期货期限结构合约列表（逗号分隔，如 "RB2601,RB2605,RB2610"）；
            留空则不建曲线——基差/展期结论不会因为没传合约而凭空出现
        spot_price: 现货价格，配合 futures_contracts 才能算基差
        output_format: json 或 markdown
        regime: 市场体制标签（unknown/bull/bear/range），用于案例匹配
        track: 是否将未弃权预测写入本地跟踪账本
        client_id: 可选安全客户标识，用于记录研究行为事件
    """
    try:
        Hub = research_hub_module.get("ResearchHub")
        if Hub is None:
            return _module_error("research_hub")
        contracts = [c.strip().upper() for c in futures_contracts.split(",") if c.strip()]
        spot = None
        if str(spot_price).strip():
            try:
                spot = float(str(spot_price).replace(",", "").strip())
            except ValueError:
                return json.dumps({"status": "error", "error": "spot_price 必须是数字"},
                                  ensure_ascii=False)
        tracker = None
        behavior = None
        if track:
            from stock_researcher.evolution_prediction_tracker import PredictionTracker
            tracker = PredictionTracker()
        if client_id:
            from stock_researcher.advisor import UserBehaviorTracker
            behavior = UserBehaviorTracker()
        report = await asyncio.to_thread(
            Hub(tracker=tracker, behavior_analytics=behavior).analyze, symbol, question=question,
            asset_type=asset_type or None, market=market or None,
            history_days=int(days), include_news=bool(include_news),
            include_flow=bool(include_flow),
            include_fundamentals=bool(include_fundamentals),
            futures_contracts=contracts or None, spot_price=spot,
            regime=regime or "unknown", track=bool(track), client_id=client_id,
        )
        if output_format.lower() == "markdown":
            return _clip_text(Hub.to_markdown(report))
        return _report_json(report)
    except Exception as exc:
        return json.dumps({"status": "error", "error": str(exc)[:300]},
                          ensure_ascii=False)


@server.tool()
async def analyze_local_dataset(path: str = "", symbol: str = "",
                                asset_type: str = "", mapping_json: str = "") -> str:
    """分析本地 CSV/TSV/JSON/XLSX/PDF/文本数据集，输出证据链研究简报。

    Args:
        path: 本地文件路径
        symbol: 标的代码；留空使用文件名
        asset_type: stock/fund/index/futures；留空自动识别
        mapping_json: 可选字段映射 JSON，例如 {"close":"收盘价","date":"日期"}
    """
    try:
        Hub = research_hub_module.get("ResearchHub")
        if Hub is None:
            return _module_error("research_hub")
        mapping = json.loads(mapping_json) if mapping_json.strip() else None
        report = await asyncio.to_thread(
            Hub().analyze_dataset, path, symbol=symbol,
            asset_type=asset_type or "", mapping=mapping,
        )
        return _report_json(report)
    except Exception as exc:
        return json.dumps({"status": "error", "error": str(exc)[:300]},
                          ensure_ascii=False)


@server.tool()
async def export_report(path: str = "", fmt: str = "docx",
                        report_json: str = "", symbol: str = "",
                        question: str = "", engine: str = "auto") -> str:
    """把研究简报导出成 Word / PPT / PDF / Markdown / JSON / 纯文本文件。

    两种用法：给了 report_json 就直接转格式；只给 symbol 则现跑一份简报再导出。

    Args:
        path: 输出路径，必填。扩展名与 fmt 不一致时按 fmt 纠正。
        fmt: docx/pptx/pdf/markdown/json/text，接受 word/ppt/md 别名
        report_json: research_brief 或 analyze_local_dataset 返回的 JSON 文本
        symbol: 未给 report_json 时，按此代码现场生成研究简报
        question: 现场生成简报时的问题，可为空
        engine: auto / stdlib / python-docx / python-pptx / reportlab
    """
    export = research_export_module.get("export")
    if export is None:
        return _module_error("research_export")
    if not str(path).strip():
        return json.dumps({"success": False, "error": "必须显式给出 path，避免把报告写进未知目录"},
                          ensure_ascii=False)
    try:
        if report_json.strip():
            payload: Any = json.loads(report_json)
        elif str(symbol).strip():
            Hub = research_hub_module.get("ResearchHub")
            if Hub is None:
                return _module_error("research_hub")
            payload = await asyncio.to_thread(
                Hub().analyze, symbol, question=question,
                history_days=250, include_news=True, include_flow=True,
                include_fundamentals=True,
            )
        else:
            return json.dumps({"success": False,
                               "error": "report_json 与 symbol 至少给一个"},
                              ensure_ascii=False)
        result = await asyncio.to_thread(export, payload, fmt, path, engine)
    except Exception as exc:
        return json.dumps({"success": False, "format": fmt, "path": "",
                           "bytes": 0, "error": "导出异常: %s" % str(exc)[:240]},
                          ensure_ascii=False)
    return _bounded_json(dict(result), 4000)


@server.tool()
async def list_export_formats() -> str:
    """查询当前环境能导出哪些报告格式，以及每种格式可用的渲染引擎。"""
    check = research_export_module.get("self_check")
    if check is None:
        return _module_error("research_export")
    try:
        return _bounded_json(dict(check()), 4000)
    except Exception as exc:
        return json.dumps({"status": "error", "error": str(exc)[:240]}, ensure_ascii=False)


@server.tool()
async def research_batch(symbols: str = "", question: str = "",
                         asset_type: str = "", market: str = "",
                         days: int = 250, include_news: bool = True,
                         include_flow: bool = True,
                         include_fundamentals: bool = True,
                         min_quality: str = "", max_workers: int = 3,
                         output_format: str = "json") -> str:
    """多标的批量研究：逐个生成简报并输出对比表，单标的失败不影响整批。

    Args:
        symbols: 标的代码，逗号/空格/分号分隔（如 "600519,hk:00700,AAPL"），最多 50 个
        question: 统一研究问题，可为空
        asset_type: stock/fund/index/futures；留空逐个自动识别
        market: cn/hk/us/global；留空自动识别
        days: 历史窗口
        include_news/include_flow/include_fundamentals: 是否并行获取对应信息
        min_quality: 数据质量门槛 estimated/derived/actual；留空不设卡
        max_workers: 并行度 1-8
        output_format: json 或 markdown
    """
    Runner = research_batch_module.get("BatchResearcher")
    if Runner is None:
        return _module_error("research_batch")
    Hub = research_hub_module.get("ResearchHub")
    if Hub is None:
        return _module_error("research_hub")
    if not str(symbols).strip():
        return json.dumps({"status": "error", "error": "symbols 不能为空"},
                          ensure_ascii=False)
    try:
        result = await asyncio.to_thread(
            Runner(hub=Hub(), max_workers=int(max_workers)).run,
            symbols, min_quality=min_quality, question=question,
            asset_type=asset_type or None, market=market or None,
            history_days=int(days), include_news=bool(include_news),
            include_flow=bool(include_flow),
            include_fundamentals=bool(include_fundamentals),
        )
        if output_format.lower() == "markdown":
            return _clip_text(result.to_markdown())
        payload = result.to_dict()
        payload["status"] = ("partial" if result.failed_rows
                             else "ok" if result.gate_passed else "quality_gate_failed")
        payload["quality_gate"] = {"min_quality": result.min_quality or "any",
                                   "passed": result.gate_passed}
        return _bounded_json(payload, 20000)
    except Exception as exc:
        return json.dumps({"status": "error", "error": str(exc)[:300]},
                          ensure_ascii=False)


@server.tool()
async def research_portfolio(symbols: str = "", file: str = "",
                             question: str = "", asset_type: str = "",
                             market: str = "", days: int = 250,
                             include_news: bool = True,
                             include_flow: bool = True,
                             include_fundamentals: bool = True,
                             min_quality: str = "", max_workers: int = 3,
                             output_format: str = "json") -> str:
    """组合级研究（v15.0）：多持仓加权聚合，输出加权评分/方向分布/集中度/风险。

    Args:
        symbols: 持仓+权重，如 "600519:0.5,hk:00700:0.3,AAPL:0.2"；权重可省略=均分
        file: 持仓 CSV 路径（表头 code,weight[,name]）；与 symbols 二选一
        question: 统一研究问题，可为空
        asset_type: stock/fund/index/futures；留空逐个自动识别
        market: cn/hk/us/global；留空自动识别
        days: 历史窗口
        include_news/include_flow/include_fundamentals: 是否并行获取对应信息
        min_quality: 数据质量门槛 estimated/derived/actual；留空不设卡
        max_workers: 并行度 1-8
        output_format: json 或 markdown
    """
    Runner = research_portfolio_module.get("PortfolioResearcher")
    Loader = research_portfolio_module.get("holdings_from_file")
    Hub = research_hub_module.get("ResearchHub")
    if Runner is None:
        return _module_error("research_portfolio")
    if Hub is None:
        return _module_error("research_hub")
    if bool(str(file).strip()) and bool(str(symbols).strip()):
        return json.dumps({"status": "error", "error": "file 与 symbols 只能选一种"},
                          ensure_ascii=False)
    try:
        spec = Loader(file) if str(file).strip() else symbols
        if isinstance(spec, str) and not str(spec).strip():
            return json.dumps({"status": "error", "error": "symbols/file 不能都为空"},
                              ensure_ascii=False)
        result = await asyncio.to_thread(
            Runner(hub=Hub(), max_workers=int(max_workers)).run,
            spec, min_quality=min_quality, question=question,
            asset_type=asset_type or None, market=market or None,
            history_days=int(days), include_news=bool(include_news),
            include_flow=bool(include_flow),
            include_fundamentals=bool(include_fundamentals),
        )
        if output_format.lower() == "markdown":
            return _clip_text(result.to_markdown())
        payload = result.to_dict()
        payload["status"] = ("partial" if result.failed_rows
                             else "ok" if result.gate_passed else "quality_gate_failed")
        payload["quality_gate"] = {"min_quality": result.min_quality or "any",
                                   "passed": result.gate_passed}
        return _bounded_json(payload, 20000)
    except Exception as exc:
        return json.dumps({"status": "error", "error": str(exc)[:300]},
                          ensure_ascii=False)


@server.tool()
async def diff_research_reports(old_json: str = "", new_json: str = "",
                                old_path: str = "", new_path: str = "",
                                output_format: str = "json") -> str:
    """对比两份研究简报，列出评分/方向/质量/周期概率/因子/风险的变化。

    简报可直接传 research_brief 返回的 JSON 文本，也可传 analyze --format json
    落盘的文件路径；同一次调用里只认一种方式。

    Args:
        old_json / new_json: 旧/新简报 JSON 文本
        old_path / new_path: 旧/新简报 .json 文件路径
        output_format: json 或 markdown
    """
    diff_fn = research_batch_module.get("diff_reports")
    file_fn = research_batch_module.get("compare_report_files")
    if diff_fn is None or file_fn is None:
        return _module_error("research_batch")
    try:
        has_old_path, has_new_path = bool(old_path.strip()), bool(new_path.strip())
        if bool(old_json.strip()) or bool(new_json.strip()):
            if has_old_path or has_new_path:
                return json.dumps({"status": "error",
                                   "error": "JSON 文本与文件路径只能选一种方式"},
                                  ensure_ascii=False)
            if not (old_json.strip() and new_json.strip()):
                return json.dumps({"status": "error",
                                   "error": "old_json 与 new_json 都要提供"},
                                  ensure_ascii=False)
            old_payload = json.loads(old_json)
            new_payload = json.loads(new_json)
            diff = await asyncio.to_thread(diff_fn, old_payload, new_payload)
        else:
            if not (has_old_path and has_new_path):
                return json.dumps({"status": "error",
                                   "error": "请提供 old_json/new_json 或 old_path/new_path"},
                                  ensure_ascii=False)
            diff = await asyncio.to_thread(file_fn, old_path, new_path)
        if output_format.lower() == "markdown":
            return _clip_text(diff.to_markdown())
        payload = {"status": "ok", "material": diff.material}
        payload.update(diff.to_dict())
        return _bounded_json(payload, 20000)
    except Exception as exc:
        return json.dumps({"status": "error", "error": str(exc)[:300]},
                          ensure_ascii=False)


async def _share_payload_from_inputs(report_json: str, report_path: str) -> Dict[str, Any]:
    has_json = bool(str(report_json or "").strip())
    has_path = bool(str(report_path or "").strip())
    if has_json == has_path:
        raise ShareValidationError("report_json 与 report_path 必须且只能提供一个")
    if has_path:
        text = await asyncio.to_thread(Path(report_path).expanduser().read_text, encoding="utf-8")
    else:
        text = report_json
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ShareValidationError(f"分享内容不是有效 JSON：{exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ShareValidationError("分享内容 JSON 顶层必须是对象")
    return payload


def _share_error_json(exc: Exception) -> str:
    code = getattr(exc, "code", "share_error")
    return json.dumps({"status": "error", "code": code, "error": str(exc)[:500]},
                      ensure_ascii=False)


@server.tool()
async def publish_research_share(
    report_json: str = "", report_path: str = "",
    title: str = "", summary: str = "",
    visibility: str = "private", actor_id: str = "",
    store_path: str = "",
) -> str:
    """把研究简报发布为分享，统一包含行情、观点、预测、证据与免责声明。

    Args:
        report_json: ResearchReport JSON 文本；与 report_path 二选一
        report_path: 研究简报 JSON 文件路径；与 report_json 二选一
        title: 可选分享标题
        summary: 可选分享摘要
        visibility: private/unlisted/public；默认 private
        actor_id: 本地声明式所有者身份，不替代真实账号认证
        store_path: 分享库路径；默认 ~/.stock-researcher/shares.json
    """
    Store = research_sharing_module.get("ShareStore")
    ValidationError = research_sharing_module.get("ShareValidationError")
    if Store is None or ValidationError is None:
        return _module_error("research_sharing")
    try:
        payload = await _share_payload_from_inputs(report_json, report_path)
        if title.strip():
            payload["title"] = title.strip()
        if summary.strip():
            payload["summary"] = summary.strip()
        store = Store(store_path or None)
        record = await asyncio.to_thread(store.create, payload, actor_id=actor_id,
                                         visibility=visibility or "private")
        record = await asyncio.to_thread(store.publish, record["share_id"], actor_id=actor_id)
        return _bounded_json({
            "status": "ok", "share_id": record["share_id"],
            "title": record["title"], "asset": record["asset"],
            "visibility": record["visibility"], "share_status": record["status"],
            "version": record["version"], "published_at": record["published_at"],
            "content_types": record["content_types"],
            "permission_model": "local_declarative_identity_not_authentication",
        }, 4000)
    except Exception as exc:
        return _share_error_json(exc)


@server.tool()
async def manage_research_share(
    action: str = "get", share_id: str = "", actor_id: str = "",
    report_json: str = "", report_path: str = "",
    title: str = "", visibility: str = "", user_id: str = "", role: str = "",
    expected_version: Optional[int] = None, version: Optional[int] = None,
    store_path: str = "", output_format: str = "json", limit: int = 100,
) -> str:
    """管理分享：get/list/update/withdraw/visibility/grant/revoke/delete/audit。

    Args:
        action: get/list/update/withdraw/visibility/grant/revoke/delete/audit
        share_id: 分享 ID（list 可空）
        actor_id: 本地声明式身份
        report_json/report_path: update 的新简报，二选一
        title: update 的可选新标题
        visibility: visibility 操作的新可见性 private/unlisted/public
        user_id: grant/revoke 的目标用户
        role: grant 的角色 editor/viewer
        expected_version: 乐观锁版本号，避免覆盖他人更新
        version: get 的历史版本，仅 owner/editor 可用
        store_path: 分享库路径
        output_format: get 支持 json/markdown
        limit: list/audit 返回条数
    """
    Store = research_sharing_module.get("ShareStore")
    Render = research_sharing_module.get("share_to_markdown")
    ValidationError = research_sharing_module.get("ShareValidationError")
    if Store is None or Render is None or ValidationError is None:
        return _module_error("research_sharing")
    try:
        store = Store(store_path or None)
        if action == "get":
            if not share_id:
                raise ShareValidationError("get 需要 share_id")
            record = await asyncio.to_thread(store.get, share_id, actor_id=actor_id, version=version)
            if str(output_format).lower() == "markdown":
                return _clip_text(Render(record))
            return _bounded_json(record, 20000)
        if action == "list":
            rows = await asyncio.to_thread(store.list, actor_id=actor_id,
                                           visibility=visibility, limit=limit)
            return _bounded_json({"status": "ok", "shares": rows}, 20000)
        if action == "update":
            if not share_id:
                raise ShareValidationError("update 需要 share_id")
            payload = await _share_payload_from_inputs(report_json, report_path)
            if title.strip():
                payload["title"] = title.strip()
            record = await asyncio.to_thread(store.update, share_id, payload,
                                             actor_id=actor_id, expected_version=expected_version)
            return _bounded_json(record, 20000)
        if action == "withdraw":
            if not share_id:
                raise ShareValidationError("withdraw 需要 share_id")
            record = await asyncio.to_thread(store.withdraw, share_id, actor_id=actor_id,
                                             expected_version=expected_version)
            return _bounded_json(record, 20000)
        if action == "visibility":
            if not share_id or not visibility:
                raise ShareValidationError("visibility 需要 share_id 和 visibility")
            record = await asyncio.to_thread(store.set_visibility, share_id, visibility,
                                             actor_id=actor_id, expected_version=expected_version)
            return _bounded_json(record, 20000)
        if action == "grant":
            if not share_id or not user_id or not role:
                raise ShareValidationError("grant 需要 share_id、user_id 和 role")
            record = await asyncio.to_thread(store.grant, share_id, user_id, role,
                                             actor_id=actor_id, expected_version=expected_version)
            return _bounded_json(record, 20000)
        if action == "revoke":
            if not share_id or not user_id:
                raise ShareValidationError("revoke 需要 share_id 和 user_id")
            record = await asyncio.to_thread(store.revoke, share_id, user_id,
                                             actor_id=actor_id, expected_version=expected_version)
            return _bounded_json(record, 20000)
        if action == "delete":
            if not share_id:
                raise ShareValidationError("delete 需要 share_id")
            record = await asyncio.to_thread(store.delete, share_id, actor_id=actor_id,
                                             expected_version=expected_version)
            return _bounded_json(record, 2000)
        if action == "audit":
            events = await asyncio.to_thread(store.audit, share_id or "", actor_id=actor_id, limit=limit)
            return _bounded_json({"status": "ok", "events": events}, 20000)
        raise ShareValidationError(f"不支持的分享操作：{action}")
    except Exception as exc:
        return _share_error_json(exc)


@server.tool()
async def get_skill_status() -> str:
    """v15 获取 stock-researcher 技能状态（版本/能力/数据源/AI引擎）。"""
    output = {
        "version": VERSION,
        "research_capability_version": constants.get("RESEARCH_CAPABILITY_VERSION", VERSION),
        "skill_name": "stock-researcher",
        "display_name": "全球智能投研",
        "disclaimer": constants.get("DISCLAIMER", "仅供学习参考，不构成投资建议"),
        "domestic_direct_required": constants.get("DOMESTIC_DIRECT_REQUIRED", ""),
        "v11_changelog": [
            "新增 4 数据源适配器: 新浪/雪球/期货所/同花顺",
            "新增 DataCategory: FUTURES_HISTORY/MONEY_FLOW/SENTIMENT",
            "AI 模板扩充: 7 → 11 类 (新增期货/资金流/指数预测/组合诊断)",
            "AI 模板增强: market_regime/macro_outlook/risk_report/sector_rotation 加入多维证据",
            "新增多周期预测器 prediction_v1100.py (1d/5d/1M/3M/6M)",
            "ETag/If-Modified-Since 缓存 + 时效分级 + 多源交叉验证 + 3σ 异常检测",
            "新增 ExternalMCPAdapter (金融六日外部 MCP 桥接占位)",
            "MCP 工具: 14 → 20 (新增 futures/money_flow/index_forecast/portfolio AI + get_futures_quote + predict_multi_horizon)",
        ],
        "v12_changelog": [
            "ResearchHub 统一研究编排 + 可审计证据链",
            "股票/基金/期货多资产因子与期限结构/基差分析",
            "经验分布概率预测 + 样本外 Brier + 弃权机制",
            "CSV/JSON/XLSX/PDF/文本摄入与新闻事件去重",
            "MCP 工具: 20 → 22 (research_brief + analyze_local_dataset)",
        ],
        "v13_changelog": [
            "报告导出层: Word/PPT/PDF/Markdown/JSON 双引擎，纯标准库可复现",
            "预测分布与分位数输出；数据缺失标记 unavailable 而非零价",
            "证据观测时间/数据截止不再用当前时间顶替",
            "MCP 工具: 22 → 24 (export_report + list_export_formats)",
        ],
        "v14_changelog": [
            "批量研究: 多标的并行分析 + 对比表 + 数据质量门槛",
            "报告差异: 两次简报对比，识别实质性变化（评分/方向/概率/质量）",
            "修复缓存清理只清内存不删磁盘文件的缺陷",
            "MCP 工具: 24 → 26 (research_batch + diff_research_reports)",
        ],
        "v15_changelog": [
            "组合级研究: research_portfolio（多持仓加权聚合/集中度/风险标记）",
            "研究闭环: research_batch 批量对比 + diff_research_reports 报告差异",
            "MCP 工具: 26 → 27 (research_portfolio)",
        ],
        "v17_2_changelog": [
            "统一股票/基金/期货资产画像、预测时间范围、90%区间口径与置信度解释",
            "基金净值时效与费率/集中度/经理约束；期货合约到期预测弃权",
            "新增分享发布与管理：行情/观点/预测/证据、版本历史、private/unlisted/public、owner/editor/viewer",
            "MCP 工具: 27 → 29 (publish_research_share + manage_research_share)",
        ],
    }

    # 数据源状态
    try:
        router = _factory(data_multi_source, "get_router")
        if router:
            sources = router.list_available_sources()
            output["data_sources"] = {
                "available": [k for k, v in sources.items() if v],
                "unavailable": [k for k, v in sources.items() if not v],
            }
    except Exception:
        output["data_sources"] = {"error": "data_multi_source 未加载"}

    # AI 引擎状态
    try:
        engine = _factory(ai_analysis_engine, "get_engine")
        if engine:
            output["ai_engine"] = engine.status()
            output["ai_engine"]["v11_template_count"] = 11
    except Exception:
        output["ai_engine"] = {"error": "ai_analysis_engine 未加载"}

    # 工具清单按 FastMCP 的真实注册结果反查，不写死名单：
    # 写死的版本一旦加工具就漏改，客户端照单调用会拿到 "tool not found"。
    try:
        if inspect.iscoroutinefunction(server.list_tools):
            registered = sorted(str(t.name) for t in await server.list_tools())
        else:
            registered = sorted(str(t.name) for t in server.list_tools())
        output["mcp_tools"] = registered
        output["total_tools"] = len(registered)
    except Exception as exc:
        output["mcp_tools"] = []
        output["total_tools"] = 0
        output["mcp_tools_error"] = str(exc)[:200]

    # 导出层能力
    export_check = research_export_module.get("self_check")
    if export_check is None:
        output["export"] = {"error": "research_export 未加载"}
    else:
        try:
            output["export"] = export_check()
        except Exception as exc:
            output["export"] = {"error": str(exc)[:200]}

    return _bounded_json(output, 8000)


# ============================================================================
# 主入口
# ============================================================================

def _warm_lazy_imports() -> List[str]:
    """在事件循环启动前把重依赖导完，工具路径上只剩查表。

    Windows 实测：首次加载 C 扩展 .pyd（akshare→numpy/pandas、python-docx→lxml、
    reportlab）如果发生在 anyio 工作线程已经跑起来的 stdio 服务里，会卡在系统
    加载器锁上再也回不来——工具请求发出 200s 无响应；同样的导入放在单线程阶段
    只要 1.3s。顺带也消掉了第一次调用背几秒冷启动的问题。
    """
    warmed: List[str] = []
    if _factory(data_multi_source, "get_router") is not None:
        warmed.append("data_multi_source")
    for name in ("stock_researcher.ai_analysis_engine",
                 "stock_researcher.export_docx",
                 "stock_researcher.export_pptx",
                 "stock_researcher.export_pdf"):
        try:
            import_module(name)
            warmed.append(name.rsplit(".", 1)[-1])
        except BaseException as exc:  # 缺可选依赖属于正常降级，不能拖垮启动
            log.warning("预热 %s 失败: %s", name, exc)
    return warmed


def main():
    """MCP Server 入口 — 走 stdio 协议。"""
    warmed = _warm_lazy_imports()
    log.info(f"stock-researcher MCP Server v{VERSION} 启动，预热模块: "
             f"{', '.join(warmed) if warmed else '无'}")
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
