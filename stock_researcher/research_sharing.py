# -*- coding: utf-8 -*-
"""研究分享发布、版本管理与本地基础权限。

分享内容统一包含资产身份、行情快照、分析观点、预测结论、证据与免责声明。
权限为本地声明式身份：owner/editor/viewer + private/unlisted/public。
本模块不提供密码、令牌或真实账号认证，不能直接暴露为不受信任的公网服务。
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from stock_researcher.asset_profiles import normalize_asset_type
from stock_researcher.research_contracts import DISCLAIMER, now_iso, safe_float, stable_hash

SHARE_SCHEMA_VERSION = "1.0"
ROLES = ("owner", "editor", "viewer")
VISIBILITIES = ("private", "unlisted", "public")
STATUSES = ("draft", "published", "withdrawn")
MANAGER_ROLES = ("owner", "editor")
MAX_SHARE_BYTES = 1_000_000
MAX_AUDIT_EVENTS = 1000
MAX_REVISIONS = 10


class ShareError(Exception):
    code = "share_error"

    def __init__(self, message: str, code: Optional[str] = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class ShareValidationError(ShareError):
    code = "validation_error"


class ShareNotFoundError(ShareError):
    code = "not_found"


class SharePermissionError(ShareError):
    code = "permission_denied"


class ShareConflictError(ShareError):
    code = "version_conflict"


def default_share_store() -> Path:
    configured = os.getenv("STOCK_RESEARCHER_SHARE_STORE", "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".stock-researcher" / "shares.json"


def default_actor_id() -> str:
    return os.getenv("STOCK_RESEARCHER_ACTOR", "").strip() or "local-user"


def _text(value: Any, limit: int, field: str, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ShareValidationError(f"{field} 必须是字符串")
    cleaned = value.strip()
    if required and not cleaned:
        raise ShareValidationError(f"{field} 不能为空")
    if len(cleaned) > limit:
        raise ShareValidationError(f"{field} 长度不能超过 {limit}")
    return cleaned


def _actor(value: Any) -> str:
    return _text(value or default_actor_id(), 80, "actor_id", required=True)


def _choice(value: Any, choices: Sequence[str], field: str) -> str:
    text = str(value or "").strip().lower()
    if text not in choices:
        raise ShareValidationError(f"{field} 必须是 {'/'.join(choices)} 之一")
    return text


def _number(value: Any, field: str, low: float, high: float,
            required: bool = False) -> Optional[float]:
    if value in (None, ""):
        if required:
            raise ShareValidationError(f"{field} 不能为空")
        return None
    number = safe_float(value, None)
    if number is None or number < low or number > high:
        raise ShareValidationError(f"{field} 必须是 {low} 到 {high} 之间的有限数字")
    return number


def _string_list(value: Any, field: str, limit: int = 30,
                 item_limit: int = 300) -> List[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, (list, tuple)):
        raise ShareValidationError(f"{field} 必须是数组")
    if len(value) > limit:
        raise ShareValidationError(f"{field} 最多 {limit} 项")
    return [_text(item, item_limit, field) for item in value if str(item or "").strip()]


def _dict(value: Any, field: str) -> Dict[str, Any]:
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise ShareValidationError(f"{field} 必须是对象")
    return dict(value)


def _list(value: Any, field: str, limit: int = 100) -> List[Any]:
    if value in (None, ""):
        return []
    if not isinstance(value, (list, tuple)):
        raise ShareValidationError(f"{field} 必须是数组")
    if len(value) > limit:
        raise ShareValidationError(f"{field} 最多 {limit} 项")
    return list(value)


def _payload_dict(payload: Any) -> Dict[str, Any]:
    if hasattr(payload, "to_dict"):
        payload = payload.to_dict()
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise ShareValidationError(f"分享内容不是有效 JSON：{exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ShareValidationError("分享内容必须是 JSON 对象")
    try:
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ShareValidationError(f"分享内容包含不可序列化或非有限数值：{exc}") from exc
    if len(encoded.encode("utf-8")) > MAX_SHARE_BYTES:
        raise ShareValidationError(f"分享内容不能超过 {MAX_SHARE_BYTES} 字节")
    return payload


def _normalize_asset(payload: Dict[str, Any]) -> Dict[str, str]:
    asset = _dict(payload.get("asset"), "asset")
    analysis = _dict(payload.get("asset_analysis"), "asset_analysis")
    symbol = _text(asset.get("symbol") or analysis.get("symbol") or payload.get("symbol")
                   or payload.get("code"), 40, "asset.symbol", required=True)
    asset_type = normalize_asset_type(asset.get("asset_type") or analysis.get("asset_type")
                                      or payload.get("asset_type") or "stock")
    return {
        "symbol": symbol,
        "name": _text(asset.get("name") or analysis.get("name") or payload.get("name"), 120, "asset.name"),
        "asset_type": asset_type,
        "market": _text(asset.get("market") or analysis.get("market") or payload.get("market"),
                        20, "asset.market"),
    }


def _normalize_market_data(payload: Dict[str, Any], asset: Dict[str, str]) -> Dict[str, Any]:
    raw = _dict(payload.get("market_data") or payload.get("quote"), "market_data")
    analysis = _dict(payload.get("asset_analysis"), "asset_analysis")
    quality = _dict(payload.get("data_quality"), "data_quality")
    as_of = (raw.get("as_of") or raw.get("timestamp") or payload.get("as_of")
             or payload.get("data_cutoff") or analysis.get("as_of") or "")
    source = raw.get("source") or payload.get("source") or ""
    if not source and isinstance(quality.get("sources"), list):
        source = ",".join(str(x) for x in quality["sources"] if str(x).strip())
    return {
        "symbol": asset["symbol"],
        "price": _number(raw.get("price", analysis.get("price", payload.get("price"))),
                         "market_data.price", 0.0, 1e15),
        "prev_close": _number(raw.get("prev_close"), "market_data.prev_close", 0.0, 1e15),
        "change_pct": _number(raw.get("change_pct"), "market_data.change_pct", -1000.0, 1000.0),
        "currency": _text(raw.get("currency"), 12, "market_data.currency"),
        "as_of": _text(as_of, 80, "market_data.as_of"),
        "source": _text(source, 200, "market_data.source"),
        "freshness": _text(raw.get("freshness") or quality.get("freshness"), 30, "market_data.freshness"),
        "quality": _text(raw.get("quality") or quality.get("status"), 30, "market_data.quality"),
        "warnings": _string_list(raw.get("warnings"), "market_data.warnings", 20, 300),
    }


def _normalize_analysis(payload: Dict[str, Any], asset: Dict[str, str]) -> Dict[str, Any]:
    raw = _dict(payload.get("analysis") or payload.get("asset_analysis"), "analysis")
    direction = _choice(raw.get("direction") or payload.get("direction") or "neutral",
                        ("bullish", "bearish", "neutral"), "analysis.direction")
    factors: List[Dict[str, Any]] = []
    for idx, item in enumerate(_list(raw.get("factors"), "analysis.factors", 50)):
        factor = _dict(item, f"analysis.factors[{idx}]")
        factors.append({
            "name": _text(factor.get("name"), 80, "factor.name", required=True),
            "category": _text(factor.get("category"), 40, "factor.category"),
            "score": _number(factor.get("score"), "factor.score", -100.0, 100.0, required=True),
            "weight": _number(factor.get("weight"), "factor.weight", 0.0, 100.0),
            "confidence": _number(factor.get("confidence"), "factor.confidence", 0.0, 1.0),
            "rationale": _text(factor.get("rationale"), 500, "factor.rationale"),
            "evidence_ids": _string_list(factor.get("evidence_ids"), "factor.evidence_ids", 30, 40),
            "quality": _text(factor.get("quality"), 30, "factor.quality"),
        })
    summary = _text(raw.get("summary") or payload.get("executive_summary"), 2000, "analysis.summary")
    return {
        "symbol": asset["symbol"],
        "as_of": _text(raw.get("as_of") or payload.get("as_of") or payload.get("data_cutoff"),
                       80, "analysis.as_of"),
        "direction": direction,
        "score": _number(raw.get("score", payload.get("score")), "analysis.score", -100.0, 100.0),
        "confidence": _number(raw.get("confidence", payload.get("confidence")),
                              "analysis.confidence", 0.0, 1.0),
        "confidence_explanation": _text(
            raw.get("confidence_explanation")
            or "分析置信度由可用因子覆盖、证据质量与信号一致性综合形成，不等于上涨概率或收益保证。",
            1000, "analysis.confidence_explanation"),
        "summary": summary,
        "factors": factors,
        "evidence_ids": _string_list(raw.get("evidence_ids"), "analysis.evidence_ids", 100, 40),
        "risks": _string_list(raw.get("risks") or payload.get("risks"), "analysis.risks", 30, 500),
        "counterpoints": _string_list(raw.get("counterpoints") or payload.get("counterpoints"),
                                      "analysis.counterpoints", 30, 500),
        "quality": _text(raw.get("quality"), 30, "analysis.quality"),
    }


def _normalize_forecast(item: Any, index: int) -> Dict[str, Any]:
    raw = _dict(item, f"forecasts[{index}]")
    horizon = _text(raw.get("horizon"), 20, "forecast.horizon", required=True)
    days = _number(raw.get("horizon_days"), "forecast.horizon_days", 1.0, 10000.0, required=True)
    direction = _choice(raw.get("direction") or "neutral",
                        ("bullish", "bearish", "neutral"), "forecast.direction")
    abstain = bool(raw.get("abstain"))
    confidence = _number(raw.get("confidence"), "forecast.confidence", 0.0, 1.0, required=True)
    sample_size = _number(raw.get("sample_size"), "forecast.sample_size", 0.0, 1e9, required=True)
    quantiles = _dict(raw.get("quantiles"), "forecast.quantiles")
    normalized_quantiles: Dict[str, float] = {}
    for key, value in quantiles.items():
        if key in ("p05", "p25", "p50", "p75", "p95"):
            number = _number(value, f"forecast.quantiles.{key}", -1000.0, 1000.0, required=True)
            normalized_quantiles[key] = float(number)
    ordered = [normalized_quantiles[key] for key in ("p05", "p25", "p50", "p75", "p95")
               if key in normalized_quantiles]
    if ordered != sorted(ordered):
        raise ShareValidationError("forecast.quantiles 必须按 p05/p25/p50/p75/p95 递增")
    if abstain:
        probabilities = {"probability_up": None, "probability_down": None, "probability_flat": None}
        median = mean = None
        normalized_quantiles = {}
    else:
        probabilities = {
            key: _number(raw.get(key), f"forecast.{key}", 0.0, 1.0, required=True)
            for key in ("probability_up", "probability_down", "probability_flat")
        }
        total = sum(float(x) for x in probabilities.values())
        if abs(total - 1.0) > 0.02:
            raise ShareValidationError("forecast 上涨/震荡/下跌概率之和必须约为 1")
        if "p05" not in normalized_quantiles or "p95" not in normalized_quantiles:
            raise ShareValidationError("非弃权预测必须提供 p05/p95 预测区间")
        median = _number(raw.get("median_return_pct"), "forecast.median_return_pct",
                         -1000.0, 1000.0, required=True)
        mean = _number(raw.get("mean_return_pct"), "forecast.mean_return_pct",
                       -1000.0, 1000.0)
    time_range = _text(raw.get("time_range"), 300, "forecast.time_range")
    if not time_range:
        start = _text(raw.get("as_of") or raw.get("period_start"), 80, "forecast.as_of")
        time_range = (f"自数据截止日 {start} 起未来 {int(days)} 个交易日" if start
                      else f"未来 {int(days)} 个交易日（未提供具体数据起点）")
    confidence_level = _text(raw.get("confidence_level"), 20, "forecast.confidence_level")
    if not confidence_level:
        confidence_level = "abstain" if abstain else "high" if confidence >= 0.75 else "medium" if confidence >= 0.50 else "low"
    return {
        "horizon": horizon,
        "horizon_days": int(days),
        "time_basis": _text(raw.get("time_basis") or "trading_days", 30, "forecast.time_basis"),
        "time_range": time_range,
        "as_of": _text(raw.get("as_of") or raw.get("period_start"), 80, "forecast.as_of"),
        "target_date": _text(raw.get("target_date"), 80, "forecast.target_date"),
        "direction": direction,
        "abstain": abstain,
        **probabilities,
        "median_return_pct": median,
        "mean_return_pct": mean,
        "quantiles": normalized_quantiles,
        "interval_level": _number(raw.get("interval_level"), "forecast.interval_level", 0.0, 1.0) or 0.90,
        "confidence": confidence,
        "confidence_level": confidence_level,
        "confidence_explanation": _text(
            raw.get("confidence_explanation")
            or ("预测已弃权，不输出方向概率与区间。" if abstain else
                "置信度由样本量、有效样本量、样本外技能、稳定性与区间宽度合成，不等于上涨概率或收益保证。"),
            1200, "forecast.confidence_explanation"),
        "sample_size": int(sample_size),
        "effective_sample_size": _number(raw.get("effective_sample_size"),
                                          "forecast.effective_sample_size", 0.0, 1e9) or 0.0,
        "method": _text(raw.get("method"), 80, "forecast.method", required=True),
        "quality": _text(raw.get("quality"), 30, "forecast.quality"),
        "skill_score": _number(raw.get("skill_score"), "forecast.skill_score", -100.0, 100.0),
        "stability_score": _number(raw.get("stability_score"), "forecast.stability_score", 0.0, 1.0),
        "warnings": _string_list(raw.get("warnings"), "forecast.warnings", 30, 500),
        "assumptions": _string_list(raw.get("assumptions"), "forecast.assumptions", 30, 500),
        "disclaimer": _text(raw.get("disclaimer") or DISCLAIMER, 2000, "forecast.disclaimer"),
    }


def _normalize_evidence(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    evidence: List[Dict[str, Any]] = []
    for idx, item in enumerate(_list(payload.get("evidence"), "evidence", 100)):
        raw = _dict(item, f"evidence[{idx}]")
        evidence.append({
            "evidence_id": _text(raw.get("evidence_id") or raw.get("id"), 40, "evidence.evidence_id"),
            "kind": _text(raw.get("kind"), 40, "evidence.kind"),
            "title": _text(raw.get("title"), 200, "evidence.title", required=True),
            "value": _text(raw.get("value"), 1000, "evidence.value"),
            "source": _text(raw.get("source"), 200, "evidence.source"),
            "observed_at": _text(raw.get("observed_at"), 80, "evidence.observed_at"),
            "quality": _text(raw.get("quality"), 30, "evidence.quality"),
            "url": _text(raw.get("url"), 500, "evidence.url"),
        })
    return evidence


def normalize_share_payload(payload: Any, default_title: str = "",
                            default_summary: str = "") -> Dict[str, Any]:
    """把 ResearchReport 或分享草稿归一化为可发布、可展示的统一结构。"""
    data = _payload_dict(payload)
    asset = _normalize_asset(data)
    market_data = _normalize_market_data(data, asset)
    analysis = _normalize_analysis(data, asset)
    forecasts = [_normalize_forecast(item, idx)
                 for idx, item in enumerate(_list(data.get("forecasts"), "forecasts", 20))]
    evidence = _normalize_evidence(data)
    content_types = []
    if any(market_data.get(key) is not None for key in ("price", "prev_close", "change_pct")):
        content_types.append("market_data")
    if analysis.get("summary") or analysis.get("factors") or analysis.get("direction") != "neutral":
        content_types.append("analysis")
    if forecasts:
        content_types.append("forecast")
    if not content_types:
        raise ShareValidationError("分享内容至少包含行情数据、分析观点或预测结论之一")
    title = _text(data.get("title") or default_title
                  or f"{asset['name'] or asset['symbol']} 研究分享", 160, "title", required=True)
    summary = _text(data.get("summary") or default_summary or analysis.get("summary")
                    or "包含" + "、".join(content_types) + "。", 500, "summary")
    disclaimer = _text(data.get("disclaimer") or DISCLAIMER, 2000, "disclaimer", required=True)
    metadata = _dict(data.get("metadata"), "metadata")
    try:
        json.dumps(metadata, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ShareValidationError(f"metadata 不可序列化：{exc}") from exc
    return {
        "title": title,
        "summary": summary,
        "asset": asset,
        "content_types": content_types,
        "market_data": market_data,
        "analysis": analysis,
        "forecasts": forecasts,
        "evidence": evidence,
        "disclaimer": disclaimer,
        "metadata": metadata,
    }


def _content_snapshot(record: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("title", "summary", "asset", "content_types", "market_data",
            "analysis", "forecasts", "evidence", "disclaimer", "metadata")
    return {key: copy.deepcopy(record.get(key)) for key in keys}


def _content_hash(content: Dict[str, Any]) -> str:
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"), allow_nan=False)
    return stable_hash(canonical, length=32)


def _role(record: Dict[str, Any], actor_id: str) -> Optional[str]:
    acl = record.get("acl") or {}
    return str(acl.get(actor_id) or "") or None


def _can_read(record: Dict[str, Any], actor_id: str) -> bool:
    role = _role(record, actor_id)
    if role in MANAGER_ROLES:
        return True
    if record.get("status") != "published":
        return False
    if role == "viewer":
        return True
    visibility = record.get("visibility")
    return visibility == "public" or (visibility == "unlisted" and bool(actor_id))


def _can_list(record: Dict[str, Any], actor_id: str) -> bool:
    role = _role(record, actor_id)
    if role in MANAGER_ROLES:
        return True
    return bool(role == "viewer" and record.get("status") == "published") or bool(
        record.get("status") == "published" and record.get("visibility") == "public"
    )


def _require_role(record: Dict[str, Any], actor_id: str, allowed: Sequence[str]) -> str:
    role = _role(record, actor_id)
    if role not in allowed:
        raise SharePermissionError(f"当前身份 {actor_id} 无权执行该操作（需要 {'/'.join(allowed)}）")
    return role


def _check_version(record: Dict[str, Any], expected_version: Optional[int]) -> None:
    if expected_version is not None and int(record.get("version", 0)) != int(expected_version):
        raise ShareConflictError(
            f"版本冲突：当前版本 {record.get('version')}，期望版本 {expected_version}；请刷新后重试"
        )


def _revision(record: Dict[str, Any], actor_id: str, action: str) -> Dict[str, Any]:
    return {
        "version": int(record["version"]),
        "created_at": record["updated_at"],
        "actor_id": actor_id,
        "action": action,
        "content_hash": record["content_hash"],
        "snapshot": _content_snapshot(record),
    }


def _append_revision(record: Dict[str, Any], actor_id: str, action: str) -> None:
    revisions = list(record.get("revisions") or [])
    revisions.append(_revision(record, actor_id, action))
    record["revisions"] = revisions[-MAX_REVISIONS:]


def _view(record: Dict[str, Any], actor_id: str) -> Dict[str, Any]:
    out = copy.deepcopy(record)
    if _role(record, actor_id) not in MANAGER_ROLES:
        out.pop("acl", None)
        out.pop("revisions", None)
        out.pop("content_hash", None)
    return out


def _summary(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "share_id": record["share_id"],
        "title": record["title"],
        "summary": record["summary"],
        "asset": copy.deepcopy(record["asset"]),
        "content_types": list(record["content_types"]),
        "visibility": record["visibility"],
        "status": record["status"],
        "owner_id": record["owner_id"],
        "version": record["version"],
        "created_at": record["created_at"],
        "updated_at": record["updated_at"],
        "published_at": record["published_at"],
        "forecast_horizons": [f.get("horizon") for f in record.get("forecasts", [])],
    }


class ShareStore:
    """JSON 原子持久化分享库；支持跨进程文件锁和版本冲突检测。"""

    def __init__(self, path: Optional[Any] = None) -> None:
        self.path = Path(path or default_share_store()).expanduser()
        self._thread_lock = threading.RLock()

    @staticmethod
    def _empty() -> Dict[str, Any]:
        return {"schema_version": SHARE_SCHEMA_VERSION, "shares": {}, "audit": []}

    def _read_unlocked(self) -> Dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ShareError(f"分享库读取失败：{exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("shares"), dict):
            raise ShareError("分享库格式无效：shares 必须是对象")
        payload.setdefault("schema_version", SHARE_SCHEMA_VERSION)
        payload.setdefault("audit", [])
        return payload

    def _write_unlocked(self, payload: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
        tmp_name = ""
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=str(self.path.parent),
                prefix=self.path.name + ".", suffix=".tmp", delete=False,
            ) as handle:
                tmp_name = handle.name
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self.path)
        except OSError as exc:
            raise ShareError(f"分享库写入失败：{exc}") from exc
        finally:
            if tmp_name and os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(self.path.name + ".lock")
        with self._thread_lock:
            with open(lock_path, "a+b") as handle:
                if os.name == "nt":
                    import msvcrt
                    if handle.seek(0, os.SEEK_END) == 0:
                        handle.write(b"\0")
                        handle.flush()
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    if os.name == "nt":
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _audit(payload: Dict[str, Any], actor_id: str, action: str,
               share_id: str, details: Optional[Dict[str, Any]] = None) -> None:
        events = list(payload.get("audit") or [])
        events.append({
            "event_id": "audit_" + uuid.uuid4().hex[:16],
            "at": now_iso(),
            "actor_id": actor_id,
            "action": action,
            "share_id": share_id,
            "details": details or {},
        })
        payload["audit"] = events[-MAX_AUDIT_EVENTS:]

    @staticmethod
    def _get_record(payload: Dict[str, Any], share_id: str) -> Dict[str, Any]:
        record = (payload.get("shares") or {}).get(share_id)
        if not isinstance(record, dict):
            raise ShareNotFoundError(f"分享不存在：{share_id}")
        return record

    def create(self, payload: Any, actor_id: str = "",
               visibility: str = "private") -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        visibility = _choice(visibility, VISIBILITIES, "visibility")
        content = normalize_share_payload(payload)
        share_id = "share_" + uuid.uuid4().hex[:20]
        stamp = now_iso()
        record = {
            "share_id": share_id,
            "schema_version": SHARE_SCHEMA_VERSION,
            **content,
            "visibility": visibility,
            "status": "draft",
            "owner_id": actor_id,
            "acl": {actor_id: "owner"},
            "version": 1,
            "created_at": stamp,
            "updated_at": stamp,
            "published_at": "",
            "content_hash": "",
            "revisions": [],
        }
        record["content_hash"] = _content_hash(_content_snapshot(record))
        _append_revision(record, actor_id, "create")
        with self._locked():
            store = self._read_unlocked()
            store.setdefault("shares", {})[share_id] = record
            self._audit(store, actor_id, "create", share_id, {"visibility": visibility})
            self._write_unlocked(store)
        return _view(record, actor_id)

    def publish(self, share_id: str, actor_id: str = "",
                expected_version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        with self._locked():
            store = self._read_unlocked()
            record = self._get_record(store, share_id)
            role = _role(record, actor_id)
            if record.get("status") == "withdrawn":
                _require_role(record, actor_id, ("owner",))
            else:
                _require_role(record, actor_id, MANAGER_ROLES)
            _check_version(record, expected_version)
            record["status"] = "published"
            record["version"] = int(record.get("version", 0)) + 1
            record["updated_at"] = now_iso()
            if not record.get("published_at"):
                record["published_at"] = record["updated_at"]
            _append_revision(record, actor_id, "publish")
            self._audit(store, actor_id, "publish", share_id, {"role": role})
            self._write_unlocked(store)
            return _view(record, actor_id)

    def update(self, share_id: str, payload: Any, actor_id: str = "",
               expected_version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        with self._locked():
            store = self._read_unlocked()
            record = self._get_record(store, share_id)
            _require_role(record, actor_id, MANAGER_ROLES)
            _check_version(record, expected_version)
            if record.get("status") == "withdrawn":
                raise ShareValidationError("分享已撤回，请先由所有者重新发布再更新内容")
            content = normalize_share_payload(
                payload, default_title=record.get("title", ""),
            )
            record.update(content)
            record["version"] = int(record.get("version", 0)) + 1
            record["updated_at"] = now_iso()
            record["content_hash"] = _content_hash(_content_snapshot(record))
            _append_revision(record, actor_id, "update")
            self._audit(store, actor_id, "update", share_id, {"version": record["version"]})
            self._write_unlocked(store)
            return _view(record, actor_id)

    def withdraw(self, share_id: str, actor_id: str = "",
                 expected_version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        with self._locked():
            store = self._read_unlocked()
            record = self._get_record(store, share_id)
            _require_role(record, actor_id, ("owner",))
            _check_version(record, expected_version)
            record["status"] = "withdrawn"
            record["version"] = int(record.get("version", 0)) + 1
            record["updated_at"] = now_iso()
            _append_revision(record, actor_id, "withdraw")
            self._audit(store, actor_id, "withdraw", share_id)
            self._write_unlocked(store)
            return _view(record, actor_id)

    def set_visibility(self, share_id: str, visibility: str, actor_id: str = "",
                       expected_version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        visibility = _choice(visibility, VISIBILITIES, "visibility")
        with self._locked():
            store = self._read_unlocked()
            record = self._get_record(store, share_id)
            _require_role(record, actor_id, ("owner",))
            _check_version(record, expected_version)
            record["visibility"] = visibility
            record["version"] = int(record.get("version", 0)) + 1
            record["updated_at"] = now_iso()
            _append_revision(record, actor_id, "set_visibility")
            self._audit(store, actor_id, "set_visibility", share_id, {"visibility": visibility})
            self._write_unlocked(store)
            return _view(record, actor_id)

    def grant(self, share_id: str, user_id: str, role: str, actor_id: str = "",
              expected_version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        user_id = _text(user_id, 80, "user_id", required=True)
        role = _choice(role, ("editor", "viewer"), "role")
        with self._locked():
            store = self._read_unlocked()
            record = self._get_record(store, share_id)
            _require_role(record, actor_id, ("owner",))
            _check_version(record, expected_version)
            record.setdefault("acl", {})[user_id] = role
            record["version"] = int(record.get("version", 0)) + 1
            record["updated_at"] = now_iso()
            _append_revision(record, actor_id, "grant")
            self._audit(store, actor_id, "grant", share_id, {"user_id": user_id, "role": role})
            self._write_unlocked(store)
            return _view(record, actor_id)

    def revoke(self, share_id: str, user_id: str, actor_id: str = "",
               expected_version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        user_id = _text(user_id, 80, "user_id", required=True)
        with self._locked():
            store = self._read_unlocked()
            record = self._get_record(store, share_id)
            _require_role(record, actor_id, ("owner",))
            _check_version(record, expected_version)
            if user_id == record.get("owner_id"):
                raise ShareValidationError("不能撤销所有者的权限")
            record.setdefault("acl", {}).pop(user_id, None)
            record["version"] = int(record.get("version", 0)) + 1
            record["updated_at"] = now_iso()
            _append_revision(record, actor_id, "revoke")
            self._audit(store, actor_id, "revoke", share_id, {"user_id": user_id})
            self._write_unlocked(store)
            return _view(record, actor_id)

    def delete(self, share_id: str, actor_id: str = "",
               expected_version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        with self._locked():
            store = self._read_unlocked()
            record = self._get_record(store, share_id)
            _require_role(record, actor_id, ("owner",))
            _check_version(record, expected_version)
            store["shares"].pop(share_id, None)
            self._audit(store, actor_id, "delete", share_id)
            self._write_unlocked(store)
            return {"status": "deleted", "share_id": share_id}

    def get(self, share_id: str, actor_id: str = "",
            version: Optional[int] = None) -> Dict[str, Any]:
        actor_id = _actor(actor_id)
        with self._locked():
            record = self._get_record(self._read_unlocked(), share_id)
            if not _can_read(record, actor_id):
                raise ShareNotFoundError(f"分享不存在或当前身份不可见：{share_id}")
            if version is not None:
                _require_role(record, actor_id, MANAGER_ROLES)
                revision = next((r for r in record.get("revisions", [])
                                 if int(r.get("version", 0)) == int(version)), None)
                if revision is None:
                    raise ShareNotFoundError(f"分享版本不存在：{share_id} v{version}")
                historical = copy.deepcopy(record)
                historical.update(copy.deepcopy(revision.get("snapshot") or {}))
                historical["version"] = int(version)
                historical["status"] = "historical"
                return _view(historical, actor_id)
            return _view(record, actor_id)

    def list(self, actor_id: str = "", visibility: str = "",
             limit: int = 100) -> List[Dict[str, Any]]:
        actor_id = _actor(actor_id)
        visibility = _choice(visibility, ("",) + VISIBILITIES, "visibility") if visibility else ""
        limit = max(1, min(200, int(limit)))
        with self._locked():
            store = self._read_unlocked()
            rows = []
            for record in (store.get("shares") or {}).values():
                if not _can_list(record, actor_id):
                    continue
                if visibility and record.get("visibility") != visibility:
                    continue
                rows.append(_summary(record))
            rows.sort(key=lambda row: (row.get("updated_at", ""), row.get("share_id", "")), reverse=True)
            return rows[:limit]

    def audit(self, share_id: str = "", actor_id: str = "",
              limit: int = 100) -> List[Dict[str, Any]]:
        actor_id = _actor(actor_id)
        limit = max(1, min(500, int(limit)))
        with self._locked():
            store = self._read_unlocked()
            if share_id:
                record = self._get_record(store, share_id)
                _require_role(record, actor_id, MANAGER_ROLES)
            events = []
            for event in (store.get("audit") or []):
                event_share_id = str(event.get("share_id") or "")
                if share_id and event_share_id != share_id:
                    continue
                if not share_id:
                    event_record = (store.get("shares") or {}).get(event_share_id)
                    if not event_record or _role(event_record, actor_id) not in MANAGER_ROLES:
                        continue
                events.append(copy.deepcopy(event))
            return events[-limit:]


def _md(value: Any) -> str:
    text = str(value if value is not None else "—")
    return text.replace("|", "\\|").replace("\n", " ")


def _pct(value: Any, digits: int = 1) -> str:
    number = safe_float(value, None)
    return "—" if number is None else f"{number:.{digits}f}%"


def share_to_markdown(record: Dict[str, Any]) -> str:
    """把分享记录渲染为可阅读的 Markdown；不暴露 ACL 内部字段。"""
    asset = record.get("asset") or {}
    analysis = record.get("analysis") or {}
    market = record.get("market_data") or {}
    lines = [
        f"# {record.get('title') or '研究分享'}",
        "",
        f"- 标的：`{asset.get('symbol', '—')}`（{asset.get('asset_type', '—')}）"
        f" {asset.get('name') or ''}",
        f"- 状态：{record.get('status', '—')}｜可见性：{record.get('visibility', '—')}｜版本：v{record.get('version', 1)}",
        f"- 发布时间：{record.get('published_at') or '—'}｜更新时间：{record.get('updated_at') or '—'}",
        f"- 摘要：{record.get('summary') or '—'}",
        "",
    ]
    if "market_data" in record.get("content_types", []):
        lines.extend([
            "## 行情数据",
            "",
            "| 价格 | 涨跌幅 | 数据截止 | 来源 | 时效 | 质量 |",
            "|---:|---:|---|---|---|---|",
            f"| {market.get('price') if market.get('price') is not None else '—'} "
            f"| {_pct(market.get('change_pct'), 2)} | {_md(market.get('as_of'))} "
            f"| {_md(market.get('source'))} | {_md(market.get('freshness'))} | {_md(market.get('quality'))} |",
            "",
        ])
    if "analysis" in record.get("content_types", []):
        lines.extend([
            "## 分析观点",
            "",
            f"- 方向：**{analysis.get('direction', 'neutral')}**｜评分：{analysis.get('score') if analysis.get('score') is not None else '—'}"
            f"｜置信度：{_pct(analysis.get('confidence') * 100 if analysis.get('confidence') is not None else None, 0)}",
            f"- 置信度说明：{analysis.get('confidence_explanation') or '—'}",
            f"- 数据截止：{analysis.get('as_of') or '—'}",
            "",
            analysis.get("summary") or "—",
            "",
        ])
        factors = analysis.get("factors") or []
        if factors:
            lines.extend(["| 因子 | 类别 | 方向分 | 权重 | 置信度 | 说明 |",
                          "|---|---|---:|---:|---:|---|"])
            for factor in factors:
                lines.append(
                    f"| {_md(factor.get('name'))} | {_md(factor.get('category'))} "
                    f"| {factor.get('score')} | {factor.get('weight') if factor.get('weight') is not None else '—'} "
                    f"| {_pct(factor.get('confidence') * 100 if factor.get('confidence') is not None else None, 0)} | {_md(factor.get('rationale'))} |"
                )
            lines.append("")
        for label, key in (("主要风险", "risks"), ("反方证据", "counterpoints")):
            if analysis.get(key):
                lines.extend([f"### {label}", ""])
                lines.extend([f"- {_md(item)}" for item in analysis[key]])
                lines.append("")
    if record.get("forecasts"):
        lines.extend([
            "## 预测结论",
            "",
            "> 时间范围按交易日计算；置信度不等于上涨概率。区间为 P05–P95 的 90% 经验预测区间，不构成最大损失边界。",
            "",
            "| 周期 | 时间范围 | 方向 | 上涨/震荡/下跌 | 中位收益 | 90%区间 | 置信度 | 质量 |",
            "|---|---|---|---:|---:|---|---:|---|",
        ])
        for forecast in record["forecasts"]:
            if forecast.get("abstain"):
                lines.append(
                    f"| {_md(forecast.get('horizon'))} | {_md(forecast.get('time_range'))} "
                    f"| 弃权 | — | — | — | {_pct((forecast.get('confidence') or 0) * 100, 0)} "
                    f"| {_md(forecast.get('quality'))} |"
                )
            else:
                quantiles = forecast.get("quantiles") or {}
                interval = f"{quantiles.get('p05'):+.2f}% ~ {quantiles.get('p95'):+.2f}%" if quantiles.get("p05") is not None and quantiles.get("p95") is not None else "—"
                lines.append(
                    f"| {_md(forecast.get('horizon'))} | {_md(forecast.get('time_range'))} "
                    f"| {_md(forecast.get('direction'))} "
                    f"| {_pct((forecast.get('probability_up') or 0) * 100, 0)}/"
                    f"{_pct((forecast.get('probability_flat') or 0) * 100, 0)}/"
                    f"{_pct((forecast.get('probability_down') or 0) * 100, 0)} "
                    f"| {_pct(forecast.get('median_return_pct'), 2)} | {interval} "
                    f"| {_pct((forecast.get('confidence') or 0) * 100, 0)} | {_md(forecast.get('quality'))} |"
                )
        lines.append("")
        for forecast in record["forecasts"]:
            lines.append(f"- **{forecast.get('horizon')} 置信度说明**：{forecast.get('confidence_explanation') or '—'}")
            for warning in forecast.get("warnings") or []:
                lines.append(f"  - 风险提示：{_md(warning)}")
            for assumption in forecast.get("assumptions") or []:
                lines.append(f"  - 预测假设：{_md(assumption)}")
        lines.append("")
    if record.get("evidence"):
        lines.extend(["## 证据链", "",
                      "| ID | 类型 | 来源 | 观测时间 | 质量 | 证据 |",
                      "|---|---|---|---|---|---|"])
        for item in record["evidence"]:
            lines.append(
                f"| {_md(item.get('evidence_id'))} | {_md(item.get('kind'))} | {_md(item.get('source'))} "
                f"| {_md(item.get('observed_at'))} | {_md(item.get('quality'))} | {_md(item.get('value'))} |"
            )
        lines.append("")
    lines.extend(["---", "", "## 免责声明", "", f"> {record.get('disclaimer') or DISCLAIMER}"])
    return "\n".join(lines)


__all__ = [
    "SHARE_SCHEMA_VERSION",
    "ROLES",
    "VISIBILITIES",
    "STATUSES",
    "ShareError",
    "ShareValidationError",
    "ShareNotFoundError",
    "SharePermissionError",
    "ShareConflictError",
    "default_share_store",
    "default_actor_id",
    "normalize_share_payload",
    "share_to_markdown",
    "ShareStore",
]
