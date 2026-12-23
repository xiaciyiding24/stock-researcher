---
name: stock-researcher
version: 17.0.0
research_capability_version: 17.0.0
display_name: 全球智能投研
display_name_en: Global Stock Researcher
license: MIT
author: skill-of-me
description_zh: >-
  全球智能投研工具 v17.0：覆盖 A 股、港股、美股、基金、ETF、期货、黄金、债券等 12 个全球市场，提供全资产量化分析、历史案例概率预测、组合级研究与可导出报告。数据层多源自动降级（腾讯/东方财富/新浪/雪球/同花顺/期货所 + akshare/yfinance 可选），每条结果标注来源与时效，数据源不可用时明说不可用而不拿 0 价冒充；预测给经验分布、分位数、方向概率与区间，并按历史命中样本做概率校准，样本不足或不稳定自动弃权；支持多标的批量研究、两份简报差异对比与组合级研究（加权聚合 / 集中度 / 风险标记）；报告可导出 Word/PPT/PDF（纯标准库渲染，可选第三方引擎增强），研究简报附可追溯证据链。纯 Python 标准库核心零依赖，全部数据源免费无 Key。预测评分≠盈利保证，不构成投资建议。
description_en: >-
  Global Stock Researcher v17.0: quantitative analysis and probabilistic case-based forecasting for A-shares, Hong Kong and US stocks, funds, ETFs, indices, futures, gold and bonds across 12 global markets, plus portfolio-level research (weight-aware aggregation, HHI concentration, risk flags). Multi-source data with automatic failover (Tencent/Eastmoney/Sina/Xueqiu/Tonghuashun/futures exchanges, with optional akshare/yfinance); every result carries its source and freshness, and unavailable feeds say unavailable instead of passing a zero price. Forecasts provide empirical distributions, quantiles, direction probability and intervals for 1d/5d/1M/3M/6M, calibrated out-of-sample against historical hits and abstaining when samples are thin or unstable. Supports multi-symbol batch research, report-to-report diffing and portfolio research. Reports export to Word/PPT/PDF with a pure-stdlib renderer (optional python-docx/python-pptx/reportlab); research briefs ship an auditable evidence chain. Pure-stdlib core with zero dependencies; all data sources are free and keyless. Scores are not profit guarantees and nothing here is investment advice.
description: >-
  全球智能投研工具（stock-researcher）v17.0：多源数据 + 历史案例预测 + 跟踪分析 + 批量研究 + 组合级研究 + 可导出报告。

  核心能力：
  - 多源数据路由：按市场/类别选源，逐级降级；每个结果标注来源与时效等级；源不可用时明确标 unavailable
  - 全资产量化：股票/ETF/场外基金/指数/期货（期限结构、基差、持仓、折溢价）多因子分析
  - 案例预测：1d/5d/1M/3M/6M 多因子历史案例匹配 + 分位数/方向概率/区间，purge/embargo 样本外验证；输出 Brier 技能、幅度误差、覆盖率、分折稳定性与复核条件，样本不足或不稳定自动弃权
  - 研究闭环：批量研究对比表（含数据质量门槛）+ 两份简报差异 + 组合级研究（加权聚合/集中度/风险标记）
  - 证据链简报：每条结论绑定来源、时间与数据质量，冲突信号保留而不抹平
  - 报告导出：Word/PPT/PDF/Markdown/JSON/纯文本，纯标准库渲染 + 可选第三方引擎
  - MCP Server 27 工具，Claude Code 可直接调用；知识库 12 适配器双向同步

  三条铁律：数据不装（拿不到就报不可用）；预测不装（样本不足不硬给方向）；评分≠盈利保证（任何结论都带免责声明）。
