# 股票研究员 v17.2.1 — 全球智能投研（核心零依赖）

<a id="top"></a>

> **全球智能投研 v17.2.1 · Global Stock Researcher**
>
> 12 个全球市场 · 29 个 MCP 工具 · 统一概率预测 · 分享发布与本地权限 · 零依赖核心

> **中文** · 全球智能投研：A 股、港股、美股、基金、ETF、期货、黄金、债券的量化分析与概率预测，多源降级、证据可溯、纯标准库。
>
> **English** · Global quant research: A/HK/US stocks, funds, ETFs, futures, gold and bonds with probabilistic forecasts, source failover, traceable evidence, pure stdlib.

**Start here / 从这里开始** · [⚡ Quickstart / 30 秒上手](#quickstart) · [中文能力地图](#capability-map-zh) · [English capability map](#capability-map-en) · [English](#english) · [Download ZIP / 下载](https://github.com/xiaciyiding24/stock-researcher/releases/latest/download/stock-researcher.zip) · [All 30 Skills / 全部合集](https://github.com/xiaciyiding24/xiaciyiding24)

**文本导航 / Text navigation**

- 中文能力与命令：见下方「中文说明」「常用命令」。
- English capabilities and commands: see the `English` section near the end.
- 上传包仅包含 UTF-8 纯文本，不依赖图片资源。

---

<a id="quickstart"></a>
## ⚡ 30 秒上手 · 30-second quickstart

**让 Agent 自己装（推荐）**：把本仓库链接发给支持 `SKILL.md` 的 Agent（Claude Code / Codex / WorkBuddy 等），直接说：

> 帮我安装这个 Skill：https://github.com/xiaciyiding24/stock-researcher 。阅读 SKILL.md 后，用 stock-researcher 研究一下 600519 近期的数据、概率预测和证据链。

**Install with your agent** — send this repo URL to a `SKILL.md`-compatible agent and say:

> Install this skill: https://github.com/xiaciyiding24/stock-researcher . Read SKILL.md and research 600519 — data, probabilistic forecast and evidence chain — using stock-researcher.

[![Download ZIP](https://img.shields.io/badge/Download_ZIP-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/stock-researcher/releases/latest/download/stock-researcher.zip) [![All_30_Skills](https://img.shields.io/badge/All_30_Skills-0969da?style=for-the-badge&logo=github&logoColor=white)](https://github.com/xiaciyiding24/xiaciyiding24)

⭐ [喜欢就点个 Star / Star this repo](https://github.com/xiaciyiding24/stock-researcher/stargazers) — 你的 Star 会帮助更多人发现这个 Skill。/ Your star helps more people discover it.

**手动安装 / Manual install**：

```bash
git clone https://github.com/xiaciyiding24/stock-researcher.git
cd stock-researcher

# 1) 离线自检：确认一切就绪（不联网）
python scripts/research_hub_cli.py doctor --offline

# 2) 研究一只股票：行情 + 新闻 + 资金 + 基本面 + 概率预测 + 证据链
python scripts/research_hub_cli.py analyze --symbol 600519 --format markdown

# 3) 兼容入口：CLI 预测引擎
python scripts/stock_predict.py 600519 --simple
```

**环境 / Requires**：Python 3.9+ · 核心纯标准库、零必需依赖（`requirements.txt` 全部为注释的可选增强：`mcp`、`python-docx`、`python-pptx`、`reportlab`、`akshare`、`yfinance` 等）· 数据源全部免费无 Key（腾讯 / 东方财富 / 新浪 / 雪球 / 同花顺 / 期货交易所；akshare、yfinance 可选增强）· 国内接口需直连，开启代理可能反而失败（显式开关 `STOCK_RESEARCHER_DIRECT_CONNECT=1`）· 不构成投资建议。

**纯文本上传 / Text-only upload**：仓库根目录包含开发测试文件，体积可能超过平台 3MB 限制。上传前请生成专用纯文本目录，不要直接上传仓库根目录：

```bash
python clean.py --zip
python clean.py --upload-text
python clean.py --verify-upload "D:/claude 开发/专家包/upload-text"
```

上传 `D:/claude 开发/专家包/upload-text/stock-researcher/`。该目录只含 UTF-8 文本，不包含 PNG、ZIP、DOCX 等二进制文件。根目录预检会扫描 `dist/`、`data/`、`.gitignore`、`LICENSE` 等真实上传候选，因此不要直接上传仓库根目录。

---

<a id="capability-map-zh"></a>
## 中文说明

> **能力地图（文本版）**：多源数据层 → 全资产量化 → 历史案例概率预测 → 研究闭环 → 证据链与分享管理 → 多格式导出。覆盖 12 个全球市场、29 个 MCP 工具、12 个知识库适配器，核心零第三方依赖。

> 本节与中文描述一一对应：**12 个全球市场**、**29 个 MCP 工具**、**12 个知识库适配器**、**0 第三方依赖**、1d/5d/1M/3M/6M 概率预测、批量研究 / 简报差异 / 组合 HHI。

### v17.2.1 这一版做了什么（性能与瘦身，能力与 API 不变）

- **网络失败快速降级**：新增 `data_errors.is_retryable_error` 统一判定，DNS 解析失败、连接被拒、TLS 错误、4xx 与响应超限不再重试退避；只对超时、5xx/408/425/429、连接重置与响应不完整保留指数退避。已接线 `data_market._retry_request`、`data_errors.handle_request`、`EastMoneyClient._get_json`、`research_data._http_get`、`DataSourceManager._fetch_with_retry` 与 `pkg/crawl_utils.safe_request`（后者自带同口径判定，保持可独立使用）。实测离线时 `build_topdown(market="hk")` 累计退避 **127.9s → 11.6s**、`predict_multi_horizon(prices=[])` **4.8s → 0s**；剩余部分是 `data_batch` 提交侧节流与东财全局 1.2s 限流，属刻意限速，未改动。
- **删除 3 个零引用死模块（-55 KB）**：`report_stock_report_generator.py`（36 KB，仅一个 legacy 用例引用，腾讯字段映射覆盖已由 `test_market_data_cn_fields` 承担）、`quantitative_engine.py`（13 KB，零入边且顶层硬 `import numpy`，与零依赖承诺冲突）、`evolution_backtest_engine.py`（6.4 KB，零代码引用）。同步更新 `README` / `build_expert_package.py` / `agents/stock-researcher.md` / `_meta.json` 清单；回测示例改指 `quantitative_backtest`。
- **清理未使用 import**：出包源码里 123 个（56 个文件），带跨文件再导出保护，`__init__.py` 一律不动。
- **元数据修正**：`_meta.json` 压缩 v16 及以前的冗长 changelog（-13.9 KB），测试计数改为实测值。
- **技能包**：106 → 103 个文件，约 2.74 MB → 约 2.65 MB（平台上限 3 MB / 199 文件，余量由约 392 KB 增至约 480 KB）。

以下四项在 17.2.0 出包后完成，随 17.2.1 一并发布：

- **死代码清理**：通过传递可达性分析删除 74 个无调用方的顶层定义（约 2,700 行 / 106 KB），覆盖基金情绪、板块轮动、配对交易、GARCH、筛选预设等旧实现；CLI/MCP 与测试覆盖的行为保持不变。
- **启动提速**：`stock_researcher/__init__.py` 的顶层导出改为按需懒加载，`import stock_researcher` 约 1.1s → 0.01s（首次访问属性时再载入对应模块）。
- **测试提速与确定性**：测试夹具阻断真实外网，并把联网降级用例的客户端重试/限流在测试期内收紧为单次即时失败；叠加本版快速降级后全量用例由约 90–100s 降到约 32s，离线环境结果稳定。
- **一致性与清理**：统一 RSI 实现复用 `core.TechnicalIndicators.calc_rsi`；剥离 4 个源码/测试文件的 UTF-8 BOM。

### v17.2 这一版做了什么

- **统一预测展示契约**：股票、基金、期货均输出资产类型、数据起点、交易日时间范围、P05–P95（90%）区间、置信度解释、预测假设与免责声明；弃权时不输出占位概率。
- **基金与期货专项约束**：基金增加最低样本门禁及费率、经理任期、持仓集中度、规模因子；场外基金净值滞后与盘中估值会降低置信度。期货预测期达到或超过主力合约剩余期限时主动弃权，并提示展期/交割风险。
- **分享发布与管理**：新增 `share` CLI 与 MCP 分享工具，统一发布行情数据、分析观点、预测结论和证据链；支持草稿、发布、更新、撤回、删除、版本历史、乐观锁、审计，以及 `private/unlisted/public` 和 `owner/editor/viewer`。
- **权限边界**：分享权限是本地声明式身份，不包含密码、令牌或真实账号认证，不应直接暴露到不受信任的公网环境。
- **MCP 工具 27 → 29**：新增 `publish_research_share`、`manage_research_share`。

### v17.0 这一版做了什么（能力与 API 不变）

- **模块合并**：把 v16 平铺的 `<族>_<名>.py` 原子模块按职责合并回单文件——`agents` / `value_investing` / `index_analysis` / `sector_analysis` / `sentiment` / `advisor` / `analysis` / `fusion` / `core` 共 9 族，55 个旧模块并入 9 个文件；函数与类逐节点等价。`tracker` / `evolution` / `policy` 三族保留原文件。
- **旧路径兼容**：v16 及以前的扁平模块名（如 `stock_researcher.agents_buffett`）仍可导入——由 `__init__` 的旧名代理（`meta_path finder`）转发到合并后的真实模块，`mock.patch` / `monkeypatch` 打桩依旧生效；顶层 `__getattr__` 改为表驱动懒加载，导出面与 v16 一致。
- **精简**：删除无调用方的死代码 `import_engine.py` 与 `recommendation.py`；源目录文件数由 200 降至 150（低于平台上限 200）；修正 MCP 工具数断言 26→27；版本链统一 17.0.0。

### 核心能力（v16 / v15 / v14 / v12 能力全部保留）

| 能力 | 说明 | 入口 |
|---|---|---|
| **多源数据层** | 按市场/类别选源、逐级降级；每条结果标注来源、抓取时间与时效等级；源不可用时明确标 `unavailable`，不拿 0 价冒充 | `data_multi_source.py` · `research_data.py` |
| **全资产量化** | 股票 / ETF / 场外基金 / 指数 / 期货（期限结构、基差、持仓、折溢价）多因子分析；12 个全球市场 | `research_analysis.py` · `quantitative_*.py` |
| **案例概率预测** | 1d/5d/1M/3M/6M 多因子历史案例匹配 + 经验分布、分位数、方向概率与区间；purge/embargo 样本外验证；输出 Brier 技能、幅度 MAE、覆盖率、分折稳定性与复核条件，样本不足或不稳定自动弃权；统一标注交易日范围与置信度解释 | `research_case_forecasting.py` · `cases` 子命令 |
| **分享管理** | 行情/观点/预测/证据统一发布；版本历史、可见性、本地角色权限与审计 | `research_sharing.py` · `share` |
| **研究闭环** | 多标的批量研究对比表（带数据质量门槛）；两份简报差异对比并判定实质性变化；组合级研究（加权聚合 / HHI 集中度 / 风险标记） | `research_batch.py` · `research_portfolio.py` |
| **证据链简报** | 每条结论绑定来源、时间与数据质量；冲突信号保留而不抹平；Markdown / JSON 输出 | `research_hub.py` · `research_brief` |
| **跟踪与行为** | 持仓金额按股数计算并持久化；预测按真实 K 线日期结算；警报稳定 ID 去重；本地行为事件与调仓频率分析 | `tracker_*.py` · `advisor.py` |
| **报告导出** | Word / PPT / PDF / Markdown / JSON / 纯文本，纯标准库渲染 + 可选第三方引擎 | `export` / `formats` 子命令 · `export_report` |
| **MCP 与知识库** | MCP Server 29 个工具；12 个知识库适配器双向同步（写入 + 回读离线量化） | `mcp_server.py` · `knowledge_sync.py` |

### 常用命令

```bash
# 离线能力自检（不联网）
python scripts/research_hub_cli.py doctor --offline

# 在线研究：行情/历史 + 新闻/公告 + 资金 + 基本面 + 概率预测 + 证据链
python scripts/research_hub_cli.py analyze --symbol 600519 --format markdown
python scripts/research_hub_cli.py analyze --symbol 600519 --min-quality derived
python scripts/research_hub_cli.py analyze --symbol 110022 --asset-type fund --format both --out data/reports/110022
python scripts/research_hub_cli.py analyze --symbol RB2610 --asset-type futures --contracts RB2610,RB2611 --spot 3100

# 有界实时刷新
python scripts/research_hub_cli.py live --symbols 600519,510300,AU2502 --iterations 3 --interval 15

# 分析已有 CSV / JSON / XLSX / PDF / 文本
python scripts/research_hub_cli.py file --path data/prices.csv --symbol 600519 --format json

# 案例预测：用本地历史案例库预测当前行情（完全离线）+ 样本外验证
python scripts/research_hub_cli.py cases --library data/cases.json --path data/prices.csv --symbol 600519 --format json

# 批量研究：对比表 + 汇总 + 失败清单（单标的失败不拖垮整批）
python scripts/research_hub_cli.py batch --symbols "600519,hk:00700,AAPL" --format markdown
python scripts/research_hub_cli.py batch --symbols "600519,110022,RB2610" --min-quality derived --format both --out data/reports/group

# 组合级研究：多持仓加权聚合 / HHI 集中度 / 风险标记
python scripts/research_hub_cli.py portfolio --symbols "600519:0.5,hk:00700:0.3,us:AAPL:0.2" --format markdown
python scripts/research_hub_cli.py portfolio --file holdings.csv --min-quality derived --format both --out data/reports/portfolio

# 两份简报差异：评分/方向/质量/周期概率/因子/风险，含实质性变化判定
python scripts/research_hub_cli.py diff --old data/reports/old.json --new data/reports/new.json
python scripts/research_hub_cli.py diff --old old.json --new new.json --fail-on-material

# 导出能力自检 / 把已保存的 JSON 简报转成其他格式
python scripts/research_hub_cli.py formats
python scripts/research_hub_cli.py export --path report.json --format docx --out report.docx

# 分享发布与管理（默认库：~/.stock-researcher/shares.json）
python scripts/research_hub_cli.py share publish --report report.json --visibility private --actor owner
python scripts/research_hub_cli.py share list --actor owner
python scripts/research_hub_cli.py share get <share_id> --actor owner --format markdown
python scripts/research_hub_cli.py share update <share_id> --report new_report.json --actor owner --expected-version 2
python scripts/research_hub_cli.py share grant <share_id> --user analyst --role editor --actor owner
python scripts/research_hub_cli.py share withdraw <share_id> --actor owner
```

### 30 秒上手（兼容入口 `stock_predict.py`）

```bash
python scripts/stock_predict.py --test                # 离线自检
python scripts/stock_predict.py 600519 --simple       # 查看一只股票
python scripts/stock_predict.py 600519 --simple --quick   # 快速模式（跳过耗时计算）
```

### 常用命令速查（`stock_predict.py`）

| 场景 | 命令 |
|------|------|
| A 股单股 | `python scripts/stock_predict.py 600519` |
| 港股 | `python scripts/stock_predict.py hk:00700 --simple` |
| 美股 | `python scripts/stock_predict.py us:AAPL --simple` |
| 全球指数 | `python scripts/stock_predict.py idx:N225 --simple` |
| 黄金期货 | `python scripts/stock_predict.py gold:comex --simple` |
| 批量多市场 | `python scripts/stock_predict.py "600519,hk:00700,us:AAPL"` |
| JSON 输出 | `python scripts/stock_predict.py 600519 --json` |
| 板块 RPS 排名 | `python scripts/stock_predict.py --sector-ranking cn` |
| 市场体制 | `python scripts/stock_predict.py --index-regime sh000001` |
| 宏观情景 | `python scripts/stock_predict.py --scenario` |
| 自上而下全景 | `python scripts/stock_predict.py --topdown cn` |
| 大佬圆桌 | `python scripts/stock_predict.py --masters 600519` |
| 批量并行 + 耗时 | `python scripts/stock_predict.py "600519,000858" --timing` |
| 知识库状态 | `python scripts/stock_predict.py --kb` |
| 保存到知识库 | `python scripts/stock_predict.py --kb-save 600519`（可加 `--kb-target` 指定 12 适配器） |
| 知识库检索 | `python scripts/stock_predict.py --kb-search 茅台` |
| 知识库回读量化 | `python scripts/stock_predict.py --kb-quant 茅台`（离线体检 + 形态预测） |
| 语音交互（源码树） | `python run_voice.py` 或 `python scripts/stock_predict.py --voice`；需 `STOCK_RESEARCHER_ENABLE_VOICE=1`，该模块不在上架包内 |

### Python 一行调用

```python
from stock_researcher import quick_research
result = quick_research("600519", question="当前风险收益比如何？")
print(result["executive_summary"])
print(result["forecasts"])
```

### 功能速查（顶层导出）

```python
# 价值投资分析
from stock_researcher.value_investing import ValueInvestingDecision
print(ValueInvestingDecision.format_report(ValueInvestingDecision().analyze("600519")))

# 基金十维评分
from pkg.fund_analyzer import score_fund_v3
print(score_fund_v3("110022"))

# 多资产推演（股票/基金/期货/指数）
from stock_researcher import quick_forecast, detect_asset_type
print(detect_asset_type("fund:110022"))     # → fund
print(detect_asset_type("etf:510300"))      # → fund
print(quick_forecast("fund:110022")["direction"])

# 统一量化体检（纯标准库）
from stock_researcher import compute_quant_metrics, format_quant_metrics
metrics = compute_quant_metrics(
    [100, 101, 103, 102, 105, 104, 106],
    benchmark_prices=[100, 100.5, 101, 101.5, 102, 102.5, 103],
)
print(format_quant_metrics(metrics))

# 投资筛选（PE<20 且 ROE>15 的港股）
from stock_researcher.screening import UnifiedScreener
print(UnifiedScreener().screen_stocks({"pe_max": 20, "roe_min": 15}, market="hk")[:5])

# 舆情监控
from stock_researcher.sentiment import UnifiedSentimentEngine
print(UnifiedSentimentEngine().analyze_stock("00700", "hk"))

# 策略回测（纯标准库）
from stock_researcher.quantitative_backtest import quick_backtest, RSIStrategy
print(quick_backtest(strategy=RSIStrategy(),
                     prices=[100, 102, 98, 95, 105, 110, 108, 115],
                     indicators={"rsi": [50, 55, 35, 25, 45, 60, 55, 70]}))

# 深度板块：RPS 相对强度 / 宽度 / 主题概念 / 轮动周期
from stock_researcher import rps_ranking, analyze_breadth, list_themes, analyze_theme, detect_cycle_stage
print([(r.sector, r.rps_score, r.rps_percentile, r.rs_trend) for r in rps_ranking("cn")[:5]])
print(analyze_breadth("电子").health, analyze_theme("AI算力", "cn")["strength"].rps_score)
print(detect_cycle_stage("cn").stage)

# 深度指数：市场体制 / 波动率体制 / 市场结构 / 市场内含 / 真实 PE 分位
from stock_researcher import (classify_market_regime, analyze_volatility,
                              analyze_market_structure, analyze_market_internals,
                              classify_index_valuation)
print(classify_market_regime("sh000001").regime)
print(analyze_volatility("sh000001").regime)
print(analyze_market_structure("sh000001").trend_structure)
print(analyze_market_internals("sh000300").mcclellan)
iv = classify_index_valuation("sh000300")
print(iv.pe, iv.pe_percentile, iv.valuation_label, iv.data_mode)

# 体制感知预测 / 宏观情景 / 自上而下全景
from stock_researcher.fusion import MultiHorizonForecaster
fc = MultiHorizonForecaster().forecast_stock("600519", regime="auto")
print(fc.regime, fc.horizons["1M"].direction, fc.horizons["1M"].confidence)
from stock_researcher import analyze_scenarios, calibrate_confidence, build_topdown
print(analyze_scenarios(0.08, 0.20).weighted_return)
print(calibrate_confidence(0.7, horizon="1M"))
print(build_topdown("cn").summary)

# 定期报告解读（年报/半年报/季报 同比环比 + 亮点风险）
from stock_researcher import interpret_report, format_report
rep = interpret_report("600519", period="2024")
print(rep.verdict, rep.metrics["revenue_yoy"], rep.metrics["net_profit_yoy"])
print(format_report(rep))

# 高级量化统计（滚动指标 / 回撤剖析 / 凯利仓位 / 一站式体检）
from stock_researcher import rolling_metrics, drawdown_report, kelly_fraction, quick_advanced_stats
rolling_metrics(prices, window=60)
drawdown_report(prices)
kelly_fraction(0.55, 1.8)
quick_advanced_stats(prices)

# 大佬圆桌（6 位大师策略共识参考面板）
from stock_researcher import MasterInput, MasterCouncil
inp = MasterInput.from_market(code="600519", price=1500, pe=22, roe=30, closes=prices)
rep = MasterCouncil().analyze(inp)
print(MasterCouncil.format(rep))

# 口语指令解析（纯文本随包交付）
from stock_researcher import parse_voice_command
print(parse_voice_command("预测茅台"))
```

> v17 起 `value_investing` / `fusion` / `sentiment` / `index_analysis` / `sector_analysis` / `agents` / `analysis` / `advisor` / `core` 为合并后的单文件模块；v16 及以前的扁平模块名（如 `stock_researcher.value_investing_decision_integration`）仍可导入。

### 知识库交互（12 适配器）

| 适配器 | 说明 | 凭证 |
|---|---|---|
| `local` | 本地兜底库 `data/knowledge_base/`，MD5 幂等 | 无需 |
| `obsidian` | 直写 Vault 目录（Markdown + frontmatter） | `OBSIDIAN_VAULT_PATH` 或 `config/knowledge_config.json` |
| `ima` | 腾讯 IMA OpenAPI（笔记创建→知识库关联→检索） | `IMA_OPENAPI_CLIENTID` / `IMA_OPENAPI_APIKEY` |
| `dify` | Dify Knowledge API（create/update/retrieve） | `DIFY_API_KEY`（可选 `DIFY_BASE_URL` / `DIFY_DATASET_ID`） |
| `ragflow` | RAGFlow 开源 RAG（dataset 定位/创建 + multipart 上传 + 语义检索） | `RAGFLOW_API_KEY`（可选 `RAGFLOW_BASE_URL`） |
| `fastgpt` | FastGPT（虚拟集合 + pushData 全文入库 + 语义检索） | `FASTGPT_API_KEY`（可选 `FASTGPT_BASE_URL`） |
| `maxkb` | MaxKB（web 文档入库 + hit_test 命中检索） | `MAXKB_API_KEY`（可选 `MAXKB_BASE_URL`） |
| `yuque` | 语雀（同名文档新建/PUT 更新 + 全站检索） | `YUQUE_TOKEN` + `YUQUE_REPO`（或 `YUQUE_LOGIN` + `YUQUE_REPO_NAME`） |
| `feishu` | 飞书知识库（租户令牌 + wiki 建节点 + 正文写入） | `FEISHU_APP_ID` / `FEISHU_APP_SECRET`（可选 `FEISHU_WIKI_SPACE_ID`） |
| `notion` | Notion（新建页面，同名幂等追加） | `NOTION_API_KEY` + `NOTION_PARENT_PAGE_ID` |
| `siyuan` | 思源笔记（本地内核 API，笔记本定位 + Markdown 直写 + 全文检索） | 无需（可选 `SIYUAN_URL` / `SIYUAN_TOKEN` / `SIYUAN_NOTEBOOK`） |
| `logseq` | Logseq 图谱（直写 `pages/*.md`，索引外置不污染图谱） | `LOGSEQ_GRAPH_PATH` |

保存的笔记内嵌机读 JSON（价格序列/评分/蒙特卡洛），`--kb-quant` 据此离线跑 QuantMetrics 体检 + 历史形态匹配预测，无需重新联网拉行情。同步日志存 `data/knowledge_sync_log.json`（保留 200 条）。

### 代码格式速查

| 市场 | 格式 | 示例 |
|------|------|------|
| A 股 | 6 位数字 | `600519` `cn:600519` |
| 港股 | hk: + 代码 | `hk:00700` `00700.HK` |
| 美股 | us: + 代码 | `us:AAPL` `AAPL.US` |
| 全球指数 | idx: + 指数码 | `idx:N225` `idx:SPX` `idx:上证指数` |
| 商品期货 | 品种:交易所 | `gold:comex` `crude:wti` |
| 基金 / ETF | fund: / etf: + 代码 | `fund:110022` `etf:510300` |

### MCP Server（29 个工具）

| 分组 | 工具 |
|---|---|
| 行情与数据 | `get_stock_quote` · `get_fund_nav` · `get_futures_quote` · `get_macro_data` · `list_data_sources` |
| AI 深度分析 | `ai_analyze_stock` · `ai_analyze_fund` · `ai_analyze_market_regime` · `ai_analyze_master_council` · `ai_analyze_macro_outlook` · `ai_analyze_risk_report` · `ai_analyze_sector_rotation` · `ai_analyze_futures` · `ai_analyze_money_flow` · `ai_analyze_index_forecast` · `ai_analyze_portfolio` |
| 大师圆桌与预测 | `run_master_council` · `quick_predict` · `predict_multi_horizon` |
| 研究闭环 | `research_brief` · `analyze_local_dataset` · `research_batch` · `research_portfolio` · `diff_research_reports` |
| 报告导出 | `export_report` · `list_export_formats` |
| 分享管理 | `publish_research_share` · `manage_research_share` |
| 状态 | `get_skill_status` |

接入方式：`{"mcpServers": {"stock-researcher": {"command": "python", "args": ["mcp_server.py"]}}}`（在仓库根目录启动；`mcp` 为可选依赖 `pip install "mcp>=1.0.0"`，兼容 1.x/2.x）。

### 主要功能模块（v17 布局）

| 模块 | 说明 | 依赖 |
|------|------|------|
| **scripts/stock_predict.py** | CLI 预测引擎（12 项指标 + 蒙特卡洛 + 七维评分，兼容入口） | 零依赖 |
| **scripts/research_hub_cli.py** | ★ 统一研究 CLI（analyze / batch / diff / portfolio / cases / live / file / export / doctor） | 零依赖 |
| **stock_researcher/value_investing.py** | DCF 估值 + 护城河 + 财务健康 + 管理层 + 行业分析 | 零依赖 |
| **stock_researcher/fusion.py** | 多周期预测（1d~6M，10 维信号融合）+ 体制条件化权重 | 零依赖 |
| **stock_researcher/sector_analysis.py** | RPS 相对强度 / 宽度 / 离散度 / 主题概念 / 轮动周期 | 零依赖 |
| **stock_researcher/index_analysis.py** | 市场体制 / 波动率体制 / 市场结构 / 内含 / McClellan / 真实 PE 分位 | 零依赖 |
| **stock_researcher/sentiment.py** | 新闻 + 论坛 + 研报舆情监控 | 零依赖 |
| **stock_researcher/agents.py** | 巴菲特/格雷厄姆/林奇 + 索罗斯/费雪/达利欧/马克斯/格林布拉特/利弗莫尔圆桌共识 | 零依赖 |
| **stock_researcher/advisor.py** | 组合优化 / 用户画像 / 行为分析 | 零依赖 |
| **stock_researcher/analysis.py** | 五维分析 / 资产预测 / 自上而下全景 | 零依赖 |
| **stock_researcher/core.py** | 核心分析器 / 技术面 / 估值 / 预测引擎 | 零依赖 |
| **stock_researcher/research_*.py** | 研究中枢 / 批量 / 组合 / 案例预测 / 导出 / 证据契约 | 零依赖 |
| **stock_researcher/asset_profiles.py** | 股票/基金/期货统一资产画像、预测时间范围与置信度口径 | 零依赖 |
| **stock_researcher/research_sharing.py** | 分享发布、版本历史、可见性、本地角色权限与审计 | 零依赖 |
| **stock_researcher/quantitative_*.py** | GARCH / 因子 / 配对交易 / 期货 / 债券 / 高级统计 | 可选 numpy |
| **stock_researcher/knowledge_sync.py** | 12 个知识库适配器双向同步 | 零依赖 |
| **pkg/fund_analyzer.py** | 基金十维评分 + VaR + 风格漂移检测 | 零依赖 |

### ⚠️ 重要提示（必读）

| 限制 | 说明 |
|------|------|
| 🔴 **需国内直连** | 数据源为腾讯/东财国内接口，**开启代理反而会失败**（会走海外 IP 被拒）；需要无代理访问时显式设置 `STOCK_RESEARCHER_DIRECT_CONNECT=1` |
| 🟡 **时效分层** | 公开接口通常有延迟；每条数据标 `freshness`（realtime/delayed/closing/estimated/stale）与 `as_of`，不承诺逐笔实时 |
| 🟡 **评分≠盈利预测** | 评分是综合打分，**不等于**上涨概率；概率字段另有出处（经验分布 + 可选校准），**不保证未来** |
| 🟡 **不构成投资建议** | 仅供学习参考，买卖决策自行负责 |
| 🟡 **akshare 可选** | 部分高级功能需要 `pip install akshare`，未装自动降级 |
| 🟡 **分享权限边界** | `owner/editor/viewer` 与 `private/unlisted/public` 是本地声明式权限，不包含真实登录认证；不要直接暴露到公网 |

### ❓ 常见问题与避坑指南

**Q1: 开了代理（VPN）后数据获取失败？**
腾讯/东财数据源只接受国内 IP，开启代理反而会失败。关闭代理后再运行，或设置代理绕过国内地址；代码层面可设 `STOCK_RESEARCHER_DIRECT_CONNECT=1` 显式安装无代理 opener。

**Q2: 港股/美股代码怎么写？** 必须加市场前缀：
```bash
python scripts/stock_predict.py hk:00700      # 港股腾讯
python scripts/stock_predict.py us:AAPL        # 美股苹果
python scripts/stock_predict.py "600519,hk:00700,us:AAPL"  # 批量
```

**Q3: 全球指数代码怎么写？** 用 `idx:` 前缀 + 指数代码：
```bash
python scripts/stock_predict.py idx:N225       # 日经225
python scripts/stock_predict.py idx:SPX        # 标普500
python scripts/stock_predict.py idx:上证指数    # 中文名也行
```

**Q4: 预测评分 70 分是不是一定会涨？** 不是。评分 70 只是综合打分，不代表 70% 的上涨概率；概率要看报告里的概率字段（经验分布 + 可选校准），且不保证未来。

**Q5: 返回的数据是实时的吗？** 不承诺逐笔实时。腾讯/东财等公开接口通常有数秒延迟，非交易时段返回收盘价；报告与 JSON 会标注来源、抓取时间、`freshness` 和 `as_of`。高频交易请使用有授权的专业行情。

**Q6: akshare 相关功能报错？** akshare 是可选依赖，未安装时自动降级。如需使用：`pip install akshare`。

**Q7: 速度太慢怎么办？** 使用 `--quick` 模式跳过蒙特卡洛模拟和全球风险偏好获取：`python scripts/stock_predict.py 600519 --simple --quick`。

**Q8: 如何判断工具是否正常工作？** 先跑 `python scripts/research_hub_cli.py doctor --offline`，再跑 `python scripts/stock_predict.py --test`。

**Q9: 为什么有些股票分析结果为空？** 可能原因：1）代码格式错误（港股/美股需加前缀）；2）该股票在腾讯/东财无数据；3）网络问题。先用 `--test` 确认环境正常。

**Q10: 能分析期货/期权吗？** 支持国内商品/金融期货真实报价、基差、期限结构、持仓与概率预测；期权仍不在承诺范围内。

### 目录结构

```
stock-researcher/
├── SKILL.md                    # Agent 触发指南（frontmatter 含中英文描述与 auto_trigger）
├── README.md                   # 中英文说明 + 能力地图 + 快速上手
├── agents/                     # 专家包 Agent 定义
├── scripts/
│   ├── stock_predict.py        # CLI 预测引擎（兼容入口）
│   └── research_hub_cli.py     # ★ 一键研究 CLI（analyze/batch/diff/portfolio/cases/live/file/export/doctor）
├── stock_researcher/           # 核心模块库（v17 合并为 9 族单文件 + 数据/量化/研究/导出模块）
├── pkg/                        # 基金分析 + HTTP 工具
├── config/                     # 配置文件（settings.json / api_keys.json 模板）
├── mcp_server.py               # MCP Server（29 个工具）
├── clean.py                    # 交付前清理与出包脚本（--dry-run / --zip / --upload-text）
├── tests/                      # 测试用例（1,381 例，含版本链/文档契约/回归闸门）
└── requirements.txt            # 核心零依赖，可选增强以注释登记
```

### 测试与交付

- **测试**：`python runtests.py tests/ -q --tb=short -p no:cacheprovider`（本机 Windows / Python 3.13 实测 **1,361 passed, 23 skipped**，共 1,384 例，全量约 32–39 秒，随机器负载波动；跳过的为依赖可选模块或用例自带跳过条件的条目）。
- **交付合规**：`python clean.py --dry-run` 自检——源目录候选 **155** 个文件（低于 200 上限）；技能包剔除 `tests/`、构建脚本与语音/外部 MCP 模块后 **103** 个文件 / 约 **2.65 MB**，低于 3 MB 上限，余量约 **480 KB**。
- **出包**：

```bash
python clean.py --dry-run        # 只列问题项
python clean.py --zip            # 出技能包 zip（产物落在包外）
python clean.py --upload-text    # 展开为纯文本上传目录（平台禁用 zip 时）
python clean.py --verify-upload <目录>   # 按平台规则校验待上传目录
```

### 免责声明

> ⚠️ **本工具仅供学习参考，不构成任何形式的投资建议。** 股市有风险，投资需谨慎。

<a id="english"></a>
## English

> **Capability map (text edition)**: multi-source data → all-asset quant → case-based forecasts → research loop → evidence chain and managed sharing → multi-format export. Covers 12 global markets, 29 MCP tools and 12 knowledge-base adapters with a zero-dependency core.

> The image above matches this English description one-to-one: **12 global markets**, **29 MCP tools**, **12 knowledge-base adapters**, **0 third-party dependencies**, 1d/5d/1M/3M/6M probabilistic forecasts, batch research / report diff / portfolio HHI.

<a id="capability-map-en"></a>
### What it is

**Global Stock Researcher** is a pure-Python, zero-dependency investment research toolkit for 12 global markets (A-shares, Hong Kong and US stocks, funds, ETFs, indices, futures, gold and bonds). It combines multi-source market data with automatic failover, all-asset quantitative analysis, probabilistic case-based forecasts, batch and portfolio research, auditable evidence chains and Word/PPT/PDF export — exposed through a CLI, a Python API and a 29-tool MCP server. Every free data source needs no API key.

### Core capabilities

- **Multi-source data layer.** Routes each market/category to a primary source with automatic failover (Tencent, Eastmoney, Sina, Xueqiu, Tonghuashun, futures exchanges; optional akshare/yfinance). Every result carries its source, fetch time and freshness level; unavailable feeds are explicitly marked `unavailable` instead of passing a zero price or an empty table.
- **All-asset quantitative analysis.** Stocks, ETFs, off-exchange funds, indices, futures (term structure, basis, open interest, premium/discount), gold, bonds and convertible bonds — multi-factor scoring, valuation percentiles, technicals, money flow, sector RPS ranking, market-regime detection, top-down macro-to-sector views, and periodic-report interpretation.
- **Probabilistic case-based forecasts.** Multi-factor historical case matching for 1d/5d/1M/3M/6M horizons returns empirical distributions, quantiles, direction probabilities and intervals. Out-of-sample validation uses purge/embargo splits and reports Brier skill, MAE, interval coverage and fold stability; the engine abstains when samples are insufficient or unstable. Fund NAV timing and futures contract expiry are explicit guardrails.
- **Managed sharing.** Publish and manage market data, analysis views, forecasts and evidence with version history, visibility controls, local roles and audit events.
- **Research loop.** Multi-symbol batch research with comparison tables and data-quality gates; report-to-report diff that flags material changes (score shift ≥10, direction flip, quality-state change, probability shift ≥10 pp); portfolio-level research with weight-aware aggregation, HHI concentration, top-weight concentration and mechanical risk flags.
- **Evidence chain.** Every conclusion is bound to its source, time and data quality; conflicting signals are kept in a conflict ledger rather than smoothed over.
- **Tracking and behavior.** Position amounts are stored by share count; forecasts settle against real candlestick dates; alerts are deduplicated by stable ID; local behavior events and rebalancing frequency feed analytics.
- **Report export.** Markdown, JSON, plain text, Word, PowerPoint and PDF via a pure-stdlib renderer with optional python-docx / python-pptx / reportlab engines.
- **MCP server and knowledge base.** 29 MCP tools for quotes, AI analysis, master-investor council, forecasts, research briefs, batch/portfolio research, report diff, export and managed sharing; 12 knowledge-base adapters (local, Obsidian, IMA, Dify, RAGFlow, FastGPT, MaxKB, Yuque, Feishu, Notion, SiYuan, Logseq) with two-way sync.

### Quick start

```bash
git clone https://github.com/xiaciyiding24/stock-researcher.git
cd stock-researcher

# 1) Offline self-check (no network)
python scripts/research_hub_cli.py doctor --offline

# 2) Research a stock: quotes + news + money flow + fundamentals + forecasts + evidence chain
python scripts/research_hub_cli.py analyze --symbol 600519 --format markdown

# 3) Batch research, report diff and portfolio research
python scripts/research_hub_cli.py batch --symbols "600519,hk:00700,us:AAPL" --format markdown
python scripts/research_hub_cli.py diff --old old.json --new new.json
python scripts/research_hub_cli.py portfolio --symbols "600519:0.5,hk:00700:0.3,us:AAPL:0.2" --format markdown

# 4) Offline case-based forecast with a local case library
python scripts/research_hub_cli.py cases --library data/cases.json --path data/prices.csv --symbol 600519 --format json

# 5) Compatible prediction CLI
python scripts/stock_predict.py 600519 --simple
```

### Requirements

Python 3.9+. The core is pure standard library with **zero mandatory dependencies**; `requirements.txt` lists optional extras as comments (`mcp`, `python-docx`, `python-pptx`, `reportlab`, `akshare`, `yfinance`, `numpy`). All default data sources are free and keyless. Domestic endpoints may fail behind a proxy — set `STOCK_RESEARCHER_DIRECT_CONNECT=1` only when you explicitly need a no-proxy opener.

For platform upload, generate the text-only package instead of uploading the repository root (which includes development tests and may exceed 3 MB): run `python clean.py --zip`, then `python clean.py --upload-text`, and upload the resulting `upload-text/stock-researcher/` directory.

### MCP server (29 tools)

Point your MCP client at `python mcp_server.py` from the repository root (requires the optional `mcp>=1.0.0` package; both MCP 1.x and 2.x APIs are supported). Tools cover quotes and macro data, AI deep analysis with 11 templates, master-investor council, quick and multi-horizon predictions, `research_brief`, `analyze_local_dataset`, `research_batch`, `research_portfolio`, `diff_research_reports`, `export_report`, `list_export_formats`, `publish_research_share`, `manage_research_share` and `get_skill_status`.

### Safety boundaries and limitations

- **Data is not faked.** Missing or failed feeds are reported as unavailable; the toolkit never substitutes zero prices or empty tables.
- **Forecasts are not promises.** Probabilities come from empirical distributions of historically similar conditions, calibrated out-of-sample where possible; thin or unstable samples lead to abstention. Every forecast states its trading-day range, 90% interval and confidence explanation. Scores are not profit guarantees.
- **Managed sharing is local.** Shares include market data, views, forecasts and evidence, with version history, `private/unlisted/public` visibility and `owner/editor/viewer` roles. Identity is declarative and unauthenticated; do not expose the store to an untrusted public network.
- **No investment advice.** Outputs are for research and learning only. Markets carry risk; decisions are your own.
- **Proxy warning.** Tencent/Eastmoney endpoints expect mainland China IPs; an enabled VPN/proxy can cause failures.
- **Freshness matters.** Public endpoints are delayed and return closing prices outside trading hours; every record carries `freshness` and `as_of`.

### Tests and packaging

- Run `python runtests.py tests/ -q --tb=short -p no:cacheprovider` — on Windows / Python 3.13 this release reports **1,361 passed, 23 skipped** out of 1,384 collected tests in roughly 32–39 seconds depending on machine load.
- `python clean.py --dry-run` checks delivery compliance: 155 source files (under the 200-file limit); the skill package is 103 files / about 2.65 MB after excluding tests and build scripts (limit 3 MB, ~480 KB headroom).
- `python clean.py --zip` builds the release ZIP; `python clean.py --upload-text` expands a plain-text upload tree when ZIP containers are not accepted.

### License

MIT License © 2026 xiaciyiding24. See [LICENSE](LICENSE).

---

## 使用边界 / Usage boundaries

- **中文**：请先阅读 `SKILL.md` 与仓库内的参考文档；核验输入、来源、假设与输出，再用于实际决策。涉及外部发送、提交、付款、投资或隐私数据时，最终操作由用户确认。
- **English**: Read `SKILL.md` and the repository references first. Verify inputs, sources, assumptions and outputs before acting. For external messages, submissions, payments, investments or private data, the user should make the final decision.

## License / 许可

MIT License © 2026 xiaciyiding24 · 可自由使用、复制、修改、合并、发布、分发、再许可及销售，须保留版权与许可声明。见 [LICENSE](LICENSE)。

<p align="right"><sub><a href="#top">↑ 中文 / Back to top</a></sub></p>
