#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Research Intelligence Hub CLI（版本号见 stock_researcher.constants.VERSION）。

用法：
  python scripts/research_hub_cli.py doctor --offline
  python scripts/research_hub_cli.py live --symbols 600519,AU2502
  python scripts/research_hub_cli.py analyze --symbol 600519 --format markdown
  python scripts/research_hub_cli.py analyze --symbol 600519 --min-quality derived
  python scripts/research_hub_cli.py analyze --symbol 600519 --format pdf --out reports/moutai.pdf
  python scripts/research_hub_cli.py batch --symbols 600519,hk:00700,AAPL --format both --out reports/group
  python scripts/research_hub_cli.py diff --old old.json --new new.json --format markdown
  python scripts/research_hub_cli.py file --path data.csv --symbol 600519 --format both
  python scripts/research_hub_cli.py formats
  python scripts/research_hub_cli.py export --path brief.json --format pptx --out deck.pptx
  python scripts/research_hub_cli.py share publish --report brief.json --visibility private

退出码：0 成功；2 输入/文件问题；3 分析失败或分享不存在；4 部分标的失败或
（diff 模式下）`--fail-on-material` 检测到实质变化；5 数据质量未达标；6 导出/分享库失败；
7 分享权限不足；8 分享版本冲突。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stock_researcher import research_export
from stock_researcher.research_batch import (
    BatchResearcher, compare_report_files, GATE_CHOICES, meets_quality
)
from stock_researcher.research_portfolio import (
    PortfolioResearcher, holdings_from_file,
)
from stock_researcher.research_case_forecasting import CaseBasedForecastEngine, CaseLibrary
from stock_researcher.research_contracts import DISCLAIMER, ResearchReport
from stock_researcher.research_data import DatasetLoader, LiveDataProvider, infer_market
from stock_researcher.research_hub import ResearchHub
from stock_researcher.research_sharing import (
    ShareConflictError, ShareError, ShareNotFoundError, SharePermissionError,
    ShareStore, ShareValidationError, default_actor_id, default_share_store,
    share_to_markdown,
)

_BINARY_FORMATS = ("docx", "pptx", "pdf")
_FORMAT_CHOICES = ["markdown", "json", "text", "docx", "pptx", "pdf", "both"]


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)


def _render(report: ResearchReport, fmt: str) -> str:
    return research_export.render_text(report, fmt)


def cmd_doctor(args: argparse.Namespace) -> int:
    result = ResearchHub().doctor(offline=args.offline)
    print(_json(result))
    return 0 if result.get("status") == "ok" else 3


def cmd_formats(args: argparse.Namespace) -> int:
    print(_json(research_export.self_check()))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """将已保存的 JSON 简报重新导出成其他格式，不必重新跑分析。"""
    try:
        payload = json.loads(Path(args.path).read_text(encoding="utf-8"))
    except Exception as exc:
        print(_json({"status": "error", "error": "读取 JSON 简报失败：%s" % str(exc)[:200]}))
        return 2
    result = research_export.export(payload, args.format, args.out or None, args.engine)
    print(_json(result))
    return 0 if result.get("success") else 6


def cmd_evolve(args: argparse.Namespace) -> int:
    """预测进化例行：结算已跟踪预测→按模型/周期统计命中→生成融合权重建议。

    --mode propose 只建议（写审计，不改权重）；--mode apply 经确认后写入 weights.json，
    由 fusion._load_weights 消费，闭合"预测→跟踪→校准→权重"回路 (v17.1)。
    """
    from stock_researcher.evolution_evolution_runner import run_self_evolution
    try:
        result = run_self_evolution(mode=args.mode)
    except Exception as exc:
        print(_json({"status": "error", "error": "进化例行失败：%s" % str(exc)[:200]}))
        return 3
    result["status"] = "ok"
    print(_json(result))
    return 0


def _write_text(text: str, out: str, suffix: str) -> str:
    """把文本写到 out（补齐扩展名）；out 为空时打到 stdout，返回空串。"""
    if not out:
        print(text)
        return ""
    target = Path(out).expanduser()
    if target.suffix.lower() != suffix:
        target = target.with_suffix(suffix)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))
    return str(target)