auto_trigger:
  keywords: [股票, 基金, ETF, 行情, 分析, 预测, 涨跌, 指数, 板块, 商品, 黄金, 债券, 可转债, 货币基金, 全球市场, 量化, 技术指标, 组合优化, 夏普, 回测, 价值投资, 蒙特卡洛, VaR, 相对强度, RPS, 市场体制, 牛熊, 波动率, 指数估值, PE分位, 情景分析, 概率校准, 证据链, 研究简报, 数据摄入, CSV分析, Excel分析, 新闻去重, 事件抽取, 期货, 基差, 主力合约, 升贴水, 展期收益, 资金流, 主力资金, 北向资金, ETF申赎, 龙虎榜, 持仓量, 组合诊断, 再平衡, 业绩归因, 多周期预测, 研报生成, 导出报告, Word报告, PPT报告, PDF报告, 批量研究, 多标的对比, 报告差异, 跟踪变化, 知识库, MCP工具, 多源数据, 自动降级, 大佬圆桌, 索罗斯, 费雪, 达利欧, AI解读, DeepSeek, 组合研究, 持仓分析, 集中度, HHI, 组合简报]
  patterns:
    - "(分析|预测|查询|筛选|看下|看看).*(股票|基金|涨跌|行情|指数|板块|黄金|原油|债券|可转债)"
    - "(看涨|看跌|买入|卖出|值得买吗).*(信号|吗|判断)"
    - "(技术|指标|量化|基本面|估值).*(分析|体检|评估)"
    - "(港股|美股|日经|标普|纳斯达克|恒生|道琼斯).*(分析|预测|筛选|走势)"
    - "(黄金|原油|商品|债券|期货|主力合约).*(分析|预测|行情|到期)"
    - "(未来|下周|短期|中期|长期).*(走势|趋势|涨跌|概率)"
    - "(板块|行业|主题).*(轮动|排名|推荐|趋势)"
    - "(市场体制|牛熊|震荡市).*(判断|分析|分类)"
    - "(情景|软着陆|硬着陆|衰退|通胀).*(分析|推演|预测)"
    - "(概率|置信度|校准|区间|分位数).*(预测|评分|可靠)"
    - "(组合|仓位|资产配置|再平衡).*(优化|诊断|建议)"
    - "(研究简报|证据链|数据摄入|CSV|Excel|新闻去重).*(分析|生成|研究)"
    - "(导出|生成|写).*(Word|word|PPT|ppt|PDF|pdf|报告)"
---

# 股票研究员 v17.0 — 瘦身重构 + 案例预测 + 数据完整性 + 跟踪分析 + 研究闭环

> 🆕 v17 瘦身重构（能力与 API 不变）：把平铺的 `<族>_<名>.py` 原子模块按职责合并回单文件（agents/value_investing/index_analysis/sector_analysis/sentiment/advisor/analysis/fusion/core 共 9 族，55 模块→9 文件）；旧扁平模块名经 `__init__` 旧名代理仍可导入、`mock.patch` 打桩不变；顶层懒加载改表驱动；删除死代码 import_engine/recommendation；源目录文件数 200→152（低于平台上限 200）。tracker/evolution/policy 三族保留原文件。
> 🆕 v16 在 v15 之上升级预测与协同：多因子历史案例匹配、purge/embargo 样本外验证、分折稳定性与条件化复核计划；观测时间/来源置信度进入质量门禁；持仓与预测按真实日期闭环结算；新增用户行为与组合风险洞察。

## 🆕 v16 案例预测与协同（新增）

```bash
python scripts/research_hub_cli.py analyze --symbol 600519 --regime bull --track --client-id client-1
python scripts/research_hub_cli.py analyze --symbol 600519 --validate-history --format both --out data/reports/600519
python scripts/research_hub_cli.py cases --library data/cases.json --path data/prices.csv --symbol 600519 --format json
```

- 预测输出：概率分布、90% 区间、相似案例、Brier 技能、方向准确率、幅度 MAE、区间覆盖率、分折稳定性与确认/失效条件；数据输出观测/抓取时间、时效、来源候选、冲突与置信度。
- 跟踪与行为：基准价、到期日/交易日锚点、命中/幅度误差/校准分桶、持仓快照与稳定警报；查询/报告/警报处理/调仓事件派生指标不覆盖静态问卷。Python API：`CaseLibrary`、`CaseBasedForecastEngine`、`ResearchHub(tracker=..., behavior_analytics=...)`。

