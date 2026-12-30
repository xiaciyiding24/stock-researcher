---
name: stock-researcher
version: 17.2.1
research_capability_version: 17.2.1
display_name: 全球智能投研
display_name_en: Global Stock Researcher
license: MIT
author: skill-of-me
description: >-
  全球智能投研（stock-researcher）：覆盖 A 股、港股、美股、基金、ETF、指数、期货、黄金、债券等 12 个市场，打通「多源取数 → 全资产量化 → 历史案例概率预测 → 证据链简报 → 批量/组合研究 → 多格式报告导出」。当用户要查行情/净值/资金流/估值分位、分析或预测股票/基金/指数/板块/黄金/原油/债券/可转债走势、跑大师圆桌或情景推演、评估组合集中度(HHI)与再平衡风险、对比简报差异、分析本地 CSV/Excel/PDF 或导出 Word/PPT/PDF 时使用。纯标准库零依赖，免费无 Key；缺失数据标 unavailable，样本不足时预测弃权。评分≠盈利保证，不构成投资建议。
description_zh: >-
  全球智能投研 v17.2.1：12 个全球市场的多源取数、全资产量化、1d/5d/1M/3M/6M 案例概率预测与弃权机制、证据链简报、批量/组合研究、多格式报告导出，以及行情/观点/预测分享发布与本地权限管理。预测明确交易日范围、90%区间与置信度解释；分享支持版本历史与 private/unlisted/public。纯标准库零依赖，MCP 29 工具，12 个知识库适配器。仅供学习参考，不构成投资建议。
description_en: >-
  Global Stock Researcher v17.2.1: multi-source data routing, quantitative analysis, case-based probabilistic forecasts (1d/5d/1M/3M/6M, out-of-sample calibration, abstention), evidence-chained briefs, batch/diff/portfolio research, multi-format export, and managed sharing of market data, views and forecasts with local role/visibility controls. Forecasts state trading-day ranges, 90% intervals and confidence explanations. Pure-stdlib core, 29 MCP tools, 12 knowledge-base adapters. Educational only; not investment advice.
auto_trigger:
  keywords: [股票, 基金, ETF, 行情, 预测, 指数, 板块, 黄金, 债券, 期货, 可转债, 全球市场, 量化, 技术指标, 组合优化, 回测, 价值投资, 蒙特卡洛, VaR, RPS, 牛熊, 波动率, 估值分位, 情景分析, 概率校准, 证据链, 研究简报, CSV分析, 新闻去重, 主力资金, 北向资金, 龙虎榜, 组合诊断, 再平衡, 业绩归因, 研报生成, 导出报告, Word报告, PPT报告, PDF报告, 批量研究, 多标的对比, 报告差异, 跟踪变化, 知识库, MCP工具, 多源数据, 大佬圆桌, 组合研究, 持仓分析, 集中度, HHI]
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

# 股票研究员 v17.2.1 — 全球智能投研

> 本文件是 Agent 执行规范；完整命令清单见 `README.md`，版本与测试元数据见 `_meta.json`。

## 1. 定位

把行情取数、量化分析、概率预测与报告产出统一为一条**可审计、可复现、诚实降级**的研究链路。

- **适用**：查行情/净值/资金流，单标的量化体检与走势概率预测，历史案例库离线预测，多标的批量对比，简报差异追踪，组合加权与集中度诊断，本地 CSV/Excel/PDF 摄入，导出 Word/PPT/PDF。
- **不适用**：确定性买卖指令、收益保证、逐笔交易、需付费授权行情的场景；无历史数据或样本不足时不强行给方向。

## 2. 三条铁律（必须遵守）

1. **数据不装**：拿不到就报 `unavailable` 并说明尝试过的来源；不得用 0、均值或当前时间顶替缺失值与缺失时间。
2. **预测不装**：样本不足、校准失败或分折不稳定时明确弃权，不输出占位概率（如 50%/45%）。
3. **评分≠盈利保证**：综合评分不是上涨概率；不输出确定性买卖指令，结论末尾附免责声明。