def cmd_batch(args: argparse.Namespace) -> int:
    """多标的批量研究；单标的失败只落成一行错误，不中断整批。"""
    provider = LiveDataProvider(use_network=not args.offline, cache_ttl=args.cache_ttl)
    try:
        result = BatchResearcher(hub=ResearchHub(provider=provider),
                                 max_workers=args.workers).run(
            args.symbols, min_quality=args.min_quality,
            question=args.question, asset_type=args.asset_type or None,
            market=args.market or None, history_days=args.days,
            include_news=not args.no_news, include_flow=not args.no_flow,
            include_fundamentals=not args.no_fundamentals,
        )
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 2

    written: List[str] = []
    payload = result.to_dict()
    has_insufficient = any(r.status == "insufficient" for r in result.rows)
    has_error = any(r.status == "error" for r in result.rows)
    payload["status"] = (
        ("insufficient" if (has_insufficient and not has_error) else "error")
        if not result.ok_rows
        else "partial" if result.failed_rows
        else "ok" if result.gate_passed else "quality_gate_failed")
    payload["quality_gate"] = {"min_quality": args.min_quality or "any",
                               "passed": result.gate_passed}
    if args.format == "both" and not args.out:
        # 单 JSON 信封输出，stdout 保持可直接 json.loads
        print(_json({"status": payload["status"], "markdown": result.to_markdown(),
                     "data": payload, "disclaimer": DISCLAIMER}))
        if not result.ok_rows:
            return 3
        if result.failed_rows:
            return 4
        return 0 if result.gate_passed else 5
    try:
        if args.format in ("markdown", "both"):
            out = str(Path(args.out).with_suffix("")) + ".md" if args.out and args.format == "both" else args.out
            path = _write_text(result.to_markdown(), out, ".md")
            if path:
                written.append(path)
        if args.format in ("json", "both"):
            out = str(Path(args.out).with_suffix("")) + ".json" if args.out and args.format == "both" else args.out
            path = _write_text(_json(payload), out, ".json")
            if path:
                written.append(path)
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 6

    if written:
        print(_json({"status": payload["status"],
                     "summary": result.summary, "written": written,
                     "disclaimer": DISCLAIMER}))
    if not result.ok_rows:
        return 3
    if result.failed_rows:
        return 4
    return 0 if result.gate_passed else 5


def cmd_portfolio(args: argparse.Namespace) -> int:
    """组合级研究：多持仓权重聚合 + 集中度/同向/质量门槛（v15.0）。"""
    provider = LiveDataProvider(use_network=not args.offline, cache_ttl=args.cache_ttl)
    try:
        holdings_spec = holdings_from_file(args.file) if args.file else args.symbols
        result = PortfolioResearcher(hub=ResearchHub(provider=provider),
                                     max_workers=args.workers).run(
            holdings_spec, min_quality=args.min_quality,
            question=args.question, asset_type=args.asset_type or None,
            market=args.market or None, history_days=args.days,
            include_news=not args.no_news, include_flow=not args.no_flow,
            include_fundamentals=not args.no_fundamentals,
        )
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 2
    written: List[str] = []
    payload = result.to_dict()
    has_insufficient = any(r.status == "insufficient" for r in result.rows)
    has_error = any(r.status == "error" for r in result.rows)
    payload["status"] = (
        ("insufficient" if (has_insufficient and not has_error) else "error")
        if not result.ok_rows
        else "partial" if result.failed_rows
        else "ok" if result.gate_passed else "quality_gate_failed")
    payload["quality_gate"] = {"min_quality": args.min_quality or "any",
                               "passed": result.gate_passed}
    if args.format == "both" and not args.out:
        print(_json({"status": payload["status"], "markdown": result.to_markdown(),
                     "data": payload, "disclaimer": DISCLAIMER}))
        if not result.ok_rows:
            return 3
        if result.failed_rows:
            return 4
        return 0 if result.gate_passed else 5
    try:
        if args.format in ("markdown", "both"):
            out = str(Path(args.out).with_suffix("")) + ".md" if args.out and args.format == "both" else args.out
            path = _write_text(result.to_markdown(), out, ".md")
            if path:
                written.append(path)
        if args.format in ("json", "both"):
            out = str(Path(args.out).with_suffix("")) + ".json" if args.out and args.format == "both" else args.out
            path = _write_text(_json(payload), out, ".json")
            if path:
                written.append(path)
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 6

    if written:
        print(_json({"status": payload["status"],
                     "summary": result.summary, "written": written,
                     "disclaimer": DISCLAIMER}))
    if not result.ok_rows:
        return 3
    if result.failed_rows:
        return 4
    return 0 if result.gate_passed else 5


