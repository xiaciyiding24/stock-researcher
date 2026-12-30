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
from pathlib import Path
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from stock_researcher.research_contracts import DISCLAIMER, now_iso, safe_float
from stock_researcher.research_batch import (
    GATE_CHOICES, MAX_BATCH_SYMBOLS, _clamp_workers, _run_indexed, meets_quality,
)
from stock_researcher.report_ir import (
    ReportDocument, Section, Bullets, Table )

_SPLIT = re.compile(r"[,，;；\s]+")
_DIRECTION_CN = {"bullish": "偏多", "bearish": "偏空", "neutral": "中性"}
_MARKET_PREFIXES = {"cn", "sh", "sz", "bj", "hk", "us", "jp", "kr", "uk",
                    "de", "fr", "au", "in", "tw", "ca", "global"}
MAX_PORTFOLIO_HOLDINGS = MAX_BATCH_SYMBOLS
# LOOP_MOVED_BELOW


@dataclass
class Holding:
    """One holding: code + optional weight (0 = unspecified, split equally)."""
    code: str
    weight: float = 0.0


def parse_holdings(spec: Any) -> List[Holding]:
    """Parse "600519:0.5, hk:00700:0.3, AAPL" / list / dict into holdings.

    Weight is taken after the LAST colon via rsplit. A single-colon token whose
    prefix is a known market ("hk:00700") is treated as a market-qualified code
    without weight, never as code="hk" weight=700. Weights must be given for all
    holdings or omitted for all. Dedup keeps first occurrence.
    """
    if spec is None:
        return []
    if isinstance(spec, dict):
        items = [f"{k}:{v}" for k, v in spec.items()]
    elif isinstance(spec, str):
        items = _SPLIT.split(spec)
    elif isinstance(spec, (list, tuple, set)):
        items = list(spec)
    else:
        items = [str(spec)]
    out: List[Holding] = []
    seen: set = set()
    for token in items:
        if isinstance(token, Holding):
            keep_code = str(token.code).strip()
            weight = float(token.weight or 0.0)
            if weight < 0:
                raise ValueError("持仓权重不能为负数：%s" % keep_code)
            key = keep_code.lower()
            if keep_code and key not in seen:
                seen.add(key)
                out.append(Holding(code=keep_code, weight=weight))
            continue
        text = str(token).strip()
        if not text:
            continue
        if ":" in text:
            code, _, tail = text.rpartition(":")
            if code.strip().lower() in _MARKET_PREFIXES and text.count(":") == 1:
                keep_code = text
                weight = 0.0
            else:
                weight = safe_float(tail, None)
                if weight is not None:
                    if weight < 0:
                        raise ValueError("持仓权重不能为负数：%s" % text)
                    keep_code = code.strip()
                elif text.count(":") >= 2:
                    raise ValueError("无法解析持仓权重（格式应为 代码:权重）：%s" % text)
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
    specified = [h for h in out if h.weight > 0]
    if specified and len(specified) < len(out):
        missing = "、".join(h.code for h in out if h.weight <= 0)
        raise ValueError("持仓权重需全部填写或全部省略（以下标的未填权重会被按 0 处理）：%s" % missing)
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
    # v17.1 加性风险输入：None/空 = 诚实 unavailable，绝不填造（铁律①）。
    returns: Optional[List[float]] = None
    industry: str = ""
    volatility_pct: Optional[float] = None
    volume_ratio: Optional[float] = None
    turnover_pct: Optional[float] = None
    avg_volume: Optional[float] = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        # 原始收益序列是计算输入；派生的相关矩阵在 summary 中，避免逐行 JSON 膨胀。
        d.pop("returns", None)
        return d
# CHUNK_END_3