**输出门禁**

- 先取数并记录 `as_of`、来源、时效、质量等级（`estimated` / `derived` / `actual`）；未知就说未知。
- 事实、推断、预测三段分列；结论绑定证据 ID，冲突信号并列呈现。
- 预测须同时给出概率、区间、样本量与校准/弃权状态，并附确认条件与失效条件。
- 新闻公告先去重并标注来源可信度；场外基金盘中估值不得写成官方净值；期货缺报价写 `unavailable`。
- 推荐结构：数据概览（来源/时效/质量）→ 核心结论（含证据 ID）→ 多因子与风险/反方证据 → 概率预测（90% 区间 P05–P95，或弃权说明）→ 确认与失效条件 → 免责声明 + 水印 `[stock-researcher·量化分析·非投资建议]`。

## 3. 能力地图

| 能力 | 解决的问题 | 入口 |
|---|---|---|
| 多源数据路由 | 单源失效、口径不一致、时效不明 | `data_multi_source.py` · `research_data.py` |
| 全资产量化 | 股票/ETF/场外基金/指数/期货多因子、基差与期限结构 | `research_analysis.py` · `quantitative_*.py` |
| 案例概率预测 | 1d/5d/1M/3M/6M 概率、区间与样本外校准 | `research_case_forecasting.py` · `cases` |
| 证据链简报 | 结论与来源/时间/质量绑定、冲突并列 | `research_hub.py` · `research_brief` |
| 研究闭环 | 批量对比、简报差异、组合加权与 HHI 风险 | `research_batch.py` · `research_portfolio.py` |
| 分享管理 | 行情/观点/预测发布、版本、可见性与本地角色权限 | `research_sharing.py` · `share` |
| 报告导出 | 一棵格式中立 IR 输出多格式 | `report_ir.py` · `research_export.py` |
| MCP 与知识库 | 29 个 MCP 工具；12 个知识库适配器双向同步 | `mcp_server.py` · `knowledge_sync.py` |

## 4. 工作流（按意图选路径）

统一入口 `<skill_base_dir>/scripts/research_hub_cli.py`（从任意工作目录调用时请替换为本技能绝对路径，且 `--out` 指向用户目录，禁止写入 skill 包内）：`doctor` / `live` / `analyze` / `cases` / `file` / `batch` / `portfolio` / `diff` / `formats` / `export` / `evolve`。

代码格式速查：A 股 `600519`（或 `cn:600519`/`sh600519`）｜港股 `hk:00700` 或 `00700.HK`｜美股 `us:AAPL` 或 `AAPL.US`/`AAPL.OQ`｜基金/ETF `110022`/`510300`｜期货 `AU2502`/`RB2610`。

| 用户意图 | 命令要点 | 产物 |
|---|---|---|
| 单标的 / 资产研究 | `analyze --symbol 600519 --regime bull --validate-history --min-quality derived` | Markdown/JSON 简报与证据链 |
| 期货期限结构 | `analyze --symbol RB2610 --asset-type futures --contracts RB2610,RB2611 --spot 3100` | 基差、持仓、展期与折溢价 |
| 离线案例预测 | `cases --library cases.json --path prices.csv --symbol 600519 --mapping '{"close":"收盘价"}'` | P05–P95(90%区间)、方向概率、样本外验证（须自备案例库，见下） |
| 本地文件分析 | `file --path prices.csv --mapping '{"close":"收盘价"}' --min-quality derived` | 支持 CSV/TSV/JSON/JSONL/XLSX/PDF/TXT/MD；默认 JSON，`--mapping` 与自动识别合并 |
| 多标的对比 | `batch --symbols "600519,hk:00700,us:AAPL" --min-quality derived` | 对比表、质量分布、失败/数据不足清单（insufficient 不计入均值） |
| 组合诊断 | `portfolio --symbols "600519:0.5,hk:00700:0.3,us:AAPL:0.2"` 或 `--file holdings.csv` | 全部省略权重=均分，勿混写部分权重；加权评分、HHI、中文风险标记 |
| 简报差异 | `diff --old old.json --new new.json --fail-on-material` | 评分/方向/质量/概率/因子/风险差异 |
| 报告导出 | `export --path report.json --format docx`（`pptx`/`pdf`/`markdown`/`json`/`text`） | 报告文件 |
| 预测进化 | `evolve --mode propose`（`apply` 经确认写入 `weights.json`） | 结算跟踪→命中率→融合权重建议，闭合预测回路 (v17.1) |
| 有界实时刷新 | `live --symbols 600519,510300 --iterations 3 --interval 15` | 不启动常驻线程 |
| 分享发布 | `share publish --report report.json --visibility private` | 发布行情/观点/预测/证据，返回 share_id |
| 分享管理 | `share list` / `share get <id>` / `share update <id> --report new.json` | 查询、更新、撤回、可见性、授权与审计 |