def cmd_diff(args: argparse.Namespace) -> int:
    """对比两份已保存的 JSON 简报。"""
    try:
        diff = compare_report_files(args.old, args.new)
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 2
    if args.format == "json":
        payload = {"status": "ok", "material": diff.material}
        payload.update(diff.to_dict())
        text = _json(payload)
    else:
        text = diff.to_markdown()
    try:
        written = _write_text(text, args.out, ".json" if args.format == "json" else ".md")
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 6
    if written:
        print(_json({"status": "ok", "material": diff.material,
                     "verdict": diff.verdict, "written": [written],
                     "disclaimer": DISCLAIMER}))
    if args.fail_on_material and diff.material:
        return 4
    return 0


def cmd_live(args: argparse.Namespace) -> int:
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    if not symbols:
        print(_json({"status": "error", "error": "至少提供一个标的"}))
        return 2
    provider = LiveDataProvider(use_network=True, cache_ttl=args.cache_ttl)
    hub = ResearchHub(provider=provider)
    snapshots = hub.refresh_quotes(symbols, interval=args.interval, iterations=args.iterations)
    print(_json({"status": "ok", "data": snapshots, "disclaimer": DISCLAIMER}))
    return 0


def _write_outputs(report: ResearchReport, args: argparse.Namespace) -> List[str]:
    """按 --format 落盘；文本格式在省略 --out 时直接打到 stdout。

    二进制格式必须有 --out：默认名落到当前目录会让用户在没要求的地方收到文件。
    """
    formats = ["markdown", "json"] if args.format == "both" else [args.format]
    written: List[str] = []
    for fmt in formats:
        if fmt in _BINARY_FORMATS and not args.out:
            raise ValueError("导出 %s 需要 --out 指定输出路径" % fmt)
        if not args.out:
            print(_render(report, fmt))
            continue
        result = research_export.export(report, fmt, args.out, args.engine)
        if not result.get("success"):
            raise ValueError("%s 导出失败：%s" % (fmt, result.get("error")))
        written.append(result["path"])
    return written


def cmd_analyze(args: argparse.Namespace) -> int:
    tracker = None
    behavior = None
    if args.track:
        from stock_researcher.evolution_prediction_tracker import PredictionTracker
        tracker = PredictionTracker()
    if args.client_id:
        from stock_researcher.advisor import UserBehaviorTracker
        behavior = UserBehaviorTracker()
    hub = ResearchHub(
        provider=LiveDataProvider(use_network=not args.offline, cache_ttl=args.cache_ttl,
                                  validate_quotes=not args.no_validate_sources,
                                  validate_history=args.validate_history,
                                  time_budget=args.time_budget),
        tracker=tracker, behavior_analytics=behavior,
    )
    contracts = [x.strip() for x in (args.contracts or "").split(",") if x.strip()] or None
    try:
        report = hub.analyze(
            args.symbol, question=args.question, asset_type=args.asset_type or None,
            market=args.market or None, history_days=args.days,
            include_news=not args.no_news, include_flow=not args.no_flow,
            include_fundamentals=not args.no_fundamentals,
            futures_contracts=contracts, spot_price=args.spot,
            regime=args.regime, track=args.track, client_id=args.client_id,
        )
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 3
    gate_ok = meets_quality(report.data_quality.status, args.min_quality)
    insufficient = report.data_quality.status == "insufficient"
    gate = {"min_quality": args.min_quality or "any", "passed": gate_ok and not insufficient}
    rc = 5 if (insufficient or not gate_ok) else 0
    out_status = "ok" if rc == 0 else ("insufficient" if insufficient and not args.min_quality else "quality_gate_failed")
    if args.format == "both" and not args.out:
        # 单 JSON 信封输出，避免 Markdown/JSON/摘要三段拼接导致 stdout 无法解析
        print(_json({
            "status": out_status, "run_id": report.run_id,
            "data_quality": report.data_quality.to_dict(),
            "quality_gate": gate,
            "markdown": _render(report, "markdown"),
            "report": report.to_dict(),
            "disclaimer": DISCLAIMER,
        }))
        return rc
    try:
        written = _write_outputs(report, args)
    except Exception as exc:
        print(_json({"status": "error", "run_id": report.run_id,
                     "error": str(exc)[:300]}))
        return 6
    if written:
        print(_json({"status": out_status, "run_id": report.run_id,
                     "data_quality": report.data_quality.to_dict(),
                     "quality_gate": gate,
                     "written": written, "disclaimer": DISCLAIMER}))
    return rc