> 🆕 v15 在 v14 之上补齐组合层：多持仓按权重聚合出组合级简报（加权评分/加权方向分布/HHI 集中度/Top 权重/机械风险标记/质量门槛），复用单标的简报不新增数据源，可继续导出 Word/PPT/PDF。同时修掉三个实测发现的数据诚实性漏洞：基本面取数失败时不再拿 0 冒充（push2 快照兜底 + 缺项中性计分）、东财资金流单位错标万元（实为元，10⁴ 倍口径错误）已纠正、证据文本浮点脏值已清理。

## 🔁 v15 组合级研究（新增）

```bash
python scripts/research_hub_cli.py portfolio --symbols "600519:0.5,hk:00700:0.3,AAPL:0.2" --format markdown
python scripts/research_hub_cli.py portfolio --file holdings.csv --min-quality derived --format both --out data/reports/portfolio
```

- 持仓解析：`600519:0.5,hk:00700:0.3,AAPL`（权重可省略=成功标的间均分）；CSV 表头 `code,weight[,name]`。
- 聚合口径：组合加权评分 / 加权方向分布 / HHI / Top1、Top3 权重 / 质量门槛（未达标在行尾标 ⚠）/ 机械风险标记（单仓 ≥50%、HHI≥0.25、全员同向、门槛未达、失败持仓）。
- 单标的失败只落一行失败记录，不拖垮组合；权重自动在成功标的上归一并在风险区说明。
- Python API：`PortfolioResearcher(hub).run(holdings, min_quality=...)` → `PortfolioResult`；`to_dict/to_json/to_markdown/build_document`（IR 树直通 Word/PPT/PDF 导出）。

## 🔁 v14 研究闭环（v14 新增，保留）

```bash
python scripts/research_hub_cli.py batch --symbols "600519,hk:00700,AAPL" --format markdown
python scripts/research_hub_cli.py batch --symbols "600519,110022,RB2610" --min-quality derived --format both --out data/reports/group
python scripts/research_hub_cli.py diff --old reports/old.json --new reports/new.json --format markdown
```

- 批量研究：单标的失败只落一行错误，不中断整批；`--min-quality` 未达标退出码 5。Python API：`BatchResearcher(hub).run(symbols)` → `BatchResult`。
- 报告差异：评分/方向/置信度/质量/周期概率/因子/风险对比；`--fail-on-material` 在实质性变化（评分≥10 分、方向翻转、质量状态变化、概率≥10 个百分点）时退出码 4。

## 🧠 v12 研究智能中枢（新增）

### 一键命令

```bash
# 离线能力自检（不联网）
python scripts/research_hub_cli.py doctor --offline

# 在线研究：行情 + 新闻 + 资金 + 基本面 + 预测 + 证据链
python scripts/research_hub_cli.py analyze --symbol 600519 --format markdown
python scripts/research_hub_cli.py analyze --symbol 110022 --asset-type fund --format both --out data/reports/fund_110022
python scripts/research_hub_cli.py analyze --symbol RB2610 --asset-type futures --contracts RB2610,RB2611,RB2701 --spot 3100

# 有界实时刷新（不启动常驻线程）
python scripts/research_hub_cli.py live --symbols 600519,510300,AU2502 --iterations 3 --interval 15

# 分析已有文件 / 已获取信息
python scripts/research_hub_cli.py file --path data/prices.csv --symbol 600519 --format json
python scripts/research_hub_cli.py file --path data/nav.xlsx --symbol 110022 --asset-type fund --mapping '{"close":"单位净值","date":"日期"}'
```

### Python API