**退出码与输出契约**：`0` 正常｜`2` 参数/文件/持仓格式错误｜`3` `doctor` 异常、`analyze` 崩溃或批/组合无有效标的、分享不存在｜`4` `batch`/`portfolio` 部分失败或含 `insufficient`、或 `diff --fail-on-material` 命中实质变化｜`5` `analyze`/`file` 数据不足或未达 `--min-quality`、`batch`/`portfolio` 门禁未过（stdout `status` 为 `insufficient` 或 `quality_gate_failed`）｜`6` 报告导出/写盘/分享库失败｜`7` 分享权限不足｜`8` 分享版本冲突。`--format both` 省略 `--out` 时输出**单个 JSON 信封**（含 `markdown` 与 `report`/`data`），便于程序解析。`batch`/`portfolio` 的 `insufficient` 标的排除在评分均值与 HHI 之外。

```bash
python scripts/research_hub_cli.py doctor --offline                    # 离线能力自检（默认即离线）
python scripts/research_hub_cli.py analyze --symbol 600519 --format both --out ./out/600519
python scripts/research_hub_cli.py analyze --symbol 600519 --track --validate-history \
  --min-quality derived --format both --out ./out/600519
python scripts/research_hub_cli.py formats                             # 导出能力自检
```

兼容入口 `scripts/stock_predict.py`：`--test` 离线自检 · `600519 --simple` · `"600519,hk:00700,us:AAPL"` 跨市场批量 · `--masters 600519` 大师圆桌 · `--sector-ranking cn` · `--index-regime sh000001` · `--scenario` · `--topdown cn` · `--kb-save 600519` / `--kb-search 茅台` / `--kb-quant 茅台`。

## 5. Python API 与 MCP

```python
from stock_researcher import ResearchHub
report = ResearchHub().analyze("600519", question="当前风险收益比如何？")
print(report.direction, report.confidence, report.score, report.to_json())
print(ResearchHub.to_markdown(report))          # 可审计 Markdown
report = ResearchHub().analyze_dataset("data/prices.csv", symbol="600519")

from stock_researcher.research_export import export_bytes
docx = export_bytes(report, "docx", engine="auto")   # 同样支持 pptx / pdf

# 构造离线案例库 JSON（schema_version="16.0"，cases 数组含 case_id/symbol/dates/closes/volumes/regime/source）
from stock_researcher.research_case_forecasting import CaseLibrary
from stock_researcher.research_data import DatasetLoader
lib = CaseLibrary()
series = DatasetLoader.to_price_series(DatasetLoader.load("prices.csv"), "600519")
lib.add_series(series, regime="range", case_id="demo_1"); lib.save("cases.json")
```

MCP Server（29 个工具，`mcp_server.py`）：`command: python`、`args: ["./mcp_server.py"]`，可选 `DEEPSEEK_API_KEY`。