def cmd_file(args: argparse.Namespace) -> int:
    try:
        mapping = json.loads(args.mapping) if args.mapping else None
        benchmark = None
        if args.benchmark:
            bench_dataset = DatasetLoader.load(args.benchmark)
            benchmark = DatasetLoader.to_price_series(
                bench_dataset, symbol=args.benchmark_symbol or "BENCHMARK",
                asset_type="index", mapping=None)
        report = ResearchHub().analyze_dataset(
            args.path, symbol=args.symbol or "", asset_type=args.asset_type or "",
            mapping=mapping, question=args.question, benchmark=benchmark)
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 2
    min_q = getattr(args, "min_quality", "") or ""
    gate_ok = meets_quality(report.data_quality.status, min_q)
    insufficient = report.data_quality.status == "insufficient"
    gate = {"min_quality": min_q or "any", "passed": gate_ok and not insufficient}
    rc = 5 if (insufficient or not gate_ok) else 0
    out_status = "ok" if rc == 0 else "quality_gate_failed"
    if args.format == "both" and not args.out:
        print(_json({
            "status": out_status, "run_id": report.run_id,
            "data_quality": report.data_quality.to_dict(),
            "quality_gate": gate,
            "markdown": _render(report, "markdown"),
            "report": report.to_dict(),
            "disclaimer": DISCLAIMER,
        }))
        return rc
    try:
        written = _write_outputs(report, args)
    except Exception as exc:
        print(_json({"status": "error", "run_id": report.run_id,
                     "error": str(exc)[:300]}))
        return 6
    if written:
        print(_json({"status": out_status, "run_id": report.run_id,
                     "data_quality": report.data_quality.to_dict(),
                     "quality_gate": gate,
                     "written": written, "disclaimer": DISCLAIMER}))
    return rc