```python
from stock_researcher import ResearchHub, quick_research, DatasetLoader

# 一键研究（在线）
report = ResearchHub().analyze("600519", question="当前风险收益比如何？")
print(report.direction, report.confidence, report.score)
print(report.executive_summary)
print(ResearchHub.to_markdown(report))   # 可审计 Markdown
print(report.to_json())                  # 结构化 JSON

# 已有 CSV/XLSX/PDF/文本 → 统一数据 → 分析
report = ResearchHub().analyze_dataset("data/prices.csv", symbol="600519")

# 已有信息：CollectedData(quote=..., history=..., news=...) 显式注入，不触网
# 概率预测：EmpiricalForecastEngine().forecast_multi(prices) 返回5周期分布与校准
```

### 新增 MCP 工具
- `research_brief`：一次调用完成行情 + 历史 + 新闻/公告 + 资金 + 基本面 + 多资产分析 + 概率预测 + 证据链，可返回 JSON/Markdown。
- `analyze_local_dataset`：分析本地 CSV/JSON/XLSX/PDF/文本文件，支持字段映射。

### 执行门禁（v12）

1. 先取数并记录 `as_of`、来源、时效、质量；未知就说未知。
2. 事实、推断、预测分开写；结论绑定证据 ID。
3. 预测必须给概率/区间/样本量/质量；样本不足或校准失败时明确弃权。
4. 新闻/公告必须去重、标注来源可信度；冲突证据并列，不强行合成。
5. 场外基金盘中估值不得写成官方净值；期货缺失报价写 `unavailable`。
6. 报告末尾附免责声明，不输出确定性买卖指令或收益保证。

## 🆕 v13 本轮变更（数据真实性 + 概率预测 + 报告导出）

- **数据层**：源返回空壳/0 价统一标 unavailable 并逐级降级；akshare 全市场大表按代码裁行（裁不到交给降级）；第三方调用加墙钟超时；路由表按真实条目统计。
- **预测层**：kNN 邻域分位与全局分位按有效样本量收缩融合；方向概率取经验分布 Φ(μ/σ)，上限 0.85；70% 区间用 Z=1.036σ；同桶历史命中校准需显式开启；弃权行与摘要不再打印占位概率。
- **期货口径**：到期日按交易所规则（CFFEX 股指/商品第 3 个周五、国债第 2 个周五、其他商品 15 日）；主力合约按持仓量确认（缺失时用成交量）。
- **报告导出**：纯标准库渲染与可选第三方引擎两条路都通，且同吃一棵格式中立 IR：

```python
from stock_researcher.research_export import export_bytes
docx = export_bytes(report, "docx", engine="auto")   # 内置 OOXML 或 python-docx
pptx = export_bytes(report, "pptx", engine="auto")
pdf  = export_bytes(report, "pdf",  engine="auto")    # 内置 CID 字体，不嵌字体文件
```

MCP 工具 `export_report(path, fmt, report_json=...)` 可直接把研究简报落盘成 Word/PPT/PDF/Markdown/JSON/纯文本。

- **安全开关**：`STOCK_RESEARCHER_DIRECT_CONNECT=1` 才改全局 opener；语音 SAPI 与外部 MCP 子进程分别需 `STOCK_RESEARCHER_ENABLE_VOICE=1` / `STOCK_RESEARCHER_ENABLE_EXTERNAL_MCP=1`。导入包不产生进程、全局副作用或网络请求；语音与外部 MCP 模块只留在源码树，口语指令解析保留在 `voice_command.py`。

> 纯 Python 标准库核心，零 pip 依赖。覆盖 12 个全球市场 + 股票/基金/指数/债券/商品/期货/货币基金/可转债；数据源：腾讯 + 东方财富 + akshare + 新浪 + 雪球 + 同花顺 + yfinance（均免费无 Key）。

## ⚠️ 支持范围与限制（重要，请先读）

### v11.0 数据源（12 个）