def _weighted_mix(rows: Sequence[PortfolioRow], weights: Dict[str, float]) -> Dict[str, Any]:
    """Weight-normalized aggregation over ok rows; failed rows are excluded and noted."""
    ok = [r for r in rows if r.ok]
    total_in = sum(weights.get(r.code, 0.0) for r in ok)
    failed = [r for r in rows if not r.ok]
    notes: List[str] = []
    err_failed = [r for r in failed if r.status != "insufficient"]
    if err_failed:
        names = "、".join(f"{r.code}({r.error[:40]})" for r in err_failed[:3])
        notes.append("以下持仓研究失败，未纳入聚合：" + names)
    if total_in <= 0:
        n = max(1, len(ok))
        if ok:
            notes.append("无可用输入权重，成功持仓按等权归一")
        eff = {r.code: 1.0 / n for r in ok}
    elif abs(total_in - 1.0) > 1e-6:
        notes.append("权重已在成功持仓间归一化（原有效权重合计 %.4f）" % total_in)
        eff = {r.code: weights.get(r.code, 0.0) / total_in for r in ok}
    else:
        eff = {r.code: weights.get(r.code, 0.0) for r in ok}
    return {"ok": ok, "eff": eff, "notes": notes}
# CHUNK_END_4


# ---------------------------------------------------------------------------
# v17.1 组合风险深化（B9）：相关矩阵 / 行业集中度 / 波动率加权风险贡献 / 流动性。
# 纯 stdlib；输入缺失一律 unavailable，绝不填造（铁律①）；样本不足→弃权（铁律②）。
# ---------------------------------------------------------------------------
_MIN_CORR_SAMPLES = 10  # 重叠样本低于此值→该相关对弃权


def _pct_returns(closes: Sequence[Any]) -> List[float]:
    """Simple period returns from a positive close series; [] when unusable."""
    prices = [safe_float(p, None) for p in closes]
    prices = [p for p in prices if p is not None and p > 0]
    if len(prices) < 2:
        return []
    return [prices[i] / prices[i - 1] - 1.0 for i in range(1, len(prices))]


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    """Pearson correlation, pure stdlib, tail-aligned. None if variance/length insufficient."""
    n = min(len(xs), len(ys))
    if n < 2:
        return None
    xa, yb = list(xs[-n:]), list(ys[-n:])
    mx = sum(xa) / n
    my = sum(yb) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(xa, yb))
    vx = sum((a - mx) ** 2 for a in xa)
    vy = sum((b - my) ** 2 for b in yb)
    if vx <= 0 or vy <= 0:
        return None  # 零方差→弃权，不输出占位相关系数
    denom = (vx * vy) ** 0.5
    if denom <= 0:
        return None
    return cov / denom


def _risk_inputs_from_report(data: Dict[str, Any]) -> Dict[str, Any]:
    """Extract optional risk inputs from a single-symbol brief dict, honestly.

    Reads only what the brief exposes (module adds no data source). Missing
    fields stay None/empty so downstream metrics report unavailable, never 0.
    """
    asset = data.get("asset_analysis") or {}
    metrics = asset.get("metrics") or {}
    specialized = asset.get("specialized") or {}
    history = data.get("history") or {}
    # 收益序列：优先现成 returns，其次由 closes 推导；都没有→None
    returns: Optional[List[float]] = None
    raw_ret = metrics.get("returns")
    if isinstance(raw_ret, (list, tuple)):
        vals = [safe_float(x, None) for x in raw_ret]
        vals = [v for v in vals if v is not None]
        if len(vals) >= 2:
            returns = vals
    if returns is None:
        closes = (metrics.get("closes") or history.get("closes")
                  or asset.get("closes") or data.get("closes"))
        if isinstance(closes, (list, tuple)):
            rets = _pct_returns(closes)
            if len(rets) >= 2:
                returns = rets
    # 行业/板块：任一来源提供非空字符串才算
    industry = ""
    for src in (asset.get("industry"), asset.get("sector"),
                specialized.get("industry"), specialized.get("sector"),
                data.get("industry"), data.get("sector")):
        if isinstance(src, str) and src.strip():
            industry = src.strip()
            break
    vol = safe_float(metrics.get("annual_vol20_pct"), None)
    if vol is None:
        vol = safe_float(metrics.get("annual_vol60_pct"), None)
    volume_ratio = safe_float(metrics.get("volume_ratio_5_20"), None)
    turnover = safe_float(metrics.get("turnover_pct"), None)
    if turnover is None:
        turnover = safe_float(specialized.get("turnover_pct"), None)
    avg_volume = safe_float(metrics.get("avg_volume"), None)
    if avg_volume is None:
        avg_volume = safe_float(specialized.get("avg_volume"), None)
    return {"returns": returns, "industry": industry, "volatility_pct": vol,
            "volume_ratio": volume_ratio, "turnover_pct": turnover,
            "avg_volume": avg_volume}