def cmd_cases(args: argparse.Namespace) -> int:
    """用本地历史案例库预测当前价格序列，并输出样本外验证与相似案例。"""
    try:
        library = CaseLibrary.load(args.library)
        dataset = DatasetLoader.load(args.path)
        market, clean, inferred = infer_market(args.symbol or Path(dataset.name).stem)
        asset_type = args.asset_type or inferred
        case_mapping = json.loads(args.mapping) if getattr(args, "mapping", "") else None
        series = DatasetLoader.to_price_series(dataset, args.symbol or clean,
                                               asset_type=asset_type, market=market,
                                               mapping=case_mapping)
        forecasts = CaseBasedForecastEngine(case_library=library).forecast_multi(
            series.closes, dates=series.dates, symbol=args.symbol or clean,
            asset_type=asset_type, regime=args.regime, volumes=series.volumes,
        )
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 2
    payload = {
        "status": "ok", "symbol": args.symbol or clean, "regime": args.regime,
        "case_count": len(library), "forecasts": [f.to_dict() for f in forecasts],
        "forecast_conventions": {
            "time_basis": "trading_days",
            "interval_level": 0.90,
            "confidence_definition": "置信度由样本量、有效样本量、样本外技能、稳定性与区间宽度合成，不等于上涨概率",
        },
        "disclaimer": DISCLAIMER,
    }
    if args.format == "json":
        text = _json(payload)
        suffix = ".json"
    else:
        lines = [f"# {payload['symbol']} 历史案例预测", "",
                 f"- 案例库：{args.library}（{len(library)} 个案例）",
                 f"- 体制：{args.regime}", "",
                 "| 周期 | 时间范围 | 方向 | 上涨/震荡/下跌 | 中位收益 | 90%区间 | 置信度 | 样本外技能 | 稳定性 |",
                 "|---|---|---|---:|---:|---|---:|---:|---:|"]
        for f in forecasts:
            if f.abstain:
                lines.append(f"| {f.horizon} | {f.time_range} | 弃权 | — | — | — | {f.confidence:.0%} | — | — |")
            else:
                q05, q95 = f.quantiles.get("p05", 0), f.quantiles.get("p95", 0)
                skill = f"{f.skill_score:+.3f}" if f.skill_score is not None else "—"
                lines.append(f"| {f.horizon} | {f.time_range} | {f.direction} | "
                             f"{f.probability_up:.0%}/{f.probability_flat:.0%}/{f.probability_down:.0%} | "
                             f"{f.median_return_pct:+.2f}% | [{q05:+.2f}%, {q95:+.2f}%] | "
                             f"{f.confidence:.0%} | {skill} | {f.stability_score or 0:.2f} |")
        lines.extend(["", "## 置信度说明", ""])
        for f in forecasts:
            lines.append(f"- {f.horizon}：{f.confidence_explanation}")
        lines.extend(["", "## 条件化复核计划", ""])
        for plan in payload["forecasts"]:
            p = plan.get("playbook") or {}
            if p:
                lines.append(f"- {p.get('horizon')}：{p.get('confirmation') or p.get('action')}；"
                             f"{p.get('invalidation', '')}")
        lines.extend(["", f"> {DISCLAIMER}"])
        text = "\n".join(lines)
        suffix = ".md"
    try:
        written = _write_text(text, args.out, suffix)
    except Exception as exc:
        print(_json({"status": "error", "error": str(exc)[:300]}))
        return 6
    if written:
        print(_json({"status": "ok", "written": [written], "case_count": len(library)}))
    return 0