| 数据源 | 标识 | 覆盖 | Key |
|------|------|------|-----|
| 东方财富 API | `eastmoney_api` | A 股/指数/资金流 | ❌ |
| 新浪财经 | `sina` 🆕 | A 股/港股/美股/K线 | ❌ |
| 雪球 | `xueqiu` 🆕 | A 股行情+情绪 | ❌ |
| 同花顺 | `tonghuashun` 🆕 | A 股行情+资金流 | ❌ |
| 期货交易所 | `futures_exchange` 🆕 | 上期所/大商所/郑商所 | ❌ |
| akshare | `akshare` | A 股/基金/期货/宏观/可转债 | ❌ |
| yfinance | `yfinance` | 全球市场 | ❌ |
| Finnhub | `finnhub` | 美股深度 | ✅ 可选 |
| 腾讯 | `tencent` | A 股/港股/美股 | ❌ |
| 外部 MCP | `external_mcp` | 金融六日桥接（需显式授权；上架包不含该模块） | 视子 MCP |

### 限制

| 限制 | 说明 |
|------|------|
| 🔴 需国内直连 | 腾讯/东财/新浪/雪球/同花顺为国内接口，开代理反而失败。v13 起默认不改全局 opener，需要时设 `STOCK_RESEARCHER_DIRECT_CONNECT=1` |
| 🔴 非实时数据 | 国内接口延迟约 3~5 秒，非交易时段返回收盘价 |
| 🔴 评分≠盈利 | 概率来自历史相似条件下的经验分布（样本不足会弃权），不保证未来收益 |
| 🟡 不构成投资建议 | 仅供学习参考 |
| 🟡 akshare 可选 | 部分高级功能（基金净值/债券/可转债/宏观）需 `pip install akshare` |
| 🟡 金融六日 MCP | 配置 `STOCK_RESEARCHER_EXTERNAL_MCP_COMMAND` 环境变量启用 |
| 🟡 场外基金无实时净值 | 盘中估值仅作参考；申购赎回以基金公司确认净值为准 |
| 🟡 期货真实报价 | 优先新浪/东财公开接口；失败时明确标记 `unavailable`，不返回伪报价 |
| 🟢 v12 概率预测 | 输出分布、区间、样本量与 Brier 技能分；样本/校准不足会主动弃权 |

## ⚡ 快速上手

```bash
# v11.0 新增功能
python -c "from stock_researcher import predict_multi_horizon; print(predict_multi_horizon('600519').overall_signal)"
python -c "from stock_researcher import get_router; r=get_router(); print(r.query_money_flow('600519').source)"
python -c "from stock_researcher import analyze; print(analyze('futures_analysis', {'contract':'AU2502', ...}).content[:200])"

# v10.0 + v9.x（兼容）
python scripts/stock_predict.py 600519
python scripts/stock_predict.py --masters 600519
python scripts/stock_predict.py --topdown cn
```

## MCP Server 27 工具（v15）

```bash
# 配置 Claude Code mcpServers
{
  "mcpServers": {
    "stock-researcher": {
      "command": "python",
      "args": ["./mcp_server.py"],
      "env": {
        "DEEPSEEK_API_KEY": "sk-...",
        "PYTHONDONTWRITEBYTECODE": "1",
        # 可选：金融六日外部 MCP（需 STOCK_RESEARCHER_ENABLE_EXTERNAL_MCP=1）
        "STOCK_RESEARCHER_EXTERNAL_MCP_COMMAND": "python jinrong_liuri.py",
        "STOCK_RESEARCHER_EXTERNAL_MCP_NAME": "金融六日",
        "STOCK_RESEARCHER_EXTERNAL_MCP_ENV_TOKEN": "your_token"
      }
    }
  }
}
```

工具分类：

