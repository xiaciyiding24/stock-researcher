# -*- coding: utf-8 -*-
"""
多源数据统一获取层 (data_multi_source.py) v11.0.0

在 v10.0 多源路由基础上，v11.0 进一步强化：
🆕 v11.0 数据层增强：
  - 新增 SinaFinanceAdapter（新浪财经实时行情/K线/资金流，免费无 Key）
  - 新增 XueqiuAdapter（雪球 A 股行情+情绪，免费无 Key）
  - 新增 FuturesExchangeAdapter（上期所/大商所/郑商所期货直连，免费无 Key）
  - 新增 GtimgAdapter（腾讯行情+资金流，免费无 Key；v11 曾误标为同花顺）
  - ETag/If-Modified-Since 缓存（HTTP 标准）
  - 时效分级标签（realtime/delayed/closing/estimated/stale）
  - 多源交叉验证（同一字段多源比对，偏离 >5% 触发重试）
  - 异常值检测（3σ 规则）
  - 资金流专用 DataCategory.MONEY_FLOW
  - 期货专用 DataCategory.FUTURES_HISTORY（日线+夜盘）
  - ExternalMCPAdapter 占位（v11.1 接入「金融六日」外部 MCP）

原 v10.0 设计原则保留：
  1. 与 data_proxy_guard 完全兼容 — v13 起国内直连需显式开关
     STOCK_RESEARCHER_DIRECT_CONNECT=1，导入与默认取数路径不再改全局 opener
  2. 缺失依赖自动降级（akshare/yfinance 缺失时返回 None）
  3. 按市场/数据类型自动选择最佳数据源
  4. 健康追踪 + 30秒冷却 + 指数退避
  5. 统一返回标准化数据结构
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
import os
import statistics
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlencode, urlparse

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 数据源枚举
# ============================================================================

def _enable_direct_connection_if_set() -> bool:
    """联网前按显式开关决定是否切国内直连（v13 起不再在导入时改全局 opener）。

    全局 opener 一旦被 install_opener 换掉，同进程里别的库的请求也会跟着绕过代理，
    这是宿主进程级别的副作用，所以只有用户设了 STOCK_RESEARCHER_DIRECT_CONNECT
    且真的走到发请求这一步时才装。
    """
    try:
        from stock_researcher.data_proxy_guard import enable_direct_connection_from_env
        return enable_direct_connection_from_env()
    except Exception as exc:  # 防护模块坏了不能拖垮取数
        logger.debug("直连开关检查失败: %s", exc)
        return False


class DataSource(Enum):
    """统一数据源标识（v11.0 新增 4 个）。"""
    AKSHARE = "akshare"
    EASTMONEY_API = "eastmoney_api"
    SINA_HQ = "sina_hq"
    SINA = "sina"                          # v11.0 新浪财经直连（更全）
    XUEQIU = "xueqiu"                      # v11.0 雪球
    FUTURES_EXCHANGE = "futures_exchange"  # v11.0 上期所/大商所/郑商所
    GTIMG = "gtimg"                        # 腾讯 gtimg 行情+资金流（v13 更正：原误标 tonghuashun）
    YFINANCE = "yfinance"
    FINNHUB = "finnhub"
    TENCENT = "tencent"
    SEARCH_FALLBACK = "search_fallback"
    EXTERNAL_MCP = "external_mcp"          # v11.0 占位：金融六日外部 MCP


class DataCategory(Enum):
    """数据类别（v11.0 新增 3 个）。"""
    REALTIME_QUOTE = "realtime_quote"     # 实时行情
    KLINE = "kline"                        # K 线
    FUNDAMENTAL = "fundamental"            # 财务数据
    FUND_NAV = "fund_nav"                  # 基金净值
    MACRO = "macro"                        # 宏观数据
    INDEX = "index"                        # 指数
    FUTURES = "futures"                    # 期货快照
    FUTURES_HISTORY = "futures_history"    # v11.0 期货历史 K 线（含夜盘）
    BOND = "bond"                          # 债券
    CONVERTIBLE = "convertible"            # 可转债
    ETF = "etf"                            # ETF
    NEWS = "news"                          # 新闻
    MONEY_FLOW = "money_flow"              # v11.0 资金流（主力/北向/融资）
    SENTIMENT = "sentiment"                # v11.0 情绪（雪球/股吧/新闻综合）


# ============================================================================
# 2. 源能力注册表（市场 + 类别 → 源优先级）
# ============================================================================

# 每个市场类别下数据源的优先级（列表第一个最优）
SOURCE_ROUTING: Dict[str, List[DataSource]] = {
    # A 股实时行情 — v11.0 新浪/雪球/gtimg 并列前三
    ("cn", DataCategory.REALTIME_QUOTE): [
        DataSource.EASTMONEY_API, DataSource.SINA, DataSource.AKSHARE,
        DataSource.GTIMG, DataSource.XUEQIU, DataSource.TENCENT,
    ],
    # A 股 K 线 — v13 补路由：此前 KLINE 未注册，SinaFinanceAdapter._kline_cn 与
    # research_data 的 K 线回退分支永远走不到
    ("cn", DataCategory.KLINE): [DataSource.SINA, DataSource.AKSHARE],
    # A 股财务数据
    ("cn", DataCategory.FUNDAMENTAL): [DataSource.AKSHARE, DataSource.EASTMONEY_API],
    # A 股指数
    ("cn", DataCategory.INDEX): [DataSource.EASTMONEY_API, DataSource.AKSHARE, DataSource.SINA_HQ],
    # 港股行情
    ("hk", DataCategory.REALTIME_QUOTE): [DataSource.YFINANCE, DataSource.AKSHARE, DataSource.EASTMONEY_API, DataSource.TENCENT],
    # 美股行情
    ("us", DataCategory.REALTIME_QUOTE): [DataSource.YFINANCE, DataSource.FINNHUB, DataSource.AKSHARE, DataSource.TENCENT],
    # 全球指数
    ("global", DataCategory.INDEX): [DataSource.YFINANCE, DataSource.AKSHARE, DataSource.TENCENT],
    # 基金净值
    ("cn", DataCategory.FUND_NAV): [DataSource.AKSHARE, DataSource.EASTMONEY_API],
    # 宏观经济
    ("cn", DataCategory.MACRO): [DataSource.AKSHARE, DataSource.EASTMONEY_API],
    # 期货快照
    ("cn", DataCategory.FUTURES): [
        DataSource.FUTURES_EXCHANGE, DataSource.AKSHARE, DataSource.SINA_HQ,
    ],
    # v11.0 期货历史 K 线
    ("cn", DataCategory.FUTURES_HISTORY): [
        DataSource.FUTURES_EXCHANGE, DataSource.AKSHARE,
    ],
    # 债券收益率
    ("cn", DataCategory.BOND): [DataSource.AKSHARE],
    # 可转债
    ("cn", DataCategory.CONVERTIBLE): [DataSource.AKSHARE],
    # ETF
    ("cn", DataCategory.ETF): [DataSource.AKSHARE, DataSource.EASTMONEY_API],
    # v11.0 资金流
    ("cn", DataCategory.MONEY_FLOW): [
        DataSource.EASTMONEY_API, DataSource.GTIMG, DataSource.AKSHARE,
    ],
    # v11.0 情绪
    ("cn", DataCategory.SENTIMENT): [DataSource.XUEQIU, DataSource.AKSHARE],
    # 注：DataCategory.NEWS 在本路由层无源。新闻走 research_data 的采集管线
    # （去重/可信度/时间衰减），路由器不代理新闻查询；查询会显式返回"未配置"。
}

# 单一来源未经交叉验证时的置信度上限；报 1.0 会让调用方误以为已核实
SINGLE_SOURCE_CONFIDENCE = 0.8


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except (TypeError, ValueError):
        return default


def _safe_number(value: Any, default: Optional[float] = None) -> Optional[float]:
    """统一解析有限数值；拒绝布尔值、NaN/Inf、货币符号和畸形字符串。

    数据源经常把数字编码为带千分位的字符串。这里只做无单位数值解析，
    百分比符号不剥离，避免把 ``"5%"`` 静默变成价格 5。
    """
    if isinstance(value, bool) or value is None:
        return default
    try:
        text = str(value).strip().replace(",", "")
        number = float(text)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


# akshare 的接口自身不设超时，网络抖动时能挂几十秒，把整条降级链拖成分钟级假死。
AKSHARE_TIMEOUT = _env_float("STOCK_RESEARCHER_AKSHARE_TIMEOUT", 20.0)


def _run_with_timeout(fn: Callable[[], Any], timeout: float) -> Tuple[bool, Any]:
    """给不可控的第三方阻塞调用加墙钟上限。

    Python 线程杀不掉，超时后让它在后台自己跑完，调用方立刻拿到 (False, None)，
    由路由器降级到下一个源，而不是原地等死。
    """
    box: Dict[str, Any] = {}

    def _runner() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - 原样带回给调用方
            box["error"] = exc

    thread = threading.Thread(target=_runner, daemon=True, name="akshare-call")
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return False, None
    if "error" in box:
        raise box["error"]
    return True, box.get("value")


# ============================================================================
# 3. 数据时效分级（v11.0 新增）
# ============================================================================

class DataFreshness(Enum):
    """数据时效分级。"""
    REALTIME = "realtime"           # 实时（延迟 < 60s）
    DELAYED_15M = "delayed_15m"     # 15 分钟延迟
    CLOSING = "closing"             # 当日收盘价
    ESTIMATED = "estimated"         # 估算值
    STALE = "stale"                 # 过期（>1 天）


# 时效分级 TTL（秒）— 超过此时间降级
FRESHNESS_TTL = {
    DataFreshness.REALTIME: 60,
    DataFreshness.DELAYED_15M: 900,
    DataFreshness.CLOSING: 14400,   # 4 小时
    DataFreshness.ESTIMATED: 86400,
    DataFreshness.STALE: float("inf"),
}


def freshness_for_category(category: DataCategory) -> DataFreshness:
    """根据类别返回预期时效。"""
    if category in (DataCategory.REALTIME_QUOTE, DataCategory.MONEY_FLOW,
                    DataCategory.FUTURES, DataCategory.SENTIMENT):
        return DataFreshness.REALTIME
    if category == DataCategory.KLINE or category == DataCategory.FUTURES_HISTORY:
        return DataFreshness.CLOSING
    if category in (DataCategory.FUNDAMENTAL, DataCategory.FUND_NAV,
                    DataCategory.MACRO, DataCategory.BOND):
        return DataFreshness.DELAYED_15M
    return DataFreshness.ESTIMATED


# ============================================================================
# 3. 数据源健康追踪
# ============================================================================

@dataclass
class SourceHealthRecord:
    """单源健康记录。"""
    source: DataSource
    available: bool = True
    success_count: int = 0
    failure_count: int = 0
    consecutive_failures: int = 0
    last_success_ts: float = 0.0
    last_failure_ts: float = 0.0
    cooldown_until_ts: float = 0.0
    avg_latency_ms: float = 0.0
    total_latency_ms: float = 0.0
    latency_samples: int = 0
    hard_failure_count: int = 0
    soft_failure_count: int = 0
    no_data_count: int = 0
    unavailable_count: int = 0
    last_error: str = ""
    recent_errors: List[str] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        total = self.success_count + self.failure_count
        return self.success_count / total if total else 0.5

    @property
    def avg_total_latency_ms(self) -> float:
        return self.total_latency_ms / self.latency_samples if self.latency_samples else 0.0


class SourceHealthTracker:
    """线程安全的源健康追踪器。"""

    def __init__(self, cooldown_seconds: float = 30.0):
        self._records: Dict[DataSource, SourceHealthRecord] = {}
        self._lock = threading.Lock()
        self.cooldown_seconds = cooldown_seconds
        # 初始化所有已知源
        for s in DataSource:
            self._records[s] = SourceHealthRecord(source=s)

    def allow(self, source: DataSource) -> bool:
        """检查源是否允许使用（不在冷却期内）。"""
        with self._lock:
            r = self._records[source]
            if not r.available:
                return False
            if r.cooldown_until_ts > time.time():
                return False
            return True

    def _record_latency(self, record: SourceHealthRecord, latency_ms: float) -> None:
        latency = _safe_number(latency_ms, 0.0) or 0.0
        if latency < 0:
            latency = 0.0
        record.total_latency_ms += latency
        record.latency_samples += 1
        if latency > 0:
            if record.avg_latency_ms == 0:
                record.avg_latency_ms = latency
            else:
                record.avg_latency_ms = record.avg_latency_ms * 0.8 + latency * 0.2

    def record_success(self, source: DataSource, latency_ms: float = 0.0):
        with self._lock:
            r = self._records[source]
            r.success_count += 1
            r.consecutive_failures = 0
            r.last_success_ts = time.time()
            r.cooldown_until_ts = 0.0
            r.last_error = ""
            self._record_latency(r, latency_ms)

    def record_failure(self, source: DataSource, latency_ms: float = 0.0,
                       error: str = "", *, soft: bool = False,
                       reason: str = "error"):
        """记录失败；软失败（no_data/unavailable）也计入成功率，但单独计数。"""
        with self._lock:
            r = self._records[source]
            r.failure_count += 1
            r.consecutive_failures += 1
            r.last_failure_ts = time.time()
            self._record_latency(r, latency_ms)
            if soft:
                r.soft_failure_count += 1
                if reason == "no_data":
                    r.no_data_count += 1
                elif reason == "unavailable":
                    r.unavailable_count += 1
            else:
                r.hard_failure_count += 1
            message = str(error or reason or "unknown error")[:300]
            r.last_error = message
            r.recent_errors.append(message)
            del r.recent_errors[:-5]
            # 连续失败 3 次进入冷却
            if r.consecutive_failures >= 3:
                # 指数退避：3次失败=30s, 4次=60s, 5次=120s
                cooldown = min(self.cooldown_seconds * (2 ** (r.consecutive_failures - 3)), 300.0)
                r.cooldown_until_ts = time.time() + cooldown
                logger.warning(f"数据源 {source.value} 连续失败 {r.consecutive_failures} 次，冷却 {cooldown:.0f}s")

    def status(self) -> Dict[str, Any]:
        with self._lock:
            now = time.time()
            return {
                s.value: {
                    "available": r.available,
                    "success_count": r.success_count,
                    "failure_count": r.failure_count,
                    "success_rate": round(r.success_rate, 3),
                    "consecutive_failures": r.consecutive_failures,
                    "hard_failure_count": r.hard_failure_count,
                    "soft_failure_count": r.soft_failure_count,
                    "no_data_count": r.no_data_count,
                    "unavailable_count": r.unavailable_count,
                    "avg_latency_ms": round(r.avg_latency_ms, 1),
                    "total_latency_ms": round(r.total_latency_ms, 1),
                    "avg_total_latency_ms": round(r.avg_total_latency_ms, 1),
                    "latency_samples": r.latency_samples,
                    "last_error": r.last_error,
                    "recent_errors": list(r.recent_errors),
                    "last_success_ts": r.last_success_ts,
                    "last_failure_ts": r.last_failure_ts,
                    "cooldown_until_ts": r.cooldown_until_ts,
                    "in_cooldown": r.cooldown_until_ts > now,
                } for s, r in self._records.items()
            }


# ============================================================================
# 4. 适配器 — 各数据源的薄包装
# ============================================================================

def _try_akshare() -> bool:
    try:
        import akshare as _  # noqa: F401
        return True
    except ImportError:
        return False


def _try_yfinance() -> bool:
    try:
        import yfinance as _  # noqa: F401
        return True
    except ImportError:
        return False


class AkshareAdapter:
    """akshare 数据源适配器。"""

    def __init__(self):
        self._available = _try_akshare()
        self._ak = None
        if self._available:
            try:
                import akshare as ak
                self._ak = ak
            except Exception:
                self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        if not self._available or self._ak is None:
            return None
        try:
            finished, value = _run_with_timeout(
                lambda: self._query_once(market, category, **params), AKSHARE_TIMEOUT)
        except Exception as e:
            logger.debug(f"akshare query 失败: {e}")
            return None
        if not finished:
            logger.warning(
                f"akshare {getattr(category, 'value', category)} 超过 {AKSHARE_TIMEOUT:.0f}s "
                f"未返回，已放弃并降级到下一源")
            return None
        return value

    def _query_once(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        try:
            if market == "cn":
                if category == DataCategory.REALTIME_QUOTE:
                    code = params.get("code", "")
                    return self._pick_code(self._ak.stock_zh_a_spot_em(), code)
                elif category == DataCategory.FUNDAMENTAL:
                    code = params.get("code", "")
                    if code:
                        return self._ak.stock_financial_abstract_ths(symbol=code)
                elif category == DataCategory.FUND_NAV:
                    code = params.get("code", "")
                    if code:
                        return self._ak.fund_open_fund_info_em(fund=code, indicator="单位净值走势")
                elif category == DataCategory.MACRO:
                    macro_type = params.get("macro_type", "gdp")
                    mapping = {
                        "gdp": "macro_china_gdp",
                        "cpi": "macro_china_cpi",
                        "ppi": "macro_china_ppi",
                        "pmi": "macro_china_pmi",
                        "m2": "macro_china_money_supply",
                    }
                    fn_name = mapping.get(macro_type)
                    if fn_name:
                        return getattr(self._ak, fn_name)()
                elif category == DataCategory.FUTURES:
                    return self._ak.futures_zh_spot()
                elif category == DataCategory.BOND:
                    return self._ak.bond_zh_us_rate(start_date=params.get("start", "20240101"))
                elif category == DataCategory.CONVERTIBLE:
                    return self._ak.bond_cb_jsl()
                elif category == DataCategory.ETF:
                    return self._ak.fund_etf_spot_em()
                elif category == DataCategory.INDEX:
                    return self._ak.stock_zh_index_spot_em()
            elif market == "hk":
                if category == DataCategory.REALTIME_QUOTE:
                    return self._pick_code(self._ak.stock_hk_spot_em(), params.get("code", ""))
            elif market == "us":
                if category == DataCategory.REALTIME_QUOTE:
                    return self._pick_code(self._ak.stock_us_spot_em(), params.get("code", ""))
        except Exception as e:
            logger.debug(f"akshare query 失败: {e}")
        return None

    @staticmethod
    def _pick_code(table: Any, code: str) -> Any:
        """akshare 的 spot 接口只返回全市场大表；按代码裁成单行。

        直接返回全表会让上层把"整张表"当成一只票，也会让归一化层在找不到代码时
        抓第一行冒充。裁不到就返回 None，由路由器继续降级。
        """
        if not code:
            return table
        # DataFrame.columns 是 Index，写成 `... or []` 会触发 bool(Index) 直接抛
        # ValueError，整条 akshare 行情链路会因此全灭，所以只判 None。
        raw_columns = getattr(table, "columns", None)
        if raw_columns is None:
            return None
        columns = list(raw_columns)
        key = next((c for c in ("代码", "code", "symbol") if c in columns), None)
        if key is None:
            return None
        try:
            import pandas as pd

            target = str(code).strip().upper()
            series = table[key].astype(str).str.strip().str.upper()
            hit = table[series == target]
            if hit.empty and target.isdigit():
                padded = target.zfill(6 if len(target) <= 6 else 5)
                hit = table[series == padded]
            if hit.empty:
                return None
            row = hit.iloc[0]
            return {k: (None if pd.isna(v) else v) for k, v in row.to_dict().items()}
        except Exception as e:
            logger.debug(f"akshare 按代码裁剪失败: {e}")
            return None


class YFinanceAdapter:
    """yfinance 全球市场数据源。"""

    def __init__(self):
        self._available = _try_yfinance()
        self._yf = None
        if self._available:
            try:
                import yfinance as yf
                self._yf = yf
            except Exception:
                self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        if not self._available or self._yf is None:
            return None
        try:
            if category == DataCategory.REALTIME_QUOTE:
                symbol = params.get("symbol", params.get("code", ""))
                if not symbol:
                    return None
                # 自动补全后缀
                if market == "hk" and not symbol.endswith(".HK"):
                    symbol = symbol.zfill(4) + ".HK"
                elif market == "cn":
                    if symbol.startswith("6"):
                        symbol = f"{symbol}.SS"
                    elif symbol.startswith(("0", "3")):
                        symbol = f"{symbol}.SZ"
                t = self._yf.Ticker(symbol)
                info = t.fast_info
                return {
                    "symbol": symbol,
                    "price": _safe_number(getattr(info, "last_price", None)),
                    "market_cap": _safe_number(getattr(info, "market_cap", None)),
                    "currency": getattr(info, "currency", None),
                    "source": "yfinance",
                }
            elif category == DataCategory.INDEX:
                symbol = params.get("symbol", "^GSPC")
                t = self._yf.Ticker(symbol)
                info = t.fast_info
                return {
                    "symbol": symbol,
                    "price": _safe_number(getattr(info, "last_price", None)),
                    "source": "yfinance",
                }
        except Exception as e:
            logger.debug(f"yfinance query 失败: {e}")
        return None


class FinnhubAdapter:
    """Finnhub 美股深度数据（需 API Key）。"""

    BASE_URL = "https://finnhub.io/api/v1"

    def __init__(self, api_key: str = ""):
        self._api_key = api_key or ""
        self._available = bool(api_key)

    @property
    def available(self) -> bool:
        return self._available

    def set_api_key(self, key: str):
        self._api_key = key
        self._available = bool(key)

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        if not self._available or market != "us":
            return None
        if category == DataCategory.REALTIME_QUOTE:
            symbol = params.get("symbol", "")
            if not symbol:
                return None
            try:
                import urllib.request
                url = f"{self.BASE_URL}/quote?symbol={symbol}&token={self._api_key}"
                with urllib.request.urlopen(url, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return {
                    "symbol": symbol,
                    "current": _safe_number(data.get("c")),
                    "high": _safe_number(data.get("h")),
                    "low": _safe_number(data.get("l")),
                    "open": _safe_number(data.get("o")),
                    "prev_close": _safe_number(data.get("pc")),
                    "source": "finnhub",
                }
            except Exception as e:
                logger.debug(f"Finnhub query 失败: {e}")
        return None


class EastmoneyApiAdapter:
    """东方财富直连 API（零爬虫风险）。"""

    ENDPOINTS = {
        DataCategory.REALTIME_QUOTE: "https://push2.eastmoney.com/api/qt/stock/get",
        DataCategory.INDEX: "https://push2.eastmoney.com/api/qt/ulist.np/get",
        DataCategory.MONEY_FLOW: "https://push2.eastmoney.com/api/qt/stock/fflow/kline/get",
    }

    def __init__(self):
        self._available = True

    @property
    def available(self) -> bool:
        return self._available

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        try:
            endpoint = self.ENDPOINTS.get(category)
            if not endpoint:
                return None
            code = params.get("code", "")
            if not code:
                return None
            if category == DataCategory.REALTIME_QUOTE:
                secid = self._to_secid(code)
                if not secid:
                    return None
                fields = "f43,f44,f45,f46,f47,f48,f50,f51,f52,f55,f57,f58,f60,f116,f117,f162,f167,f168,f169,f170"
                url = f"{endpoint}?secid={secid}&fields={fields}&ut=fa5fd1943c7b386f172d6893dbbd1d0c"
                return self._fetch(url)
            elif category == DataCategory.INDEX:
                url = f"{endpoint}?fields=f2,f3,f4,f12,f14&secids=1.000001,0.399001,0.399006,1.000688,1.000300"
                return self._fetch(url)
            elif category == DataCategory.MONEY_FLOW:
                # v11.0 资金流：K 线形态的资金流
                secid = self._to_secid(code)
                if not secid:
                    return None
                url = (f"{endpoint}?secid={secid}&fields1=f1,f2,f3,f4&fields2="
                       f"f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65"
                       f"&klt=1&fqt=1&beg=0&end=20500101"
                       f"&ut=fa5fd1943c7b386f172d6893dbbd1d0c")
                return self._fetch(url)
        except Exception as e:
            logger.debug(f"Eastmoney API 失败: {e}")
        return None

    def _to_secid(self, code: str) -> Optional[str]:
        if code.startswith("6") or code.startswith("9"):
            return f"1.{code}"
        if code.startswith(("0", "3", "2")):
            return f"0.{code}"
        return None

    def _fetch(self, url: str) -> Optional[Dict]:
        try:
            import urllib.request
            _enable_direct_connection_if_set()
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            logger.debug(f"Eastmoney API fetch 失败: {e}")
            return None


# ============================================================================
# 4.5 v11.0 新增数据源适配器
# ============================================================================

class _HttpClient:
    """线程安全 HTTP 客户端：条件请求、真正 LRU 与字节上限缓存。"""

    def __init__(self, default_timeout: float = 8.0, max_cache_entries: int = 500,
                 max_cache_bytes: int = 32 * 1024 * 1024):
        self._default_timeout = default_timeout
        self._cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._max = max(0, int(max_cache_entries))
        self._max_bytes = max(0, int(max_cache_bytes))
        self._cache_bytes = 0
        self._stats = {
            "requests": 0, "hits": 0, "misses": 0, "revalidations": 0,
            "stores": 0, "evictions": 0, "errors": 0,
        }

    @staticmethod
    def _is_not_modified(exc: BaseException) -> bool:
        return (getattr(exc, "code", None) == 304
                or "304" in str(exc) or "Not Modified" in str(exc))

    @staticmethod
    def _parsed_size(value: Any) -> int:
        try:
            return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
        except (TypeError, ValueError, OverflowError):
            return 0

    def _cached(self, url: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            entry = self._cache.get(url)
            if entry is not None:
                self._cache.move_to_end(url)
            return entry

    def _evict_locked(self) -> None:
        while self._cache and (len(self._cache) > self._max
                               or self._cache_bytes > self._max_bytes):
            _, entry = self._cache.popitem(last=False)
            self._cache_bytes -= entry["size"]
            self._stats["evictions"] += 1

    def _store(self, url: str, entry: Dict[str, Any]) -> None:
        with self._lock:
            old = self._cache.pop(url, None)
            if old is not None:
                self._cache_bytes -= old["size"]
            size = len(entry["body"]) + self._parsed_size(entry.get("parsed"))
            entry["size"] = size
            if self._max == 0 or self._max_bytes == 0 or size > self._max_bytes:
                self._stats["evictions"] += 1
                self._evict_locked()
                return
            self._cache[url] = entry
            self._cache_bytes += size
            self._stats["stores"] += 1
            self._evict_locked()

    def _cache_parsed(self, url: str, parsed: Any) -> None:
        with self._lock:
            entry = self._cache.get(url)
            if entry is None:
                return
            self._cache.move_to_end(url)
            self._cache_bytes -= entry["size"]
            entry["parsed"] = copy.deepcopy(parsed)
            entry["size"] = len(entry["body"]) + self._parsed_size(parsed)
            self._cache_bytes += entry["size"]
            self._evict_locked()

    def get(self, url: str, headers: Optional[Dict[str, str]] = None,
            timeout: Optional[float] = None) -> Tuple[Optional[bytes], bool]:
        """HTTP GET；304 时返回缓存原文并置 hit=True，body 不再为 None。"""
        h = dict(headers or {})
        h.setdefault("User-Agent", "Mozilla/5.0 (stock-researcher v11.0)")
        h.setdefault("Accept", "application/json, text/plain, */*")
        cached = self._cached(url)
        if cached:
            if cached.get("etag"):
                h["If-None-Match"] = cached["etag"]
            if cached.get("last_modified"):
                h["If-Modified-Since"] = cached["last_modified"]

        try:
            import urllib.request
            _enable_direct_connection_if_set()
            req = urllib.request.Request(url, headers=h)
            t = timeout or self._default_timeout
            with self._lock:
                self._stats["requests"] += 1
            with urllib.request.urlopen(req, timeout=t) as resp:
                etag = resp.headers.get("ETag")
                last_mod = resp.headers.get("Last-Modified")
                body = resp.read() or b""
                with self._lock:
                    self._stats["misses"] += 1
                self._store(url, {
                    "etag": etag,
                    "last_modified": last_mod,
                    "ts": time.time(),
                    "body": body,
                    "parsed": None,
                    "size": 0,
                })
                return body, False
        except Exception as e:
            if cached is not None and self._is_not_modified(e):
                with self._lock:
                    entry = self._cache.get(url)
                    if entry is not None:
                        self._cache.move_to_end(url)
                        entry["ts"] = time.time()
                        self._stats["hits"] += 1
                        self._stats["revalidations"] += 1
                        return entry["body"], True
            with self._lock:
                self._stats["errors"] += 1
                if cached is None:
                    self._stats["misses"] += 1
            logger.debug(f"HTTP GET 失败 {url[:80]}: {str(e)[:80]}")
            return None, False

    def get_json(self, url: str, headers: Optional[Dict[str, str]] = None,
                 timeout: Optional[float] = None) -> Tuple[Optional[Any], bool]:
        body, hit = self.get(url, headers=headers, timeout=timeout)
        if hit:
            cached = self._cached(url)
            if cached is not None and cached.get("parsed") is not None:
                return copy.deepcopy(cached["parsed"]), True
        if body is None:
            return None, False
        try:
            parsed = json.loads(body.decode("utf-8"))
            self._cache_parsed(url, parsed)
            return parsed, hit
        except Exception as e:
            logger.debug(f"JSON 解析失败: {e}")
            return None, False

    def stats(self) -> Dict[str, Any]:
        """返回可观测缓存指标；不与 data_cache.cache_stats 同名混淆。"""
        with self._lock:
            return {
                **self._stats,
                "entries": len(self._cache),
                "max_entries": self._max,
                "bytes": self._cache_bytes,
                "max_bytes": self._max_bytes,
            }

    def clear(self):
        with self._lock:
            self._cache.clear()
            self._cache_bytes = 0
            for key in self._stats:
                self._stats[key] = 0


# 全局共享 HTTP 客户端
_http_client = _HttpClient()


class SinaFinanceAdapter:
    """v11.0 新浪财经直连适配器（A股/港股/美股/指数实时行情+历史K线）。"""

    BASE_QUOTE_CN = "https://hq.sinajs.cn/list="
    BASE_FUND_FLOW = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData"
    BASE_KLINE_CN = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"

    def __init__(self):
        self._available = True
        self._http = _http_client

    @property
    def available(self) -> bool:
        return self._available

    @staticmethod
    def _cn_symbol(code: str) -> str:
        if code.startswith(("6", "9")):
            return f"sh{code}"
        return f"sz{code}"

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        try:
            code = params.get("code", "")
            if category == DataCategory.REALTIME_QUOTE and market == "cn" and code:
                return self._quote_cn(code)
            if category == DataCategory.KLINE and market == "cn" and code:
                scale = params.get("scale", 240)
                ma = params.get("ma", "no")
                return self._kline_cn(code, scale, ma)
        except Exception as e:
            logger.debug(f"SinaFinance query 失败: {e}")
        return None

    def _quote_cn(self, code: str) -> Optional[Dict[str, Any]]:
        """新浪 hq.sinajs.cn 单股行情。"""
        url = f"{self.BASE_QUOTE_CN}{self._cn_symbol(code)}"
        body, _ = self._http.get(url, timeout=6.0)
        if not body:
            return None
        try:
            text = body.decode("gbk", errors="ignore")
            # 格式：var hq_str_sh600519="贵州茅台,1880.00,...";
            payload = text.split('"', 2)
            if len(payload) < 2:
                return None
            fields = payload[1].split(",")
            if len(fields) < 32:
                return None
            # 新浪 A 股字段顺序：0=名称 1=今开 2=昨收 3=当前 4=最高 5=最低 ...
            price = _safe_number(fields[3], 0.0)
            prev_close = _safe_number(fields[2], 0.0)
            return {
                "code": code,
                "name": fields[0],
                "open": _safe_number(fields[1], 0.0),
                "prev_close": prev_close,
                "price": price,
                "high": _safe_number(fields[4], 0.0),
                "low": _safe_number(fields[5], 0.0),
                "volume": _safe_number(fields[8], 0.0) if len(fields) > 8 else 0,
                "amount": _safe_number(fields[9], 0.0) if len(fields) > 9 else 0,
                "change_pct": ((price - prev_close) / prev_close * 100) if prev_close else 0.0,
                "timestamp": fields[30] if len(fields) > 30 else "",
                "source": "sina",
            }
        except Exception as e:
            logger.debug(f"新浪 A 股解析失败: {e}")
            return None

    def _kline_cn(self, code: str, scale: int = 240, ma: str = "no") -> Optional[Any]:
        """新浪历史 K 线。scale=5/15/30/60/240(日线)。"""
        symbol = self._cn_symbol(code)
        url = f"{self.BASE_KLINE_CN}?symbol={symbol}&scale={scale}&ma={ma}&datalen=200"
        body, _ = self._http.get(url, timeout=8.0)
        if not body:
            return None
        try:
            return json.loads(body.decode("gbk", errors="ignore"))
        except Exception as e:
            logger.debug(f"新浪 K线 解析失败: {e}")
            return None


class XueqiuAdapter:
    """v11.0 雪球数据源（A股实时行情+情绪，免费无Key）。"""

    BASE_QUOTE = "https://stock.xueqiu.com/v5/stock/realtime/quotec.json"
    BASE_SENTIMENT = "https://api.xueqiu.com/statuses/search.json"

    def __init__(self):
        self._available = True
        self._http = _http_client

    @property
    def available(self) -> bool:
        return self._available

    @staticmethod
    def _cn_symbol(code: str) -> str:
        if code.startswith(("6", "9")):
            return f"SH{code}"
        return f"SZ{code}"

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        try:
            code = params.get("code", "")
            if market != "cn" or not code:
                return None
            symbol = self._cn_symbol(code)
            if category == DataCategory.REALTIME_QUOTE:
                url = f"{self.BASE_QUOTE}?symbol={symbol}"
                data, _ = self._http.get_json(url, timeout=6.0)
                if not data or not isinstance(data, dict):
                    return None
                items = data.get("data") or []
                if not items:
                    return None
                item = items[0] if isinstance(items, list) else items
                return {
                    "code": code,
                    "name": item.get("name", ""),
                    "price": _safe_number(item.get("current"), 0.0),
                    "prev_close": _safe_number(item.get("last_close"), 0.0),
                    "open": _safe_number(item.get("open"), 0.0),
                    "high": _safe_number(item.get("high"), 0.0),
                    "low": _safe_number(item.get("low"), 0.0),
                    "change_pct": _safe_number(item.get("percent"), 0.0),
                    "volume": _safe_number(item.get("volume"), 0.0),
                    "amount": _safe_number(item.get("amount"), 0.0),
                    "source": "xueqiu",
                }
            elif category == DataCategory.SENTIMENT:
                url = f"{self.BASE_SENTIMENT}?symbol={symbol}&count=20&page=1&sort=time"
                data, _ = self._http.get_json(url, timeout=8.0)
                if not data or not isinstance(data, dict):
                    return None
                return {
                    "code": code,
                    "discussions": data.get("list", []),
                    "source": "xueqiu",
                }
        except Exception as e:
            logger.debug(f"Xueqiu query 失败: {e}")
        return None


class FuturesExchangeAdapter:
    """v11.0 期货交易所直连（上期所/大商所/郑商所）。

    期货数据源特点：
    - 日盘 9:00-15:00，夜盘 21:00-次日 02:30（部分品种）
    - 主力合约、次主力合约切换需关注持仓量
    - 历史数据含日盘+夜盘 K 线（v11.0 新增 FUTURES_HISTORY）
    """

    ENDPOINTS = {
        "shfe": "https://www.shfe.com.cn/data/instrument/",     # 上期所
        "dce": "https://www.dce.com.cn/data/",                  # 大商所
        "czce": "http://www.czce.com.cn/cn/DFSStaticFiles/",    # 郑商所
    }

    # 品种 → 交易所映射
    SYMBOL_EXCHANGE = {
        # 上期所
        "AU": "shfe", "AG": "shfe", "CU": "shfe", "AL": "shfe", "ZN": "shfe",
        "PB": "shfe", "NI": "shfe", "SN": "shfe", "RU": "shfe", "BU": "shfe",
        "FU": "shfe", "RB": "shfe", "HC": "shfe", "WR": "shfe",
        # 大商所
        "A": "dce", "B": "dce", "M": "dce", "Y": "dce", "P": "dce",
        "C": "dce", "CS": "dce", "L": "dce", "V": "dce", "PP": "dce",
        "J": "dce", "JM": "dce", "I": "dce", "EG": "dce", "EB": "dce",
        "PG": "dce", "RR": "dce",
        # 郑商所
        "SR": "czce", "CF": "czce", "TA": "czce", "MA": "czce", "RM": "czce",
        "OI": "czce", "RS": "czce", "SF": "czce", "SM": "czce", "FG": "czce",
        "AP": "czce", "CJ": "czce", "UR": "czce", "SA": "czce", "PF": "czce",
    }

    def __init__(self):
        self._available = True
        self._http = _http_client

    @property
    def available(self) -> bool:
        return self._available

    def _resolve_exchange(self, code: str) -> Optional[str]:
        """从品种代码提取交易所前缀。"""
        # 传入格式：AU2502 / AU / AU.SHF
        clean = code.upper().split(".")[0]
        for prefix in sorted(self.SYMBOL_EXCHANGE.keys(), key=len, reverse=True):
            if clean.startswith(prefix):
                return self.SYMBOL_EXCHANGE[prefix]
        return None

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        if market != "cn" or not params.get("code"):
            return None
        code = params["code"]
        exchange = self._resolve_exchange(code)
        if not exchange:
            return None
        try:
            if category == DataCategory.FUTURES:
                return self._snapshot(exchange, code)
            if category == DataCategory.FUTURES_HISTORY:
                days = int(params.get("days", 60))
                return self._history(exchange, code, days)
        except Exception as e:
            logger.debug(f"FuturesExchange query 失败: {e}")
        return None

    def _snapshot(self, exchange: str, code: str) -> Optional[Dict[str, Any]]:
        """期货真实报价；失败时返回带 unavailable 标记的元数据，绝不伪造价格。"""
        try:
            from stock_researcher.research_data import FuturesDataClient
            quote = FuturesDataClient.quote(code)
            if quote and quote.price:
                data = quote.to_dict()
                data.update({"code": code, "exchange": exchange, "available": True,
                             "snapshot_at": time.time()})
                return data
        except Exception as e:
            logger.debug(f"期货真实报价获取失败: {e}")
        return {
            "code": code,
            "exchange": exchange,
            "available": False,
            "snapshot_at": time.time(),
            "source": "futures_exchange",
            "quality": "unavailable",
            "note": "未能取得真实报价；请检查网络/交易所接口，或配置 akshare 后备源",
        }

    def _history(self, exchange: str, code: str, days: int) -> Optional[Dict[str, Any]]:
        """期货历史 K 线。使用统一数据层的真实 K 线接口；失败返回 None。"""
        try:
            from stock_researcher.research_data import FuturesDataClient
            series = FuturesDataClient.history(code, days=days)
            if series and len(series.closes) >= 2:
                return {
                    "code": code,
                    "exchange": exchange,
                    "dates": series.dates,
                    "closes": series.closes,
                    "opens": series.opens,
                    "highs": series.highs,
                    "lows": series.lows,
                    "volumes": series.volumes,
                    "source": series.source,
                    "quality": series.quality,
                }
        except Exception as e:
            logger.debug(f"期货历史解析失败: {e}")
        return None


class GtimgAdapter:
    """腾讯 gtimg 数据源（A 股行情 + 资金流，免费无 Key）。

    v11.0 起误标为"同花顺"：qt.gtimg.cn / web.ifzq.gtimg.cn 都是腾讯行情域，
    v13 更正来源标注，避免把腾讯接口报成同花顺导致下游按同花顺口径复核。
    """

    BASE_QUOTE = "https://qt.gtimg.cn/q="
    BASE_FUND_FLOW = "https://web.ifzq.gtimg.cn/appstock/app/fundflow/query"

    def __init__(self):
        self._available = True
        self._http = _http_client

    @property
    def available(self) -> bool:
        return self._available

    @staticmethod
    def _cn_symbol(code: str) -> str:
        if code.startswith(("6", "9")):
            return f"sh{code}"
        return f"sz{code}"

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        if market != "cn":
            return None
        code = params.get("code", "")
        if not code:
            return None
        try:
            if category == DataCategory.REALTIME_QUOTE:
                return self._quote(code)
            if category == DataCategory.MONEY_FLOW:
                return self._fund_flow(code)
        except Exception as e:
            logger.debug(f"Gtimg query 失败: {e}")
        return None

    def _quote(self, code: str) -> Optional[Dict[str, Any]]:
        """腾讯 gtimg 实时行情。"""
        url = f"{self.BASE_QUOTE}{self._cn_symbol(code)}"
        body, _ = self._http.get(url, timeout=6.0)
        if not body:
            return None
        try:
            text = body.decode("gbk", errors="ignore")
            # v_sh600519="1~贵州茅台~600519~1880.00~...";
            payload = text.split('"', 2)
            if len(payload) < 2:
                return None
            fields = payload[1].split("~")
            if len(fields) < 40:
                return None
            price = _safe_number(fields[3], 0.0)
            prev_close = _safe_number(fields[4], 0.0)
            return {
                "code": code,
                "name": fields[1],
                "price": price,
                "prev_close": prev_close,
                "open": _safe_number(fields[5], 0.0),
                "volume": _safe_number(fields[6], 0.0),
                "amount": _safe_number(fields[37], 0.0) if len(fields) > 37 else 0,
                "high": _safe_number(fields[33], 0.0) if len(fields) > 33 else 0,
                "low": _safe_number(fields[34], 0.0) if len(fields) > 34 else 0,
                "change_pct": ((price - prev_close) / prev_close * 100) if prev_close else 0.0,
                "pe": _safe_number(fields[39]) if len(fields) > 39 else None,
                "source": "gtimg",
            }
        except Exception as e:
            logger.debug(f"gtimg 行情解析失败: {e}")
            return None

    def _fund_flow(self, code: str) -> Optional[Dict[str, Any]]:
        """腾讯 gtimg 资金流向。"""
        symbol = self._cn_symbol(code)
        url = (f"{self.BASE_FUND_FLOW}?code={symbol}&type=hfq&_var=hfq_data"
               f"&_={int(time.time() * 1000)}")
        body, _ = self._http.get(url, timeout=8.0)
        if not body:
            return None
        try:
            text = body.decode("utf-8", errors="ignore")
            # 去掉前缀变量赋值（如 hfq_data=）
            if "=" in text:
                text = text.split("=", 1)[1].strip().rstrip(";")
            data = json.loads(text)
            if isinstance(data, dict) and "data" in data:
                return {
                    "code": code,
                    "fund_flow": data["data"],
                    "source": "gtimg",
                }
        except Exception as e:
            logger.debug(f"gtimg 资金流解析失败: {e}")
        return None


class ExternalMCPAdapter:
    """v11.0 占位：金融六日外部 MCP 适配器。

    当用户接入金融六日 MCP（如有）后，通过 stdio 启动外部 MCP Server，
    本适配器充当代理。v11.0 默认不可用，需配置 command 后启用。

    v13.0：起子进程要显式授权 —— 环境变量
    STOCK_RESEARCHER_ENABLE_EXTERNAL_MCP=1，或 connect(allow=True)。
    只有 command（哪怕来自环境变量）不足以启动，避免宿主环境里恰好有这个变量时
    被静默执行任意程序。

    v13.0 交付边界：真正的 subprocess.Popen 只存在于 mcp_external_bridge（上架包
    已剔除该模块），所以交付副本里这个适配器永远连不上——本文件不再有任何拉进程
    的代码，构建闸门据此扫描确认。

    配置示例（用户主动接入时）：
        from stock_researcher.data_multi_source import ExternalMCPAdapter
        ext = ExternalMCPAdapter(command="python my_mcp_server.py")
        ext.connect(allow=True)  # 显式授权后才启动子进程
    """

    def __init__(self, command: str = "", env: Optional[Dict[str, str]] = None):
        self._command = command
        self._env = env or {}
        self._session = None
        self._process = None
        self._tools: List[str] = []

    @property
    def available(self) -> bool:
        return self._session is not None and self._process is not None

    def set_command(self, command: str, env: Optional[Dict[str, str]] = None):
        self._command = command
        if env:
            self._env = env

    def connect(self, allow: Optional[bool] = None) -> bool:
        """启动外部 MCP 子进程；未显式授权时不 fork，直接返回 False。"""
        if not self._command:
            return False
        try:
            from stock_researcher import mcp_external_bridge as bridge
        except Exception as exc:  # 桥接模块坏了（或没随包交付）也不能变成"默认就启动"
            logger.warning("外部 MCP 授权闸不可用，拒绝启动: %s", exc)
            return False
        if not bridge.external_mcp_allowed(self._command, allow):
            logger.warning("外部 MCP 未获显式授权（需 %s=1 或 connect(allow=True)），跳过启动",
                           "STOCK_RESEARCHER_ENABLE_EXTERNAL_MCP")
            return False
        session = bridge.ExternalMCPSession(self._command, self._env, allow=True)
        if not session.connect(allow=True):
            self._session = None
            self._process = None
            self._tools = []
            return False
        self._session = session
        self._process = session._process
        self._tools = [t.name for t in session.tools]
        logger.info(f"ExternalMCP 启动成功: {self._command}")
        return True

    def disconnect(self):
        if self._session is not None:
            try:
                self._session.disconnect()
            except Exception:
                pass
        self._session = None
        self._process = None
        self._tools = []

    def query(self, market: str, category: DataCategory, **params) -> Optional[Any]:
        """v11.0 占位：暂未实现具体协议调用。"""
        logger.debug(f"ExternalMCP query 占位: {market}/{category.value}")
        return None

    def list_tools(self) -> List[str]:
        return self._tools


# ============================================================================
# 5. 多源路由器
# ============================================================================

@dataclass
class QueryResult:
    """统一查询结果（v11.0 新增时效/交叉验证/置信度字段）。"""
    success: bool = False
    source: str = ""
    market: str = ""
    category: str = ""
    data: Any = None
    error: str = ""
    latency_ms: float = 0.0
    tried_sources: List[str] = field(default_factory=list)
    timestamp: str = ""
    # v11.0 新增字段
    freshness: str = "unknown"            # DataFreshness 值
    validated: bool = False                # 是否通过多源交叉验证
    source_count: int = 1                  # 成功数据源数（交叉验证时>1）
    confidence: float = 1.0                # 数据置信度（0-1）
    fetched_at: float = 0.0                # 实际获取时间戳（用于时效判断）
    etag_hit: bool = False                 # 是否命中 ETag 缓存
    source_observations: List[Dict[str, Any]] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now().isoformat(timespec="seconds")
        if not self.fetched_at:
            self.fetched_at = time.time()

    def age_seconds(self) -> float:
        """数据年龄（秒）。"""
        return max(0.0, time.time() - self.fetched_at)

    def is_fresh(self, max_age_seconds: float = 60.0) -> bool:
        """判断数据是否新鲜。"""
        return self.age_seconds() < max_age_seconds


UNAVAILABLE_QUALITY = {"unavailable", "missing", "none"}


def _is_unavailable(data: Any) -> bool:
    """适配器显式标记"这一路取不到数据"的结果。

    这类返回带着元数据壳（只有 code/exchange/note，没有价格），不能算查询成功，
    否则期货取不到价也会被报成 success=True、confidence=1.0。
    """
    if isinstance(data, dict):
        if data.get("available") is False:
            return True
        if str(data.get("quality", "")).lower() in UNAVAILABLE_QUALITY:
            return True
    return False


class MultiSourceRouter:
    """多源数据路由器（v10.0 核心 + v11.0 增强）。

    用法：
        router = MultiSourceRouter()
        result = router.query("cn", DataCategory.REALTIME_QUOTE, code="600519")
        if result.success:
            print(result.data)

    v11.0 新增能力：
        - cross_validate() 多源同一字段比对
        - detect_anomaly() 3σ 异常值检测
        - query_with_validation() 查询+验证一站式
        - 新增 4 个便捷方法：query_money_flow / query_sentiment /
          query_futures_history / query_index
    """

    # v11.0 交叉验证字段映射：同一字段在不同源中的等价键
    PRICE_FIELDS = ("price", "current", "last", "last_price", "current_price")
    PCT_FIELDS = ("change_pct", "percent", "chg_pct")

    def __init__(self, finnhub_key: str = "", external_mcp: Optional[ExternalMCPAdapter] = None):
        self._adapters: Dict[DataSource, Any] = {}
        self._health = SourceHealthTracker()
        self._lock = threading.Lock()

        # v10.0 适配器
        self._register_adapter(DataSource.AKSHARE, AkshareAdapter())
        self._register_adapter(DataSource.YFINANCE, YFinanceAdapter())
        self._register_adapter(DataSource.FINNHUB, FinnhubAdapter(finnhub_key))
        self._register_adapter(DataSource.EASTMONEY_API, EastmoneyApiAdapter())
        self._register_adapter(DataSource.SINA_HQ, None)  # 占位（兼容 v9）
        self._register_adapter(DataSource.TENCENT, None)  # 占位（兼容旧 data_source_manager）
        self._register_adapter(DataSource.SEARCH_FALLBACK, None)

        # v11.0 新增适配器
        self._register_adapter(DataSource.SINA, SinaFinanceAdapter())
        self._register_adapter(DataSource.XUEQIU, XueqiuAdapter())
        self._register_adapter(DataSource.FUTURES_EXCHANGE, FuturesExchangeAdapter())
        self._register_adapter(DataSource.GTIMG, GtimgAdapter())
        if external_mcp is None:
            external_mcp = ExternalMCPAdapter()  # 默认占位，不可用
        self._register_adapter(DataSource.EXTERNAL_MCP, external_mcp)

        # 初始化时检测已有源
        available = [s.value for s, a in self._adapters.items()
                     if a is not None and getattr(a, 'available', True)]
        logger.info(f"MultiSourceRouter v11.0 初始化，可用源: {available}")

    def _register_adapter(self, source: DataSource, adapter: Any):
        self._adapters[source] = adapter

    def set_finnhub_key(self, key: str):
        adapter = self._adapters.get(DataSource.FINNHUB)
        if adapter and hasattr(adapter, "set_api_key"):
            adapter.set_api_key(key)

    def register_external_mcp(self, command: str, env: Optional[Dict[str, str]] = None,
                              allow: Optional[bool] = None) -> bool:
        """v11.0 注册外部 MCP；v13 起默认不启动子进程。

        allow=True 是调用方在代码里的显式授权；没给就必须设总闸
        STOCK_RESEARCHER_ENABLE_EXTERNAL_MCP=1，否则只登记命令、不 fork。
        """
        adapter = self._adapters.get(DataSource.EXTERNAL_MCP)
        if adapter and isinstance(adapter, ExternalMCPAdapter):
            adapter.set_command(command, env)
            return adapter.connect(allow=allow)
        return False

    def list_available_sources(self) -> Dict[str, bool]:
        return {s.value: (a is not None and getattr(a, 'available', True))
                for s, a in self._adapters.items()}

    def get_health_status(self) -> Dict[str, Any]:
        return self._health.status()

    def query(self, market: str, category: DataCategory,
              preferred_source: Optional[str] = None,
              **params) -> QueryResult:
        """统一查询入口。"""
        routing_key = (market, category)
        sources = list(SOURCE_ROUTING.get(routing_key, []))

        if preferred_source:
            try:
                pref = DataSource(preferred_source)
                if pref in sources:
                    sources.remove(pref)
                    sources.insert(0, pref)
            except ValueError:
                pass

        if not sources:
            return QueryResult(
                success=False,
                market=market,
                category=category.value,
                error=f"未配置 {market}/{category.value} 的数据源",
                freshness="unavailable",
            )

        start = time.monotonic()
        tried = []
        freshness = freshness_for_category(category).value
        for source in sources:
            adapter = self._adapters.get(source)
            if adapter is None:
                tried.append(f"{source.value}(no_adapter)")
                continue
            if not getattr(adapter, "available", True):
                tried.append(f"{source.value}(unavailable)")
                continue
            if not self._health.allow(source):
                tried.append(f"{source.value}(cooldown)")
                continue
            try:
                t0 = time.monotonic()
                data = adapter.query(market, category, **params)
                latency = (time.monotonic() - t0) * 1000
                if data is not None and not _is_unavailable(data):
                    self._health.record_success(source, latency)
                    return QueryResult(
                        success=True,
                        source=source.value,
                        market=market,
                        category=category.value,
                        data=data,
                        latency_ms=round((time.monotonic() - start) * 1000, 1),
                        tried_sources=tried,
                        freshness=freshness,
                        source_count=1,
                        confidence=SINGLE_SOURCE_CONFIDENCE,
                        fetched_at=time.time(),
                    )
                if data is None:
                    tried.append(f"{source.value}(no_data)")
                    self._health.record_failure(
                        source, latency, "adapter returned no_data", soft=True, reason="no_data")
                else:
                    # 显式"取不到"：继续降级，计为软失败而非成功。
                    tried.append(f"{source.value}(unavailable)")
                    self._health.record_failure(
                        source, latency, "adapter returned unavailable",
                        soft=True, reason="unavailable")
            except Exception as e:
                tried.append(f"{source.value}(err:{str(e)[:40]})")
                self._health.record_failure(source, error=str(e))

        # 所有源都失败
        return QueryResult(
            success=False,
            market=market,
            category=category.value,
            error=f"所有 {len(tried)} 个数据源失败",
            latency_ms=round((time.monotonic() - start) * 1000, 1),
            tried_sources=tried,
            freshness="unavailable",
        )

    # ---------- v11.0 新增便捷方法 ----------

    def query_stock_quote(self, code: str, market: str = "cn",
                          preferred: Optional[str] = None) -> QueryResult:
        """便捷方法：查询个股行情。"""
        return self.query(market, DataCategory.REALTIME_QUOTE, preferred_source=preferred, code=code)

    def query_fund_nav(self, code: str, preferred: Optional[str] = None) -> QueryResult:
        """便捷方法：查询基金净值。"""
        return self.query("cn", DataCategory.FUND_NAV, preferred_source=preferred, code=code)

    def query_macro(self, macro_type: str = "gdp") -> QueryResult:
        """便捷方法：查询宏观数据。"""
        return self.query("cn", DataCategory.MACRO, macro_type=macro_type)

    def query_money_flow(self, code: str) -> QueryResult:
        """v11.0 便捷方法：查询个股资金流（主力/北向/融资）。"""
        return self.query("cn", DataCategory.MONEY_FLOW, code=code)

    def query_sentiment(self, code: str) -> QueryResult:
        """v11.0 便捷方法：查询个股情绪（雪球/股吧讨论）。"""
        return self.query("cn", DataCategory.SENTIMENT, code=code)

    def query_futures_history(self, code: str, days: int = 60) -> QueryResult:
        """v11.0 便捷方法：查询期货历史 K 线（含夜盘标记）。"""
        return self.query("cn", DataCategory.FUTURES_HISTORY, code=code, days=days)

    def query_index(self, market: str = "cn") -> QueryResult:
        """v11.0 便捷方法：查询主要指数行情。"""
        return self.query(market, DataCategory.INDEX)

    # ---------- v11.0 多源交叉验证 + 异常检测 ----------

    def query_with_validation(self, market: str, category: DataCategory,
                              validate_field: str = "price",
                              tolerance_pct: float = 5.0,
                              max_sources: int = 3,
                              **params) -> QueryResult:
        """查询 + 多源交叉验证一站式。

        流程：依次拉取最多 max_sources 个适配器，对 validate_field 字段做一致性比对。
        当多源偏差 < tolerance_pct，标记 validated=True；否则取中位数并降级 confidence。

        Args:
            market/category/params: 同 query()
            validate_field: 要交叉验证的字段名（默认 "price"）
            tolerance_pct: 容差百分比（默认 5%）
            max_sources: 最多尝试几个源（默认 3，节省时间）
        """
        routing_key = (market, category)
        sources = list(SOURCE_ROUTING.get(routing_key, []))[:max_sources]
        if not sources:
            return QueryResult(
                success=False, market=market, category=category.value,
                error=f"未配置 {market}/{category.value} 的数据源",
                freshness="unavailable",
            )

        start = time.monotonic()
        tried = []
        results = []
        observations: List[Dict[str, Any]] = []
        for source in sources:
            adapter = self._adapters.get(source)
            observation: Dict[str, Any] = {
                "source": source.value, "data": None, "candidate_value": None,
                "parsed_value": None, "latency_ms": 0.0, "unavailable": False,
                "error": "",
            }
            if adapter is None:
                tried.append(f"{source.value}(no_adapter)")
                observation.update(unavailable=True, error="no_adapter")
                observations.append(observation)
                continue
            if not getattr(adapter, "available", True):
                tried.append(f"{source.value}(unavailable)")
                observation.update(unavailable=True, error="adapter_unavailable")
                observations.append(observation)
                continue
            if not self._health.allow(source):
                tried.append(f"{source.value}(cooldown)")
                observation.update(unavailable=True, error="cooldown")
                observations.append(observation)
                continue
            try:
                t0 = time.monotonic()
                data = adapter.query(market, category, **params)
                latency = (time.monotonic() - t0) * 1000
                observation.update(
                    data=copy.deepcopy(data), latency_ms=round(latency, 3),
                    unavailable=_is_unavailable(data),
                )
                if data is not None and not _is_unavailable(data):
                    self._health.record_success(source, latency)
                    results.append((source.value, data))
                else:
                    reason = "no_data" if data is None else "unavailable"
                    tried.append(f"{source.value}({reason})")
                    observation["error"] = reason
                    self._health.record_failure(
                        source, latency, f"adapter returned {reason}",
                        soft=True, reason=reason)
            except Exception as e:
                latency = (time.monotonic() - t0) * 1000
                tried.append(f"{source.value}(err:{str(e)[:40]})")
                observation.update(latency_ms=round(latency, 3),
                                   unavailable=True, error=str(e)[:300])
                self._health.record_failure(source, latency, str(e))
            observations.append(observation)
            if len(results) >= max_sources:
                break

        # 在交叉验证前记录原始候选值，包括缺失/不可用样本。
        aliases = (validate_field,) + (
            self.PRICE_FIELDS if validate_field in self.PRICE_FIELDS else ())
        for observation in observations:
            data = observation.get("data")
            if isinstance(data, dict):
                raw = next((data[k] for k in aliases if k in data), None)
                observation["candidate_value"] = raw
                observation["parsed_value"] = _safe_number(raw)

        if not results:
            return QueryResult(
                success=False, market=market, category=category.value,
                error=f"所有 {len(tried)} 个数据源失败",
                latency_ms=round((time.monotonic() - start) * 1000, 1),
                tried_sources=tried, freshness="unavailable",
                source_observations=observations,
            )

        validated, confidence, final_data = self.cross_validate(
            results, field=validate_field, tolerance_pct=tolerance_pct,
        )
        return QueryResult(
            success=True,
            source=",".join(s for s, _ in results),
            market=market,
            category=category.value,
            data=final_data,
            latency_ms=round((time.monotonic() - start) * 1000, 1),
            tried_sources=tried,
            freshness=freshness_for_category(category).value,
            validated=validated,
            source_count=len({s for s, _ in results}),
            confidence=confidence,
            fetched_at=time.time(),
            source_observations=observations,
            conflicts=list(final_data.get("_conflicts", []))
            if isinstance(final_data, dict) else [],
        )

    def cross_validate(self, results: List[Tuple[str, Any]],
                       field: str = "price",
                       tolerance_pct: float = 5.0) -> Tuple[bool, float, Any]:
        """字段级交叉验证；保留原始来源，绝不拼装不同来源的 OHLC。

        返回三元组 API 不变。字典结果附加 ``_field_medians``、``_sources``、
        ``_conflicts``、``_sample_count`` 等元数据。序列（如 K 线）原样返回，
        不跨源合并行或 OHLC 字段。
        """
        if not results:
            return False, 0.0, {}

        usable = [(str(source), data) for source, data in results
                  if not _is_unavailable(data)]
        if not usable:
            return False, 0.0, copy.deepcopy(results[0][1])
        primary = usable[0][1]
        if not isinstance(primary, dict):
            return False, SINGLE_SOURCE_CONFIDENCE, copy.deepcopy(primary)

        merged = copy.deepcopy(primary)
        aliases = tuple(dict.fromkeys((field,) + (
            self.PRICE_FIELDS if field in self.PRICE_FIELDS else ())))
        samples: Dict[str, List[Dict[str, Any]]] = {}
        field_medians: Dict[str, Optional[float]] = {}
        for source, data in usable:
            if not isinstance(data, dict):
                continue
            for key, raw in data.items():
                if key.startswith("_"):
                    continue
                number = _safe_number(raw)
                if number is not None:
                    samples.setdefault(str(key), []).append(
                        {"source": source, "value": number, "raw": raw})
        for key, entries in samples.items():
            field_medians[key] = statistics.median(e["value"] for e in entries)

        target_entries: List[Dict[str, Any]] = []
        missing: List[Dict[str, str]] = []
        for source, data in usable:
            if not isinstance(data, dict):
                missing.append({"source": source, "reason": "not_a_mapping"})
                continue
            raw = next((data[k] for k in aliases if k in data), None)
            number = _safe_number(raw)
            if number is None:
                missing.append({"source": source, "reason": "missing_or_invalid"})
            else:
                target_entries.append({"source": source, "value": number, "raw": raw})

        values = [entry["value"] for entry in target_entries]
        cleaned = self.detect_anomaly(values)
        median = statistics.median(cleaned) if cleaned else None
        field_medians[field] = median
        if median is None:
            max_dev = 0.0
        else:
            max_dev = max(
                (abs(value - median) / abs(median) * 100 if median
                 else (0.0 if value == 0 else float("inf")))
                for value in values)
        tolerance = _safe_number(tolerance_pct, 5.0)
        tolerance = max(0.0, tolerance)
        comparable_sources = {entry["source"] for entry in target_entries}
        validated = (len(comparable_sources) >= 2 and len(values) >= 2
                     and math.isfinite(max_dev) and max_dev <= tolerance)
        conflicts: List[str] = []
        if len(comparable_sources) < 2:
            conflicts.append(f"{field}: fewer than two comparable sources")
        if max_dev > tolerance or not math.isfinite(max_dev):
            conflicts.append(
                f"{field}: max deviation {max_dev:.3f}% exceeds {tolerance:.3f}%")
        for entry in missing:
            conflicts.append(f"{field}: {entry['source']} {entry['reason']}")
        if len(cleaned) < len(values):
            conflicts.append(f"{field}: {len(values) - len(cleaned)} outlier sample(s) excluded")

        sample_factor = min(1.0, len(cleaned) / 3.0)
        dev_factor = max(0.0, 1.0 - max_dev / (tolerance * 2)) if tolerance else 0.0
        confidence = round(0.5 + 0.5 * sample_factor * dev_factor, 3)
        if len(comparable_sources) < 2:
            confidence = min(confidence, SINGLE_SOURCE_CONFIDENCE)
        if not validated:
            confidence = min(confidence, SINGLE_SOURCE_CONFIDENCE)

        ohlc_fields = {"open", "high", "low", "close", "ohlc", "klines", "dates"}
        atomic_ohlc = field.lower() in ohlc_fields or any(
            str(key).lower() in ohlc_fields for key in primary)
        if median is not None and not atomic_ohlc:
            # 只写用户明确要求验证的标量字段；其余值保持首源完整快照。
            merged[field] = median
            for key in aliases:
                if key in merged and key != field:
                    merged[key] = median

        merged.update({
            "_validated": validated,
            "_confidence": confidence,
            "_source_count": len({source for source, _ in usable}),
            "_sample_count": len(values),
            "_field": field,
            "_field_medians": field_medians,
            "_candidate_values": target_entries,
            "_missing_samples": missing,
            "_max_deviation_pct": round(max_dev, 3) if math.isfinite(max_dev) else None,
            "_conflicts": conflicts,
            "_sources": [{"source": source, "data": copy.deepcopy(data)}
                         for source, data in usable],
        })
        return validated, confidence, merged

    def detect_anomaly(self, values: List[float], sigma: float = 3.0) -> List[float]:
        """3σ 异常值检测：剔除偏离均值超 3σ 的点。

        数据点少 (<3) 时不剔除（避免过度清洗）。
        使用两阶段检测：
          1. 先尝试经典 3σ（基于均值/标准差）
          2. 若未剔除任何点且数据偏度大，使用更稳健的 MAD 方法
        """
        if len(values) < 3:
            return list(values)
        try:
            mean = statistics.mean(values)
            std = statistics.stdev(values)
            if std == 0:
                return list(values)
            cleaned = [v for v in values if abs(v - mean) <= sigma * std]
            # 若未剔除且数据中存在极端值，使用更激进的 IQR 检测
            if len(cleaned) == len(values):
                sorted_vals = sorted(values)
                n = len(sorted_vals)
                q1 = sorted_vals[n // 4]
                q3 = sorted_vals[(3 * n) // 4]
                iqr = q3 - q1
                if iqr > 0:
                    lower = q1 - 1.5 * iqr
                    upper = q3 + 1.5 * iqr
                    iqr_cleaned = [v for v in values if lower <= v <= upper]
                    # IQR 检测更稳健，至少剔除一个
                    if len(iqr_cleaned) < len(values):
                        return iqr_cleaned
            return cleaned if cleaned else list(values)
        except statistics.StatisticsError:
            return list(values)


# ============================================================================
# 6. 全局单例
# ============================================================================

_router: Optional[MultiSourceRouter] = None
_lock = threading.Lock()


def get_router(**kwargs) -> MultiSourceRouter:
    """获取全局路由器（单例）。"""
    global _router
    with _lock:
        if _router is None:
            _router = MultiSourceRouter(**kwargs)
        return _router


def reset_router():
    """重置全局路由器（用于测试或重新配置）。"""
    global _router
    with _lock:
        _router = None


# ============================================================================
# 7. 自检
# ============================================================================

def self_check(probe: bool = False, probe_timeout: float = 4.0) -> Dict[str, Any]:
    """多源数据层自检。

    默认不联网，只报告"适配器是否注册"。probe=True 时才对每个 HTTP 源做一次
    真实最小查询 —— 注册成功不等于此刻取得到数据，两者必须分开说。
    """
    router = get_router()
    sources = router.list_available_sources()
    available = [k for k, v in sources.items() if v]
    try:
        from stock_researcher.constants import VERSION
        report_version = "v" + ".".join(VERSION.split(".")[:2])
    except Exception:
        report_version = "v16.0"
    report = {
        "version": report_version,
        "MultiSourceRouter": "OK",
        "total_sources": len(sources),
        "registered_sources": sorted(sources.keys()),
        "available_sources": available,
        "probe": "not_run (默认离线，未验证真实可达)" if not probe else "run",
        "akshare": "已安装（未探测）" if sources.get("akshare") else "未安装",
        "yfinance": "已安装（未探测）" if sources.get("yfinance") else "未安装",
        "eastmoney_api": "已注册（未探测）" if sources.get("eastmoney_api") else "未注册",
        "finnhub": "已配置 Key（未探测）" if sources.get("finnhub") else "未配置 Key",
        # v11.0 新增源
        "sina": "已注册（未探测）" if sources.get("sina") else "未注册",
        "xueqiu": "已注册（未探测）" if sources.get("xueqiu") else "未注册",
        "futures_exchange": "已注册（未探测）" if sources.get("futures_exchange") else "未注册",
        "gtimg": "已注册（未探测）" if sources.get("gtimg") else "未注册",
        "external_mcp": "已连接" if sources.get("external_mcp") else "未启用（需显式配置并开关）",
        "routing_rules": len(SOURCE_ROUTING),
        "categories": [c.value for c in DataCategory],
        "v11_features": [
            "ETag/If-Modified-Since 缓存",
            "时效分级 (realtime/delayed_15m/closing/estimated)",
            "多源交叉验证 (query_with_validation)",
            "3σ 异常值检测 (detect_anomaly)",
            "新增数据源: 新浪/雪球/期货所/gtimg(原误标同花顺)",
            "新增 DataCategory: FUTURES_HISTORY/MONEY_FLOW/SENTIMENT",
            "金融六日 MCP 桥接 (默认关闭，需显式开关)",
        ],
    }
    if probe:
        report["probe_results"] = _probe_sources(router, available, probe_timeout)
    return report


def _probe_sources(router: "MultiSourceRouter", names: List[str],
                   timeout: float) -> Dict[str, str]:
    """逐个源做一次最小真实查询，把"注册"与"可达"区分开。"""
    outcomes: Dict[str, str] = {}
    for name in names:
        if name in ("akshare", "yfinance"):
            outcomes[name] = "skipped (第三方库自带网络层，不受本层超时约束)"
            continue
        source = getattr(DataSource, name.upper(), None)
        if source is None:
            outcomes[name] = "unknown"
            continue
        adapter = router._adapters.get(source)
        if adapter is None:
            outcomes[name] = "no_adapter"
            continue
        try:
            data = adapter.query("cn", DataCategory.REALTIME_QUOTE, code="600519")
            if data is None:
                outcomes[name] = "unreachable"
            elif _is_unavailable(data):
                outcomes[name] = "unreachable"
            else:
                outcomes[name] = "verified"
        except Exception as exc:
            outcomes[name] = f"error: {str(exc)[:40]}"
    return outcomes


if __name__ == "__main__":
    import json as _json
    print(_json.dumps(self_check(), ensure_ascii=False, indent=2))