def _load_share_payload(path: str) -> Dict[str, Any]:
    if not str(path or "").strip():
        raise ShareValidationError("该操作需要 --report 指定研究简报 JSON")
    try:
        payload = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except OSError as exc:
        raise ShareValidationError(f"读取研究简报失败：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise ShareValidationError(f"研究简报不是有效 JSON：{exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ShareValidationError("研究简报 JSON 顶层必须是对象")
    return payload


def cmd_share(args: argparse.Namespace) -> int:
    """分享发布与管理；权限为本地声明式身份，不替代真实认证。"""
    store = ShareStore(args.store or default_share_store())
    actor = args.actor or default_actor_id()
    try:
        if args.action in ("publish", "create", "update"):
            payload = _load_share_payload(args.report)
            if args.title:
                payload["title"] = args.title
            if args.action == "publish":
                record = store.create(payload, actor_id=actor, visibility=args.visibility or "private")
                record = store.publish(record["share_id"], actor_id=actor)
            elif args.action == "create":
                if not args.share_id:
                    raise ShareValidationError("create 不需要 share_id")
                record = store.create(payload, actor_id=actor, visibility=args.visibility or "private")
            else:
                if not args.share_id:
                    raise ShareValidationError("update 需要 share_id")
                record = store.update(args.share_id, payload, actor_id=actor,
                                      expected_version=args.expected_version)
        elif args.action == "get":
            if not args.share_id:
                raise ShareValidationError("get 需要 share_id")
            record = store.get(args.share_id, actor_id=actor, version=args.version)
            if args.format == "markdown":
                print(share_to_markdown(record))
                return 0
        elif args.action == "list":
            record = {"status": "ok", "shares": store.list(
                actor_id=actor, visibility=args.visibility, limit=args.limit)}
        elif args.action == "withdraw":
            if not args.share_id:
                raise ShareValidationError("withdraw 需要 share_id")
            record = store.withdraw(args.share_id, actor_id=actor,
                                    expected_version=args.expected_version)
        elif args.action == "visibility":
            if not args.share_id or not args.visibility:
                raise ShareValidationError("visibility 需要 share_id 和 --visibility")
            record = store.set_visibility(args.share_id, args.visibility, actor_id=actor,
                                          expected_version=args.expected_version)
        elif args.action == "grant":
            if not args.share_id or not args.user or not args.role:
                raise ShareValidationError("grant 需要 share_id、--user 和 --role")
            record = store.grant(args.share_id, args.user, args.role, actor_id=actor,
                                 expected_version=args.expected_version)
        elif args.action == "revoke":
            if not args.share_id or not args.user:
                raise ShareValidationError("revoke 需要 share_id 和 --user")
            record = store.revoke(args.share_id, args.user, actor_id=actor,
                                  expected_version=args.expected_version)
        elif args.action == "delete":
            if not args.share_id:
                raise ShareValidationError("delete 需要 share_id")
            record = store.delete(args.share_id, actor_id=actor,
                                  expected_version=args.expected_version)
        elif args.action == "audit":
            record = {"status": "ok", "events": store.audit(
                args.share_id or "", actor_id=actor, limit=args.limit)}
        else:
            raise ShareValidationError(f"不支持的分享操作：{args.action}")
        print(_json(record))
        return 0
    except ShareConflictError as exc:
        print(_json({"status": "error", "code": exc.code, "error": str(exc)}))
        return 8
    except SharePermissionError as exc:
        print(_json({"status": "error", "code": exc.code, "error": str(exc)}))
        return 7
    except ShareNotFoundError as exc:
        print(_json({"status": "error", "code": exc.code, "error": str(exc)}))
        return 3
    except ShareValidationError as exc:
        print(_json({"status": "error", "code": exc.code, "error": str(exc)}))
        return 2
    except ShareError as exc:
        print(_json({"status": "error", "code": exc.code, "error": str(exc)}))
        return 6


def build_parser() -> argparse.ArgumentParser:
    from stock_researcher.constants import VERSION
    tag = "v" + ".".join(VERSION.split(".")[:2])
    parser = argparse.ArgumentParser(
        description=f"stock-researcher {tag} Research Intelligence Hub")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="离线能力自检")
    doctor.add_argument("--offline", action="store_true", default=True,
                        help="离线自检（默认即离线，仅检查本地依赖与引擎，不访问网络）")
    doctor.set_defaults(func=cmd_doctor)

    live = sub.add_parser("live", help="有界实时刷新")
    live.add_argument("--symbols", required=True, help="逗号分隔，如 600519,AU2502,110022")
    live.add_argument("--iterations", type=int, default=1)
    live.add_argument("--interval", type=float, default=0.0)
    live.add_argument("--cache-ttl", type=float, default=15.0)
    live.set_defaults(func=cmd_live)

    analyze = sub.add_parser("analyze", help="在线获取并生成研究简报")
    analyze.add_argument("--symbol", required=True)
    analyze.add_argument("--question", default="")
    analyze.add_argument("--asset-type", default="", choices=["", "stock", "fund", "etf", "index", "futures"])
    analyze.add_argument("--market", default="", choices=["", "cn", "hk", "us", "global"])
    analyze.add_argument("--days", type=int, default=250)
    analyze.add_argument("--contracts", default="", help="期货期限结构合约，逗号分隔")
    analyze.add_argument("--spot", type=float, default=None)
    analyze.add_argument("--no-news", action="store_true")
    analyze.add_argument("--no-flow", action="store_true")
    analyze.add_argument("--no-fundamentals", action="store_true")
    analyze.add_argument("--offline", action="store_true", help="不请求网络（通常只用于验证输入）")
    analyze.add_argument("--cache-ttl", type=float, default=15.0)
    analyze.add_argument("--regime", default="unknown", help="市场体制：unknown/bull/bear/range")
    analyze.add_argument("--track", action="store_true", help="将未弃权预测写入本地跟踪账本")
    analyze.add_argument("--client-id", default="", help="记录用户行为事件的安全客户标识")
    analyze.add_argument("--no-validate-sources", action="store_true", help="关闭行情多源交叉验证")
    analyze.add_argument("--validate-history", action="store_true", help="拉取第二历史源并按日期验证")
    analyze.add_argument("--time-budget", type=float, default=45.0, help="单次数据采集总预算（秒）")
    analyze.add_argument("--min-quality", default="", choices=[""] + list(GATE_CHOICES),
                         help="数据质量门槛；未达标时退出码为 5")
    analyze.add_argument("--format", choices=_FORMAT_CHOICES, default="markdown")
    analyze.add_argument("--out", default="", help="输出路径；both 时生成 .md/.json")
    analyze.add_argument("--engine", default="auto",
                        help="docx/pptx/pdf 渲染引擎：auto、stdlib 或 python-docx/python-pptx/reportlab")
    analyze.set_defaults(func=cmd_analyze)

    cases = sub.add_parser("cases", help="用本地历史案例库预测并输出样本外验证")
    cases.add_argument("--library", required=True, help="案例库 JSON（cases 数组）")
    cases.add_argument("--path", required=True, help="当前标的历史 CSV/JSON/XLSX")
    cases.add_argument("--symbol", default="")
    cases.add_argument("--asset-type", default="", choices=["", "stock", "fund", "index", "futures"])
    cases.add_argument("--regime", default="unknown", help="市场体制：unknown/bull/bear/range")
    cases.add_argument("--mapping", default="",
                       help='JSON 字段映射，如 {"close":"收盘价"}；与自动识别字段合并')
    cases.add_argument("--format", choices=["markdown", "json"], default="json")
    cases.add_argument("--out", default="")
    cases.set_defaults(func=cmd_cases)

    file_cmd = sub.add_parser("file", help="分析 CSV/JSON/XLSX/PDF/文本数据集")
    file_cmd.add_argument("--path", required=True)
    file_cmd.add_argument("--symbol", default="")
    file_cmd.add_argument("--asset-type", default="", choices=["", "stock", "fund", "etf", "index", "futures"])
    file_cmd.add_argument("--mapping", default="", help='JSON 字段映射，如 {"close":"收盘价"}')
    file_cmd.add_argument("--benchmark", default="")
    file_cmd.add_argument("--benchmark-symbol", default="")
    file_cmd.add_argument("--question", default="")
    file_cmd.add_argument("--format", choices=_FORMAT_CHOICES, default="json")
    file_cmd.add_argument("--out", default="")
    file_cmd.add_argument("--engine", default="auto")
    file_cmd.add_argument("--min-quality", default="", choices=[""] + list(GATE_CHOICES),
                          help="数据质量门槛；未达标或数据不足（insufficient）退出码为 5")
    file_cmd.set_defaults(func=cmd_file)

    batch = sub.add_parser("batch", help="多标的批量研究，输出对比表")
    batch.add_argument("--symbols", required=True,
                       help="逗号/空格/分号分隔，如 600519,hk:00700,AAPL")
    batch.add_argument("--question", default="")
    batch.add_argument("--asset-type", default="", choices=["", "stock", "fund", "etf", "index", "futures"])
    batch.add_argument("--market", default="", choices=["", "cn", "hk", "us", "global"])
    batch.add_argument("--days", type=int, default=250)
    batch.add_argument("--min-quality", default="", choices=[""] + list(GATE_CHOICES))
    batch.add_argument("--workers", type=int, default=3, help="并行度（1-8）")
    batch.add_argument("--no-news", action="store_true")
    batch.add_argument("--no-flow", action="store_true")
    batch.add_argument("--no-fundamentals", action="store_true")
    batch.add_argument("--offline", action="store_true")
    batch.add_argument("--cache-ttl", type=float, default=15.0)
    batch.add_argument("--format", choices=["markdown", "json", "both"], default="markdown")
    batch.add_argument("--out", default="", help="输出路径；both 时生成 .md/.json")
    batch.set_defaults(func=cmd_batch)

    portfolio = sub.add_parser("portfolio", help="组合级研究：多持仓权重聚合 + 集中度/质量门槛 (v15.0)")
    portfolio.add_argument("--symbols", default="",
                           help="持仓+权重，如 600519:0.5,hk:00700:0.3；或纯代码 hk:00700,600519（全部省略权重=均分，不可只给部分权重）")
    portfolio.add_argument("--question", default="")
    portfolio.add_argument("--file", default="",
                           help="持仓 CSV（表头 code,weight[,name]）；与 --symbols 二选一")
    portfolio.add_argument("--asset-type", default="", choices=["", "stock", "fund", "etf", "index", "futures"])
    portfolio.add_argument("--market", default="", choices=["", "cn", "hk", "us", "global"])
    portfolio.add_argument("--days", type=int, default=250)
    portfolio.add_argument("--min-quality", default="", choices=[""] + list(GATE_CHOICES))
    portfolio.add_argument("--workers", type=int, default=3, help="并行度（1-8）")
    portfolio.add_argument("--no-news", action="store_true")
    portfolio.add_argument("--no-flow", action="store_true")
    portfolio.add_argument("--no-fundamentals", action="store_true")
    portfolio.add_argument("--offline", action="store_true")
    portfolio.add_argument("--cache-ttl", type=float, default=15.0)
    portfolio.add_argument("--format", choices=["markdown", "json", "both"], default="markdown")
    portfolio.add_argument("--out", default="", help="输出路径；both 时生成 .md/.json")
    portfolio.set_defaults(func=cmd_portfolio)


    diff_cmd = sub.add_parser("diff", help="对比两份已保存的 JSON 简报")
    diff_cmd.add_argument("--old", required=True, help="旧简报 .json")
    diff_cmd.add_argument("--new", required=True, help="新简报 .json")
    diff_cmd.add_argument("--format", choices=["markdown", "json"], default="markdown")
    diff_cmd.add_argument("--out", default="", help="输出路径；省略时打到 stdout")
    diff_cmd.add_argument("--fail-on-material", action="store_true",
                          help="结论发生实质性变化时返回退出码 4")
    diff_cmd.set_defaults(func=cmd_diff)

    fmt = sub.add_parser("formats", help="导出能力自检：哪些格式在当前环境能出")
    fmt.set_defaults(func=cmd_formats)

    exp = sub.add_parser("export", help="把已保存的 JSON 简报转成其他格式")
    exp.add_argument("--path", required=True, help="analyze --format json 产出的 .json 文件")
    exp.add_argument("--format", required=True, choices=[c for c in _FORMAT_CHOICES if c != "both"])
    exp.add_argument("--out", default="", help="输出路径；省略时用默认文件名落在当前目录")
    exp.add_argument("--engine", default="auto")
    exp.set_defaults(func=cmd_export)

    evolve = sub.add_parser("evolve", help="预测进化例行：结算跟踪→命中率→融合权重建议 (v17.1)")
    evolve.add_argument("--mode", default="propose", choices=["propose", "apply"],
                        help="propose 只建议不改权重；apply 经用户确认后写入 weights.json")
    evolve.set_defaults(func=cmd_evolve)

    share = sub.add_parser("share", help="分享发布与管理（本地基础权限）")
    share.add_argument("action", choices=["publish", "create", "get", "list", "update",
                                         "withdraw", "visibility", "grant", "revoke",
                                         "delete", "audit"])
    share.add_argument("share_id", nargs="?", default="")
    share.add_argument("--report", default="", help="研究简报 JSON 路径（publish/create/update 必填）")
    share.add_argument("--title", default="", help="分享标题")
    share.add_argument("--visibility", default="", choices=["", "private", "unlisted", "public"])
    share.add_argument("--actor", default="", help="本地声明式身份；默认取环境变量或 local-user")
    share.add_argument("--user", default="", help="授权/撤销的用户标识")
    share.add_argument("--role", default="", choices=["", "editor", "viewer"])
    share.add_argument("--expected-version", type=int, default=None, help="乐观锁版本号")
    share.add_argument("--version", type=int, default=None, help="读取历史版本（仅 owner/editor）")
    share.add_argument("--store", default="", help="分享库 JSON 路径；默认 ~/.stock-researcher/shares.json")
    share.add_argument("--format", choices=["json", "markdown"], default="json", help="get 的输出格式")
    share.add_argument("--limit", type=int, default=100, help="list/audit 返回条数")
    share.set_defaults(func=cmd_share)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