| 类别 | 工具数 | 工具 |
|------|--------|------|
| 数据查询 | 5 | get_stock_quote / get_fund_nav / get_macro_data / **get_futures_quote** 🆕 / list_data_sources |
| AI 分析 | 11 | ai_analyze_stock / ai_analyze_fund / ai_analyze_market_regime / ai_analyze_master_council / ai_analyze_macro_outlook / ai_analyze_risk_report / ai_analyze_sector_rotation / **ai_analyze_futures** 🆕 / **ai_analyze_money_flow** 🆕 / **ai_analyze_index_forecast** 🆕 / **ai_analyze_portfolio** 🆕 |
| 量化分析 | 3 | run_master_council / quick_predict / **predict_multi_horizon** |
| 统一研究 🆕 | 2 | **research_brief** / **analyze_local_dataset** |
| 报告导出 | 2 | export_report / list_export_formats |
| 研究闭环 🆕 | 3 | **research_batch** / **diff_research_reports** / **research_portfolio** 🆕 |
| 系统 | 1 | get_skill_status |

## 🆕 v11.0/v12 核心 API

```python
from stock_researcher import (predict_multi_horizon, get_router, DataCategory,
                              ResearchHub, EmpiricalForecastEngine, quick_research)
router = get_router()
quote = router.query_with_validation("cn", DataCategory.REALTIME_QUOTE,
                                      validate_field="price", code="600519")
report = ResearchHub().analyze("600519")     # 统一研究 + 证据链
forecasts = EmpiricalForecastEngine().forecast_multi(prices)
```

## 🆕 v11.0 AI 模板（11 类）

股票/基金/市场体制/大师圆桌/宏观/风险/板块轮动/期货/资金流/指数预测/组合诊断；字段与调用示例见 README 与 `ai_analysis_engine.py`。

## 🎯 期货 v11.0 专项

```python
# 期货交易所路由
from stock_researcher.data_multi_source import FuturesExchangeAdapter
ad = FuturesExchangeAdapter()
print(ad._resolve_exchange("AU2502"))   # shfe (上期所)
print(ad._resolve_exchange("M2501"))    # dce (大商所)
print(ad._resolve_exchange("SR2501"))   # czce (郑商所)

# AI 期货分析
from stock_researcher import analyze
result = analyze("futures_analysis", {
    "contract": "AU2502", "symbol": "AU", "exchange": "SHFE",
    "price": "500", "change_pct": "1.0",
    "open_interest": "100000", "volume": "50000",
    "basis": "5", "roll_yield": "3.5",
    "top5_long": "...", "top5_short": "...",
    "forecast_5d": "[495, 505]",
})
print(result.content)
```

## 🤖 预测算法 v11.0

```python
from stock_researcher.prediction_v1100 import (
    predict_horizon, predict_multi_horizon,
    detect_asset_type, calibrate_probability,
    HORIZON_DAYS, HORIZON_WEIGHTS,
)

# 资产类型自动识别
print(detect_asset_type("600519"))      # stock
print(detect_asset_type("110022"))      # fund
print(detect_asset_type("AU2502"))      # futures
print(detect_asset_type("idx:000300"))  # index

# 多周期预测（权重：1d 10% + 5d 20% + 1M 30% + 3M 25% + 6M 15%）
result = predict_multi_horizon("600519", prices=[100, 101, 102, ...])
print(f"综合: {result.overall_signal}, 置信度: {result.overall_confidence}")

# 单周期
from stock_researcher.prediction_v1100 import predict_horizon
pred = predict_horizon(prices, horizon="1M", regime="bullish")
print(pred.direction, pred.expected_return, pred.range_low, pred.range_high)

# 概率校准
cal = calibrate_probability(0.7, history=[(0.65, True), (0.7, False), ...])
print(f"校准: {cal.raw_probability} → {cal.calibrated_probability}")
```

## 🧠 AI 深度解读配置

```bash
# 设置环境变量启用 LLM（推荐 DeepSeek，国内直连友好）
export DEEPSEEK_API_KEY=sk-xxx

# 或在 config/settings.json 填写 llm.api_key（不推荐）
{
  "llm": {
    "provider": "deepseek",
    "model": "deepseek-chat",
    "temperature": 0.3,
    "max_tokens": 2000
  }
}
```

无 API Key 时自动降级到规则化模板输出。

## 📦 目录速查