def _deep_risk(ok: Sequence[PortfolioRow], eff: Dict[str, float]) -> Dict[str, Any]:
    """Additive deep-risk metrics over ok rows; each sub-metric honest about gaps."""
    out: Dict[str, Any] = {}
    extra_risks: List[str] = []
    # 1) 两两收益相关矩阵
    series = {r.code: list(r.returns) for r in ok if r.returns and len(r.returns) >= 2}
    codes = [r.code for r in ok if r.code in series]
    matrix: Dict[str, Dict[str, Optional[float]]] = {c: {} for c in codes}
    offdiag: List[float] = []
    max_pair: Optional[Dict[str, Any]] = None
    abstained = 0
    for i, a in enumerate(codes):
        for j, b in enumerate(codes):
            if a == b:
                matrix[a][b] = 1.0
                continue
            n = min(len(series[a]), len(series[b]))
            c = _pearson(series[a], series[b]) if n >= _MIN_CORR_SAMPLES else None
            if c is None:
                abstained += 1
            matrix[a][b] = round(c, 4) if c is not None else None
            if c is not None and j > i:
                offdiag.append(c)
                if max_pair is None or c > max_pair["corr"]:
                    max_pair = {"a": a, "b": b, "corr": c}
    if offdiag:
        avg = sum(offdiag) / len(offdiag)
        out["return_correlation"] = {
            "available": True, "matrix": matrix, "participants": codes,
            "avg_offdiag": round(avg, 4),
            "max_pair": ({"a": max_pair["a"], "b": max_pair["b"],
                          "corr": round(max_pair["corr"], 4)} if max_pair else None),
            "abstained_pairs": abstained,
            "note": "Pearson 相关（尾部对齐，重叠样本≥%d）；样本不足/零方差的对为 null。" % _MIN_CORR_SAMPLES,
        }
        if avg >= 0.7:
            extra_risks.append("持仓收益平均相关 %.2f（≥0.70），同涨同跌、分散效果有限" % avg)
        if max_pair and max_pair["corr"] >= 0.9:
            extra_risks.append("高度相关对：%s↔%s 相关 %.2f" % (max_pair["a"], max_pair["b"], max_pair["corr"]))
    else:
        if len(codes) < 2:
            reason = "收益序列不足（仅 %d 只持仓提供），无法计算两两相关" % len(codes)
        else:
            reason = "重叠样本不足（<%d）或零方差，相关系数全部弃权" % _MIN_CORR_SAMPLES
        out["return_correlation"] = {"available": False, "matrix": matrix,
                                     "participants": codes, "note": reason}
    # 2) 行业/板块集中度 HHI（有行业数据才算）
    ind_rows = [r for r in ok if r.industry]
    if ind_rows:
        known_total = sum(eff.get(r.code, 0.0) for r in ind_rows)
        by_ind: Dict[str, float] = {}
        for r in ind_rows:
            by_ind[r.industry] = by_ind.get(r.industry, 0.0) + eff.get(r.code, 0.0)
        if known_total > 0:
            shares = {k: v / known_total for k, v in by_ind.items()}
            ind_hhi = sum(s * s for s in shares.values())
            missing = [r.code for r in ok if not r.industry]
            top_ind = max(shares.items(), key=lambda kv: kv[1])
            note = "按已知行业归一（覆盖 %d/%d）" % (len(ind_rows), len(ok))
            if missing:
                note += "；缺行业：" + "、".join(missing)
            out["industry_concentration"] = {
                "available": True, "hhi": round(ind_hhi, 4),
                "industries": {k: round(v, 4) for k, v in shares.items()},
                "coverage": [len(ind_rows), len(ok)], "missing": missing,
                "top_industry": {"name": top_ind[0], "share": round(top_ind[1], 4)},
                "note": note,
            }
            if ind_hhi >= 0.25:
                extra_risks.append("行业集中度偏高：行业 HHI=%.2f（最大行业 %s 占 %.0f%%）"
                                   % (ind_hhi, top_ind[0], top_ind[1] * 100))
        else:
            out["industry_concentration"] = {"available": False,
                                             "note": "行业权重合计为 0，无法计算行业 HHI"}
    else:
        out["industry_concentration"] = {"available": False,
                                         "note": "持仓报告未提供行业/板块字段，行业集中度 unavailable"}
    # 3) 波动率加权风险贡献（权重×年化波动率，简化边际贡献，非完整协方差 ERC）
    vol_rows = [r for r in ok if r.volatility_pct is not None and r.volatility_pct > 0
                and eff.get(r.code, 0.0) > 0]
    if vol_rows:
        raw = {r.code: eff.get(r.code, 0.0) * r.volatility_pct for r in vol_rows}
        tot = sum(raw.values())
        if tot > 0:
            shares = {k: v / tot for k, v in raw.items()}
            top = max(shares.items(), key=lambda kv: kv[1])
            missing = [r.code for r in ok if r.code not in shares]
            note = "简化口径：有效权重×年化波动率归一（非协方差 ERC）"
            if missing:
                note += "；缺波动率：" + "、".join(missing)
            out["risk_contribution"] = {
                "available": True, "shares": {k: round(v, 4) for k, v in shares.items()},
                "top": {"code": top[0], "share": round(top[1], 4)},
                "missing": missing, "method": "weight_x_annual_vol", "note": note,
            }
            if top[1] >= 0.5:
                extra_risks.append("风险贡献集中：%s 占 %.0f%%（权重×波动率）" % (top[0], top[1] * 100))
        else:
            out["risk_contribution"] = {"available": False, "note": "波动率加权合计为 0"}
    else:
        out["risk_contribution"] = {"available": False,
                                    "note": "持仓报告未提供年化波动率，风险贡献 unavailable"}
    # 4) 流动性标记（有量比/换手/成交量数据才标）
    flags: List[str] = []
    liq_present = 0
    for r in ok:
        has = False
        if r.volume_ratio is not None:
            has = True
            if r.volume_ratio < 0.5:
                flags.append("%s 缩量（量比 %.2f < 0.5）" % (r.code, r.volume_ratio))
        if r.turnover_pct is not None:
            has = True
            if r.turnover_pct < 0.5:
                flags.append("%s 换手偏低（%.2f%%）" % (r.code, r.turnover_pct))
        if r.avg_volume is not None:
            has = True
        if has:
            liq_present += 1
    if liq_present:
        out["liquidity"] = {"available": True, "flags": flags,
                            "covered": liq_present, "total": len(ok),
                            "note": "仅对有量比/换手/成交量数据的持仓标记"}
        for f in flags:
            extra_risks.append("流动性：" + f)
    else:
        out["liquidity"] = {"available": False,
                            "note": "持仓报告未提供量比/换手/成交量，流动性标记 unavailable"}
    out["_extra_risks"] = extra_risks
    return out


