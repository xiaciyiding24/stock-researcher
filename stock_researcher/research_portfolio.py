# -*- coding: utf-8 -*-
"""v15.0 portfolio-level research: weight-aware aggregation of per-symbol briefs.

Consumes only ResearchHub single-symbol briefs (same source as research_batch),
adds no data source:
- parse_holdings("600519:0.5,hk:00700:0.3,AAPL:0.1") -> [Holding]
- PortfolioResearcher(hub).run(holdings, min_quality=...) -> PortfolioResult
- Aggregation: weighted score / weighted direction mix / HHI / top weights /
  quality gate / risk list
- to_dict / to_json / to_markdown / build_document (Word/PPT/PDF export ready)
Stdlib-only; tests can inject a stub Hub and run offline.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence

from stock_researcher.research_contracts import DISCLAIMER, now_iso, safe_float
from stock_researcher.research_batch import (
    GATE_CHOICES, MAX_BATCH_SYMBOLS, meets_quality,
)
from stock_researcher.report_ir import (
    ReportDocument, Section, Paragraph, Bullets, Table, Callout,
)

_SPLIT = re.compile(r"[,，;；\s]+")
_DIRECTION_CN = {"bullish": "偏多", "bearish": "偏空", "neutral": "中性"}
MAX_PORTFOLIO_HOLDINGS = MAX_BATCH_SYMBOLS
# LOOP_MOVED_BELOW


@dataclass
class Holding:
    """One holding: code + optional weight (0 = unspecified, split equally)."""
    code: str
    weight: float = 0.0


def parse_holdings(spec: Any) -> List[Holding]:
    """Parse "600519:0.5, hk:00700:0.3, AAPL" / list / dict into holdings.

    Weight is taken after the LAST colon via rsplit; codes that themselves
    contain colons ("hk:00700") survive. Dedup keeps first occurrence.
    """
    if spec is None:
        return []
    if isinstance(spec, dict):
        items = [f"{k}:{v}" for k, v in spec.items()]
    elif isinstance(spec, str):
        items = _SPLIT.split(spec)
    elif isinstance(spec, (list, tuple, set)):
        items = [str(x) for x in spec]
    else:
        items = [str(spec)]
    out: List[Holding] = []
    seen: set = set()
    for token in items:
        text = str(token).strip()
        if not text:
            continue
        if ":" in text:
            code, _, tail = text.rpartition(":")
            weight = safe_float(tail, None)
            if weight is not None and weight >= 0:
                keep_code = code.strip()
            else:
                keep_code = text
                weight = 0.0
        else:
            keep_code = text
            weight = 0.0
        if not keep_code:
            continue
        key = keep_code.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(Holding(code=keep_code, weight=weight))
    return out
# CHUNK_END_2


@dataclass
class PortfolioRow:
    """Per-holding row: brief fields + portfolio weight."""
    code: str
    weight: float = 0.0
    status: str = "ok"
    name: str = ""
    asset_type: str = ""
    price: Optional[float] = None
    score: Optional[float] = None
    direction: str = ""
    confidence: Optional[float] = None
    quality_status: str = ""
    quality_score: Optional[float] = None
    evidence_count: int = 0
    run_id: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
# CHUNK_END_3


def _weighted_mix(rows: Sequence[PortfolioRow], weights: Dict[str, float]) -> Dict[str, Any]:
    """Weight-normalized aggregation over ok rows; failed rows are excluded and noted."""
    ok = [r for r in rows if r.ok]
    total_in = sum(weights.get(r.code, 0.0) for r in ok)
    failed = [r for r in rows if not r.ok]
    notes: List[str] = []
    if failed:
        names = ", ".join(f"{r.code}({r.error[:40]})" for r in failed[:3])
        notes.append("failed holdings excluded from aggregation: " + names)
    if total_in <= 0:
        n = max(1, len(ok))
        notes.append("no usable weights -> equal split over ok holdings")
        eff = {r.code: 1.0 / n for r in ok}
    elif abs(total_in - 1.0) > 1e-6:
        notes.append("weights normalized to 1.0 over ok holdings (input sum %.4f)" % total_in)
        eff = {r.code: weights.get(r.code, 0.0) / total_in for r in ok}
    else:
        eff = {r.code: weights.get(r.code, 0.0) for r in ok}
    return {"ok": ok, "eff": eff, "notes": notes}
# CHUNK_END_4


def _summarize_portfolio(rows: Sequence[PortfolioRow],
                         weights: Dict[str, float],
                         min_quality: str = "") -> Dict[str, Any]:
    """Weight-aware summary: score/direction mix/HHI/top weights/risks/gate."""
    mix = _weighted_mix(rows, weights)
    ok, eff = mix["ok"], mix["eff"]
    scored = [r for r in ok if r.score is not None]
    total = sum(eff.values()) or 1.0
    # weighted score & confidence
    w_score = None
    if scored:
        w_score = sum((r.score or 0.0) * eff.get(r.code, 0.0) for r in scored) / total
    confs = [(r.confidence or 0.0) * eff.get(r.code, 0.0) for r in ok]
    w_conf = sum(confs) / total if ok else None
    # weighted direction mix (on normalized effective weights)
    dir_mix = {"bullish": 0.0, "neutral": 0.0, "bearish": 0.0}
    for r in ok:
        if r.direction in dir_mix:
            dir_mix[r.direction] += eff.get(r.code, 0.0)
    # concentration
    hhi = sum((eff.get(r.code, 0.0) ** 2) for r in ok)
    sorted_w = sorted(eff.values(), reverse=True)
    top1 = sorted_w[0] if sorted_w else 0.0
    top3 = sum(sorted_w[:3]) if sorted_w else 0.0
    # quality gate
    gate_failed = [r.code for r in ok
                   if min_quality and not meets_quality(r.quality_status, min_quality)]
    # risks (honest, mechanical)
    risks: List[str] = []
    CN = _DIRECTION_CN
    if ok and w_score is not None and abs(w_score) < 10:
        risks.append("portfolio-level signal weak: |weighted score| < 10")
    if top1 >= 0.5:
        risks.append("single holding >= 50%% weight (top1=%.0f%%)" % (top1 * 100))
    if hhi >= 0.25:
        risks.append("concentration high: HHI=%.2f (>=4 equal names)" % hhi)
    if len(ok) >= 3 and all(r.direction == "bullish" for r in ok):
        risks.append("all holdings bullish - portfolio lacks diversification value")
    if len(ok) >= 3 and all(r.direction == "bearish" for r in ok):
        risks.append("all holdings bearish - portfolio lacks diversification value")
    if gate_failed:
        risks.append("quality gate not met: " + ", ".join(gate_failed))
    if mix["notes"]:
        risks.extend(mix["notes"])
    return {
        "total": len(rows), "ok": len(ok), "failed": len(rows) - len(ok),
        "weighted_score": round(w_score, 1) if w_score is not None else None,
        "weighted_confidence": round(w_conf, 4) if w_conf is not None else None,
        "direction_mix": {k: round(v, 4) for k, v in dir_mix.items()},
        "hhi": round(hhi, 4), "top1_weight": round(top1, 4),
        "top3_weight": round(top3, 4), "min_quality": min_quality or "any",
        "gate_passed": not gate_failed,
        "gate_failed": gate_failed, "risks": risks,
    }
# CHUNK_END_5


@dataclass
class PortfolioResult:
    """Portfolio research result: rows + weight map + summary."""
    rows: List[PortfolioRow]
    weights: Dict[str, float] = field(default_factory=dict)
    generated_at: str = field(default_factory=now_iso)
    min_quality: str = ""
    summary: Dict[str, Any] = field(default_factory=dict)
    disclaimer: str = DISCLAIMER

    @property
    def ok_rows(self) -> List[PortfolioRow]:
        return [r for r in self.rows if r.ok]

    @property
    def failed_rows(self) -> List[PortfolioRow]:
        return [r for r in self.rows if not r.ok]

    @property
    def gate_passed(self) -> bool:
        return all(meets_quality(r.quality_status, self.min_quality)
                   for r in self.ok_rows)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "generated_at": self.generated_at, "min_quality": self.min_quality or "any",
            "summary": dict(self.summary), "weights": dict(self.weights),
            "rows": [r.to_dict() for r in self.rows],
            "disclaimer": self.disclaimer,
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False,
                          indent=indent, default=str)
# CHUNK_END_6

    def to_markdown(self) -> str:
        s = self.summary or {}
        lines: List[str] = ["# 组合研究简报", ""]
        lines.append(f"- 生成时间：{self.generated_at}")
        lines.append(f"- 持仓数：{len(self.rows)}（成功 {s.get('ok', 0)} / 失败 {s.get('failed', 0)}）")
        ws = s.get("weighted_score")
        if ws is not None:
            wc = s.get("weighted_confidence")
            wc_text = f"{wc:.0%}" if wc is not None else "—"
            lines.append(f"- 组合加权评分：{ws:+.1f}/100｜加权置信度：{wc_text}")
        dm = s.get("direction_mix") or {}
        if dm:
            lines.append("- 加权方向分布：偏多 {:.0%} / 中性 {:.0%} / 偏空 {:.0%}".format(
                dm.get("bullish", 0), dm.get("neutral", 0), dm.get("bearish", 0)))
        gate_text = "未设置" if not self.min_quality else self.min_quality
        gate_state = "通过" if (s.get("gate_passed") or self.gate_passed) else "未通过"
        lines.append(f"- 数据质量门槛：{gate_text}（{gate_state}）")
        lines.append("")
        lines.append("## 持仓对比表")
        lines.append("| # | 标的 | 权重 | 名称 | 评分 | 方向 | 置信度 | 数据状态 | 状态 |")
        lines.append("|---|---|---:|---|---:|---|---:|---|---|")
        for idx, r in enumerate(self.rows, 1):
            if not r.ok:
                lines.append(f"| {idx} | {r.code} | {r.weight or '—'} | — | — | — | — | — | 失败 |")
                continue
            score = f"{r.score:+.1f}" if r.score is not None else "—"
            conf = f"{r.confidence:.0%}" if r.confidence is not None else "—"
            direction = _DIRECTION_CN.get(r.direction, r.direction or "—")
            quality = r.quality_status or "—"
            if self.min_quality and not meets_quality(r.quality_status, self.min_quality):
                quality += "⚠"
            lines.append(
                f"| {idx} | {r.code} | {r.weight:.0%} | {r.name or '—'} | {score} | "
                f"{direction} | {conf} | {quality} | 成功 |")
        lines.append("")
        lines.append("## 组合汇总")
        lines.append(f"- 集中度：HHI={s.get('hhi')}，Top1 权重 {s.get('top1_weight'):.0%}，"
                     f"Top3 权重 {s.get('top3_weight'):.0%}")
        risks = s.get("risks") or []
        if risks:
            lines.append("- 风险提示：")
            for risk in risks:
                lines.append(f"  - {risk}")
        if s.get("gate_failed"):
            lines.append("- 未达质量门槛：" + "、".join(s["gate_failed"]))
        lines.append("")
        if self.failed_rows:
            lines.append("## 失败项")
            for r in self.failed_rows:
                lines.append(f"- {r.code}：{r.error or '未知错误'}")
            lines.append("")
        lines.append("---")
        lines.append("## 免责声明")
        lines.append(f"> {self.disclaimer}")
        return "\n".join(lines)
# CHUNK_END_8

    def build_document(self) -> ReportDocument:
        """IR 文档：与单标的简报同一棵格式中立树，可走 Word/PPT/PDF 导出。"""
        s = self.summary or {}
        ok = self.ok_rows
        dm = s.get("direction_mix") or {}
        meta = [
            ("生成时间", self.generated_at),
            ("持仓数", "{}（成功 {} / 失败 {}）".format(
                len(self.rows), s.get("ok", 0), s.get("failed", 0))),
            ("加权评分", "{:+.1f}/100".format(s.get("weighted_score") or 0.0)
             if s.get("weighted_score") is not None else "—"),
            ("方向分布", "偏多 {:.0%} / 中性 {:.0%} / 偏空 {:.0%}".format(
                dm.get("bullish", 0), dm.get("neutral", 0), dm.get("bearish", 0))),
            ("集中度", "HHI={}，Top1 {:.0%}，Top3 {:.0%}".format(
                s.get("hhi"), s.get("top1_weight") or 0, s.get("top3_weight") or 0)),
            ("质量门槛", "{}（{}）".format(
                self.min_quality or "未设置",
                "通过" if (s.get("gate_passed") or self.gate_passed) else "未通过")),
        ]
        doc = ReportDocument(title="组合研究简报",
                             subtitle="Portfolio Research Brief (v15.0)",
                             meta=meta, disclaimer=self.disclaimer)
        header = ["标的", "权重", "名称", "评分", "方向", "置信度", "数据状态"]
        rows_out: List[List[str]] = []
        for r in self.rows:
            if not r.ok:
                rows_out.append([r.code, "{:.0%}".format(r.weight or 0), "—", "—",
                                 "失败：{}".format(r.error[:30] if r.error else "—"),
                                 "—", "—"])
            else:
                rows_out.append([r.code, "{:.0%}".format(r.weight or 0), r.name or "—",
                                 "{:+.1f}".format(r.score) if r.score is not None else "—",
                                 _DIRECTION_CN.get(r.direction, r.direction or "—"),
                                 "{:.0%}".format(r.confidence) if r.confidence is not None else "—",
                                 r.quality_status or "—"])
        doc.sections.append(Section(
            title="持仓对比表",
            blocks=[Table(header=header, rows=rows_out,
                          align=["left", "right", "left", "right", "center", "right", "left"])],
        ))
        risks = s.get("risks") or []
        risk_lines = list(risks)
        if s.get("gate_failed"):
            risk_lines.append("未达质量门槛：" + "、".join(s["gate_failed"]))
        doc.sections.append(Section(
            title="组合风险",
            blocks=[Bullets(items=risk_lines or ["无机械风险标记"])],
        ))
        return doc
# CHUNK_END_9


class PortfolioResearcher:
    """Portfolio-level researcher; per-holding failures collapse to error rows."""

    def __init__(self, hub: Any = None, max_workers: int = 3) -> None:
        self.hub = hub
        if self.hub is None:
            from stock_researcher.research_hub import ResearchHub
            self.hub = ResearchHub()
        try:
            self.max_workers = max(1, min(8, int(max_workers)))
        except (TypeError, ValueError):
            self.max_workers = 3

    def run(self, holdings: Any, min_quality: str = "",
            **analyze_kwargs: Any) -> PortfolioResult:
        items = parse_holdings(holdings)
        if not items:
            raise ValueError("at least one holding required")
        if len(items) > MAX_PORTFOLIO_HOLDINGS:
            raise ValueError("at most %d holdings (got %d)"
                             % (MAX_PORTFOLIO_HOLDINGS, len(items)))
        gate = str(min_quality or "").strip().lower()
        if gate and gate not in GATE_CHOICES:
            raise ValueError("min_quality must be one of %s" % "/".join(GATE_CHOICES))
        rows: List[Optional[PortfolioRow]] = [None] * len(items)
        if len(items) == 1 or self.max_workers == 1:
            for idx, h in enumerate(items):
                rows[idx] = self._one(h, analyze_kwargs)
        else:
            with ThreadPoolExecutor(max_workers=min(self.max_workers, len(items))) as pool:
                futures = {pool.submit(self._one, h, analyze_kwargs): idx
                           for idx, h in enumerate(items)}
                for future in as_completed(futures):
                    rows[futures[future]] = future.result()
        weight_map = {h.code: h.weight for h in items}
        result = PortfolioResult(rows=[r for r in rows if r is not None],
                                 weights=weight_map, min_quality=gate)
        result.summary = _summarize_portfolio(result.rows, weight_map, gate)
        return result
# CHUNK_END_10

    def _one(self, holding: Holding, kwargs: Dict[str, Any]) -> PortfolioRow:
        code = holding.code
        weight = float(holding.weight or 0.0)
        try:
            report = self.hub.analyze(code, **kwargs)
            data = report.to_dict() if hasattr(report, "to_dict") else dict(report)
            asset = data.get("asset_analysis") or {}
            quality = data.get("data_quality") or {}
            return PortfolioRow(
                code=code, weight=weight, status="ok",
                name=str(data.get("name") or ""),
                asset_type=str(data.get("asset_type") or ""),
                price=safe_float(asset.get("price"), None),
                score=safe_float(data.get("score"), None),
                direction=str(data.get("direction") or ""),
                confidence=safe_float(data.get("confidence"), None),
                quality_status=str(quality.get("status") or ""),
                quality_score=safe_float(quality.get("score"), None),
                evidence_count=len(data.get("evidence") or []),
                run_id=str(data.get("run_id") or ""),
            )
        except Exception as exc:  # per-holding failure must not kill the batch
            message = str(exc)[:300] or type(exc).__name__
            return PortfolioRow(code=code, weight=weight, status="error", error=message)
# CHUNK_END_11


def research_portfolio_many(symbols_with_weights: Any,
                            hub: Any = None, min_quality: str = "",
                            max_workers: int = 3,
                            **analyze_kwargs: Any) -> Dict[str, Any]:
    """Convenience entry returning JSON-serializable portfolio result."""
    result = PortfolioResearcher(hub=hub, max_workers=max_workers).run(
        symbols_with_weights, min_quality=min_quality, **analyze_kwargs)
    return result.to_dict()


def holdings_from_file(path: Any) -> List[Holding]:
    """Load holdings from CSV (header: code,weight[,name]) — stdlib csv only."""
    import csv
    p = Path(str(path))
    if not p.is_file():
        raise ValueError("holdings file not found: %s" % p)
    with p.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        out: List[Holding] = []
        for row in reader:
            row = {str(k).strip().lower(): v for k, v in (row or {}).items()}
            code = str(row.get("code") or "").strip()
            if not code:
                continue
            weight = safe_float(row.get("weight"), 0.0) or 0.0
            out.append(Holding(code=code, weight=weight))
    if not out:
        raise ValueError("no usable rows in holdings file: %s" % p)
    return out
# CHUNK_END_12