```
stock_researcher/
├── data_multi_source.py        # v11 多源数据层（12 适配器 + 交叉验证 + 异常检测 + unavailable 标记）
├── ai_analysis_engine.py       # v11 AI 模板（11 类）
├── prediction_v1100.py         # 多周期预测器（经验分布 + 分位数 + 概率 + 校准）
├── research_hub.py             # v12 研究编排（数据 → 分析 → 预测 → 证据链）
├── research_analysis.py        # 条件分布与 kNN 邻域收缩
├── research_batch.py           # v14 批量研究 + 报告差异
├── research_portfolio.py       # v15 组合级研究（加权聚合/集中度/风险/导出）
├── report_ir.py                # v13 报告中间表示（格式中立 IR）
├── research_export.py          # v13 导出门面（docx/pptx/pdf/markdown/json/text）
├── export_docx.py              # v13 Word 渲染（纯 OOXML + 可选 python-docx）
├── export_pptx.py              # v13 PPT 渲染（纯 OOXML + 可选 python-pptx）
├── export_pdf.py               # v13 PDF 渲染（内置 CID 字体，不嵌字体文件）
├── voice_command.py            # 口语指令解析（纯文本，随包交付）
├── voice_interface.py          # 语音 SAPI 会话 —— 只在源码树，上架包不含
├── mcp_external_bridge.py      # 外部 MCP 桥 —— 只在源码树，上架包不含
├── data_*.py                   # 数据源（akshare/东方财富/新浪/雪球/同花顺/期货所）
├── quantitative_*.py           # 量化（指标/因子/组合优化/MC/回测/债券/货基/可转债）
├── agents.py / core.py / fusion.py / analysis.py / advisor.py   # v17 合并族（大师/原语/融合预测/推演/画像）
├── value_investing.py / index_analysis.py / sector_analysis.py / sentiment.py  # v17 合并族
├── funds.py / tracker_*.py / evolution_*.py / policy_*.py / screening.py ...
├── constants.py                # v17.0 VERSION="17.0.0"
```

## ❓ 常见问题

### Q1: 金融六日 MCP 怎么接入？
**A**: 设置环境变量：
```bash
export STOCK_RESEARCHER_EXTERNAL_MCP_COMMAND="python jinrong_liuri_mcp_server.py"
export STOCK_RESEARCHER_EXTERNAL_MCP_NAME="金融六日"  # 可选
export STOCK_RESEARCHER_EXTERNAL_MCP_ENV_TOKEN="xxx"  # 可选透传环境变量
```
然后调用 `bridge.auto_connect()` 或 `router.register_external_mcp(command, allow=True)`；没有显式授权时只登记命令、不启动任何进程。

### Q2: v11.0 数据获取更及时了吗？
**A**: 是的。v11.0 引入：
- ETag/If-Modified-Since 缓存（304 直接复用）
- 时效分级标签（数据获取时间戳 + freshness 字段）
- 多源交叉验证（同一字段多源比对）
- 3σ + IQR 二阶段异常值检测

### Q3: 新增数据源需要 Key 吗？
**A**: 新浪/雪球/同花顺/期货所都不需要 Key。Finnhub 需要 API Key。

### Q4: 预测评分 70 分是不是一定会涨？
**A**: **不是**。评分 70 只是综合打分，不等于 70% 的上涨概率；概率看报告里的概率字段（经验分布 + 可选校准），且不保证未来。

### Q5: 期货分析支持哪些交易所？
**A**: v11.0 支持上期所（SHFE）/ 大商所（DCE）/ 郑商所（CZCE）。中金所（CFFEX）可通过 akshare 补充。

### Q6: 如何使用多周期预测？
**A**: `predict_multi_horizon(code, prices=...)，返回 1d/5d/1M/3M/6M 五个周期的方向+概率+置信度+区间。`

## 免责声明

> ⚠️ **本工具仅供学习参考，不构成任何形式的投资建议。** 股市有风险，投资需谨慎。