def _deep_risk_markdown(s: Dict[str, Any]) -> List[str]:
    """Markdown lines for the v17.1 deep-risk section; honest unavailable notes."""
    lines: List[str] = ["## 组合风险深化（v17.1）"]
    rc = s.get("return_correlation") or {}
    if rc.get("available"):
        lines.append("- 收益相关：平均非对角相关 {:.2f}；参与 {} 只；弃权对 {}。".format(
            rc.get("avg_offdiag") or 0.0, len(rc.get("participants") or []),
            rc.get("abstained_pairs") or 0))
        mp = rc.get("max_pair")
        if mp:
            lines.append("  - 最高相关对：{}↔{} = {:.2f}".format(mp["a"], mp["b"], mp["corr"]))
        codes = rc.get("participants") or []
        matrix = rc.get("matrix") or {}
        if codes:
            lines.append("")
            lines.append("| 相关 | " + " | ".join(codes) + " |")
            lines.append("|---|" + "---:|" * len(codes))
            for a in codes:
                cells = []
                for b in codes:
                    v = (matrix.get(a) or {}).get(b)
                    cells.append("—" if v is None else "{:.2f}".format(v))
                lines.append("| " + a + " | " + " | ".join(cells) + " |")
    else:
        lines.append("- 收益相关：unavailable（{}）".format(rc.get("note") or "无收益序列"))
    ic = s.get("industry_concentration") or {}
    if ic.get("available"):
        inds = ic.get("industries") or {}
        desc = "、".join("{} {:.0%}".format(k, v) for k, v in inds.items())
        lines.append("- 行业集中度：HHI={:.4f}（{}）".format(ic.get("hhi") or 0.0, desc))
        if ic.get("missing"):
            lines.append("  - 缺行业数据：" + "、".join(ic["missing"]))
    else:
        lines.append("- 行业集中度：unavailable（{}）".format(ic.get("note") or "无行业字段"))
    rk = s.get("risk_contribution") or {}
    if rk.get("available"):
        top = rk.get("top") or {}
        shares = rk.get("shares") or {}
        desc = "、".join("{} {:.0%}".format(k, v) for k, v in shares.items())
        lines.append("- 风险贡献（权重×波动率）：{}；最高 {} {:.0%}".format(
            desc, top.get("code", "—"), top.get("share") or 0.0))
    else:
        lines.append("- 风险贡献：unavailable（{}）".format(rk.get("note") or "无波动率"))
    lq = s.get("liquidity") or {}
    if lq.get("available"):
        flags = lq.get("flags") or []
        if flags:
            lines.append("- 流动性标记：")
            for f in flags:
                lines.append("  - " + f)
        else:
            lines.append("- 流动性标记：已核查 {} 只，无低流动性标记".format(lq.get("covered") or 0))
    else:
        lines.append("- 流动性标记：unavailable（{}）".format(lq.get("note") or "无成交量/换手"))
    lines.append("")
    return lines