| 类别 | 工具 |
|---|---|
| 数据查询 | `get_stock_quote` / `get_fund_nav` / `get_macro_data` / `get_futures_quote` / `list_data_sources` |
| AI 分析 | `ai_analyze_stock` / `ai_analyze_fund` / `ai_analyze_market_regime` / `ai_analyze_master_council` / `ai_analyze_macro_outlook` / `ai_analyze_risk_report` / `ai_analyze_sector_rotation` / `ai_analyze_futures` / `ai_analyze_money_flow` / `ai_analyze_index_forecast` / `ai_analyze_portfolio` |
| 量化与预测 | `run_master_council` / `quick_predict` / `predict_multi_horizon` |
| 统一研究 | `research_brief` / `analyze_local_dataset` |
| 导出与闭环 | `export_report` / `list_export_formats` / `research_batch` / `diff_research_reports` / `research_portfolio` |
| 分享管理 | `publish_research_share` / `manage_research_share` |
| 系统 | `get_skill_status` |

## 6. 数据源与限制

**覆盖**：12 个全球市场（A 股、港、美、日、韩、英、德、法、澳、印、台、加）；股票、ETF、场外基金、指数、债券、可转债、货币基金、黄金与商品期货。

**数据源**（统一路由，按市场/类别选择并逐级降级，均免费无 Key）：腾讯 `gtimg`、东方财富 `eastmoney_api`、新浪 `sina`、雪球 `xueqiu`、同花顺 `tonghuashun`、期货交易所 `futures_exchange`；可选增强：`akshare` / `yfinance` / `finnhub`（需 Key）/ 外部 MCP（需显式授权）。

| 限制 | 说明 |
|---|---|
| 国内接口需直连 | 腾讯/东财/新浪/雪球/同花顺开代理易失败；需时设 `STOCK_RESEARCHER_DIRECT_CONNECT=1`。港美股经腾讯 `qt.gtimg.cn`/`fqkline`（美股自动补 `.OQ`/`.N` 后缀）+ 新浪美股日 K 兜底，拒绝断档序列 |
| 非实时数据 | 国内接口约 3~5 秒延迟，非交易时段返回收盘价 |
| 可选依赖 | 核心纯标准库；`mcp`、`akshare`、`yfinance`、`python-docx`、`python-pptx`、`reportlab` 为可选增强 |
| 场外基金 | 无实时净值，盘中估值仅参考，申赎以基金公司确认净值为准 |
| 期货口径 | 优先新浪/东财公开接口，失败标 `unavailable`；到期日按交易所规则，主力按持仓量（缺失用成交量）确认 |
| 安全开关 | 语音与外部 MCP 需 `STOCK_RESEARCHER_ENABLE_VOICE=1` / `STOCK_RESEARCHER_ENABLE_EXTERNAL_MCP=1`；导入包不产生进程、全局副作用或网络请求 |
| 分享权限 | 本地声明式 `owner/editor/viewer` 与 `private/unlisted/public`，不含真实登录认证；不得直接暴露到不受信任的公网环境 |
| 概率与评分 | 历史相似条件经验分布，区间为 P05–P95（90%）；样本不足/校准失败弃权并隐藏概率值，K 线不足 20 根不出具评分 |
| AI 深度解读 | 可选 `DEEPSEEK_API_KEY`（兼容 OpenAI 协议 / Ollama）；无 Key 时自动降级到规则化模板 |

## 7. 版本

当前 `17.2.1`（性能与瘦身，能力与 API 不变）：网络失败快速降级——DNS 失败、拒连、TLS 错误、4xx 与响应超限不再重试退避，只对超时、5xx/429 与连接重置保留指数退避，离线时多源降级链路不再累计上百秒等待；删除 3 个零引用死模块、清理未使用 import，技能包 106→103 文件。v17.2 统一股票/基金/期货预测展示契约（交易日范围、90%区间、置信度解释、免责声明）并新增分享发布与管理，MCP 工具增至 29；v17.1 实盘 embargo、n_eff 重叠折扣、覆盖率分报、样本不足弃权与预测闭环；v17.0 完成 9 族模块合并与旧路径兼容。版本与测试清单见 `README.md`、`_meta.json`。

## 免责声明

> ⚠️ **本工具仅供学习参考，不构成任何形式的投资建议。** 股市有风险，投资需谨慎。