def _deep_risk_bullets(s: Dict[str, Any]) -> List[str]:
    """Concise format-neutral bullets for the IR document deep-risk section."""
    out: List[str] = []
    rc = s.get("return_correlation") or {}
    if rc.get("available"):
        mp = rc.get("max_pair") or {}
        out.append("收益相关：平均 {:.2f}（{} 只参与）；最高对 {}↔{}={:.2f}".format(
            rc.get("avg_offdiag") or 0.0, len(rc.get("participants") or []),
            mp.get("a", "—"), mp.get("b", "—"), mp.get("corr") or 0.0))
    else:
        out.append("收益相关：unavailable（{}）".format(rc.get("note") or "无收益序列"))
    ic = s.get("industry_concentration") or {}
    if ic.get("available"):
        cov = ic.get("coverage") or [0, 0]
        out.append("行业集中度 HHI={:.4f}（覆盖 {}/{}）".format(ic.get("hhi") or 0.0, cov[0], cov[1]))
    else:
        out.append("行业集中度：unavailable（{}）".format(ic.get("note") or "无行业字段"))
    rk = s.get("risk_contribution") or {}
    if rk.get("available"):
        top = rk.get("top") or {}
        out.append("风险贡献（权重×波动率）：最高 {} {:.0%}".format(top.get("code", "—"), top.get("share") or 0.0))
    else:
        out.append("风险贡献：unavailable（{}）".format(rk.get("note") or "无波动率"))
    lq = s.get("liquidity") or {}
    if lq.get("available"):
        flags = lq.get("flags") or []
        out.append("流动性：" + ("；".join(flags) if flags else "无低流动性标记"))
    else:
        out.append("流动性：unavailable（{}）".format(lq.get("note") or "无成交量/换手"))
    return out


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
        risks.append("组合整体信号偏弱：|加权评分| < 10")
    if top1 >= 0.5:
        risks.append("单一持仓占比过高：Top1=%.0f%%（≥50%%）" % (top1 * 100))
    if hhi >= 0.25:
        risks.append("持仓集中度偏高：HHI=%.2f（相当于不足 4 只等权标的）" % hhi)
    if len(ok) >= 3 and all(r.direction == "bullish" for r in ok):
        risks.append("全部成功持仓均为偏多方向，组合分散价值有限")
    if len(ok) >= 3 and all(r.direction == "bearish" for r in ok):
        risks.append("全部成功持仓均为偏空方向，组合分散价值有限")
    insufficient_codes = [r.code for r in rows if r.status == "insufficient"]
    if gate_failed:
        risks.append("未达数据质量门槛：" + "、".join(gate_failed))
    if insufficient_codes:
        risks.append("数据不足未纳入组合加权：" + "、".join(insufficient_codes))
    if not ok:
        risks.append("无成功持仓可聚合，不形成组合结论")
    if mix["notes"]:
        for _n in mix["notes"]:
            if _n not in risks:
                risks.append(_n)
    # v17.1 组合风险深化（加性；缺失数据诚实 unavailable）
    deep = _deep_risk(ok, eff)
    for _r in deep.pop("_extra_risks", []):
        if _r not in risks:
            risks.append(_r)
    return {
        "total": len(rows), "ok": len(ok), "failed": len(rows) - len(ok),
        "insufficient": len(insufficient_codes),
        "weighted_score": round(w_score, 1) if w_score is not None else None,
        "weighted_confidence": round(w_conf, 4) if w_conf is not None else None,
        "direction_mix": {k: round(v, 4) for k, v in dir_mix.items()},
        "hhi": round(hhi, 4), "top1_weight": round(top1, 4),
        "top3_weight": round(top3, 4), "min_quality": min_quality or "any",
        "gate_passed": bool(ok) and not gate_failed and not insufficient_codes,
        "gate_failed": gate_failed, "risks": risks,
        "return_correlation": deep["return_correlation"],
        "industry_concentration": deep["industry_concentration"],
        "risk_contribution": deep["risk_contribution"],
        "liquidity": deep["liquidity"],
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
        return (bool(self.ok_rows)
                and not any(r.status == "insufficient" for r in self.rows)
                and all(meets_quality(r.quality_status, self.min_quality)
                        for r in self.ok_rows))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "generated_at": self.generated_at, "min_quality": self.min_quality or "any",
            "gate_passed": self.gate_passed,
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
        ins_count = sum(1 for r in self.rows if r.status == "insufficient")
        lines.append(f"- 持仓数：{len(self.rows)}（成功 {s.get('ok', 0)} / "
                     f"失败 {s.get('failed', 0) - ins_count} / 数据不足 {ins_count}）")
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
        gate_state = "通过" if self.gate_passed else "未通过"
        lines.append(f"- 数据质量门槛：{gate_text}（{gate_state}）")
        lines.append("")
        lines.append("## 持仓对比表")
        lines.append("| # | 标的 | 权重 | 名称 | 评分 | 方向 | 置信度 | 数据状态 | 状态 |")
        lines.append("|---|---|---:|---|---:|---|---:|---|---|")
        for idx, r in enumerate(self.rows, 1):
            if not r.ok:
                label = "数据不足" if r.status == "insufficient" else "失败"
                lines.append(f"| {idx} | {r.code} | {r.weight or '—'} | — | — | — | — | — | {label} |")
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
        lines.append(f"- 集中度：HHI={s.get('hhi') or 0:.4f}，Top1 权重 {(s.get('top1_weight') or 0):.0%}，"
                     f"Top3 权重 {(s.get('top3_weight') or 0):.0%}")
        risks = s.get("risks") or []
        if risks:
            lines.append("- 风险提示：")
            for risk in risks:
                lines.append(f"  - {risk}")
        if s.get("gate_failed"):
            lines.append("- 未达质量门槛：" + "、".join(s["gate_failed"]))
        lines.append("")
        lines.extend(_deep_risk_markdown(s))
        if self.failed_rows:
            lines.append("## 失败项")
            for r in self.failed_rows:
                tag = "[数据不足] " if r.status == "insufficient" else "[失败] "
                lines.append(f"- {r.code}：{tag}{r.error or '未知错误'}")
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
            ("持仓数", "{}（成功 {} / 失败 {} / 数据不足 {}）".format(
                len(self.rows), s.get("ok", 0), len(self.failed_rows)
                - sum(1 for r in self.rows if r.status == "insufficient"),
                sum(1 for r in self.rows if r.status == "insufficient"))),
            ("加权评分", "{:+.1f}/100".format(s.get("weighted_score") or 0.0)
             if s.get("weighted_score") is not None else "—"),
            ("方向分布", "偏多 {:.0%} / 中性 {:.0%} / 偏空 {:.0%}".format(
                dm.get("bullish", 0), dm.get("neutral", 0), dm.get("bearish", 0))),
            ("集中度", "HHI={}，Top1 {:.0%}，Top3 {:.0%}".format(
                s.get("hhi"), s.get("top1_weight") or 0, s.get("top3_weight") or 0)),
            ("质量门槛", "{}（{}）".format(
                self.min_quality or "未设置",
                "通过" if self.gate_passed else "未通过")),
        ]
        doc = ReportDocument(title="组合研究简报",
                             subtitle="Portfolio Research Brief (v15.0)",
                             meta=meta, disclaimer=self.disclaimer)
        header = ["标的", "权重", "名称", "评分", "方向", "置信度", "数据状态"]
        rows_out: List[List[str]] = []
        for r in self.rows:
            if not r.ok:
                tag = "数据不足：" if r.status == "insufficient" else "失败："
                rows_out.append([r.code, "{:.0%}".format(r.weight or 0), "—", "—",
                                 "{}{}".format(tag, r.error[:30] if r.error else "—"),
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
        doc.sections.append(Section(
            title="组合风险深化",
            blocks=[Bullets(items=_deep_risk_bullets(s))],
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
        self.max_workers = _clamp_workers(max_workers)

    def run(self, holdings: Any, min_quality: str = "",
            **analyze_kwargs: Any) -> PortfolioResult:
        items = parse_holdings(holdings)
        if not items:
            raise ValueError("至少需要一个持仓（通过 --symbols 或 --file 提供）")
        if len(items) > MAX_PORTFOLIO_HOLDINGS:
            raise ValueError("单次最多 %d 个持仓（收到 %d 个）"
                             % (MAX_PORTFOLIO_HOLDINGS, len(items)))
        gate = str(min_quality or "").strip().lower()
        if gate and gate not in GATE_CHOICES:
            raise ValueError("min_quality 只能是 %s" % "/".join(GATE_CHOICES))
        rows = _run_indexed(items, self.max_workers,
                            lambda holding: self._one(holding, analyze_kwargs))
        weight_map = {h.code: h.weight for h in items}
        result = PortfolioResult(rows=[row for row in rows if row is not None],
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
            q_status = str(quality.get("status") or "")
            insufficient = q_status == "insufficient"
            risk = _risk_inputs_from_report(data)
            return PortfolioRow(
                code=code, weight=weight,
                status="insufficient" if insufficient else "ok",
                name=str(data.get("name") or ""),
                asset_type=str(data.get("asset_type") or ""),
                price=safe_float(asset.get("price"), None),
                score=None if insufficient else safe_float(data.get("score"), None),
                direction="" if insufficient else str(data.get("direction") or ""),
                confidence=safe_float(data.get("confidence"), None),
                quality_status=q_status,
                quality_score=safe_float(quality.get("score"), None),
                evidence_count=len(data.get("evidence") or []),
                run_id=str(data.get("run_id") or ""),
                error=("数据质量不足（insufficient）：历史/行情数据缺失或不足，未纳入组合加权" if insufficient else ""),
                **risk,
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
    """Load holdings from CSV (header: code,weight[,name] 或 代码,权重) — stdlib csv only."""
    import csv
    p = Path(str(path))
    if not p.is_file():
        raise ValueError("持仓文件不存在：%s" % p)
    with p.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        out: List[Holding] = []
        for row in reader:
            row = {str(k).strip().lower(): v for k, v in (row or {}).items() if k is not None}
            if "代码" in row and "code" not in row:
                row["code"] = row["代码"]
            if "权重" in row and "weight" not in row:
                row["weight"] = row["权重"]
            code = str(row.get("code") or "").strip()
            if not code:
                continue
            raw_w = str(row.get("weight") or "").strip()
            weight = safe_float(raw_w, None) if raw_w else 0.0
            if weight is None or weight < 0:
                raise ValueError("持仓 %s 的权重无法解析或为负数：%s" % (code, raw_w))
            out.append(Holding(code=code, weight=weight))
    if not out:
        raise ValueError("持仓文件中没有可用行：%s" % p)
    specified = [h for h in out if h.weight > 0]
    if specified and len(specified) < len(out):
        missing = "、".join(h.code for h in out if h.weight <= 0)
        raise ValueError("持仓文件需全部填写权重或全部省略（以下标的未填权重）：%s" % missing)
    return out
# CHUNK_END_12
