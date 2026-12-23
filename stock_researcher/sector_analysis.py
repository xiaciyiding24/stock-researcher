"""板块分析：板块概览、RPS 相对强度、宽度、离散度、主题概念、轮动、轮动周期与板块预测。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""

from __future__ import annotations


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_sectors.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 板块分析
# Sector Analysis
# 申万行业板块分析
# """

import time
from typing import Dict, List, Optional
from dataclasses import dataclass
from stock_researcher.data_market import MarketData


@dataclass
class SectorResult:
    """板块分析结果"""
    name: str
    code: str  # 板块代码
    stocks: List[str]  # 成分股

    # 行情
    avg_price: float = 0
    avg_change_pct: float = 0
    up_count: int = 0
    down_count: int = 0

    # 资金
    total_net_flow: float = 0  # 主力净流入(万)
    avg_turnover: float = 0

    # 评分
    score: float = 0
    signal: str = "中性"  # 强于大盘/弱于大盘/中性
    rotation_signal: str = "中性"  # 流入/流出/中性

    # v9.0 深度板块增量字段（默认空/0，向后兼容；由 RPS/宽度/离散度分析器填充）
    market: str = "cn"
    data_mode: str = "proxy"      # proxy | full
    rps_score: float = 0.0        # 相对强度 RPS（>0 强于基准）
    breadth_pct: float = 0.0      # %成分股在 MA20 之上
    cohesion: str = ""            # 齐涨/齐跌/分化/中性


class SectorAnalyzer:
    """
    板块分析器

    分析申万一级行业板块
    """

    # 申万一级行业板块（简化版代表股）
    SECTOR_MAP = {
        "银行": ["600036", "601318", "600016", "601166", "600000"],
        "非银金融": ["601601", "600837", "601628", "600030", "000166"],
        "房地产": ["600048", "001979", "600383", "600606", "000002"],
        "医药生物": ["600276", "000538", "600196", "300760", "301560"],
        "食品饮料": ["600519", "000858", "600887", "002304", "603288"],
        "汽车": ["600104", "002594", "000625", "601127", "600741"],
        "电子": ["000725", "002241", "603986", "688041", "002475"],
        "计算机": ["000977", "002230", "601360", "000661", "300033"],
        "通信": ["600570", "000063", "002312", "300498", "603019"],
        "传媒": ["002027", "300058", "603444", "300124", "002558"],
        "军工": ["600760", "000768", "601989", "600893", "002013"],
        "新能源": ["300750", "002594", "600900", "601012", "002466"],
        "化工": ["600309", "000792", "002601", "600989", "601216"],
        "有色金属": ["600111", "000333", "601899", "002460", "600547"],
        "机械设备": ["601669", "600031", "002352", "600585", "300124"],
    }

    # v6.0: 港股行业映射（恒生行业分类）
    HK_SECTOR_MAP = {
        "科技": ["00700", "09988", "03690", "01810", "09618", "09999", "09888", "02015"],
        "金融": ["00005", "00388", "01299", "02318", "02628", "03968", "01398", "00939"],
        "地产建筑": ["00016", "00017", "00688", "01109", "00101", "02007", "06098"],
        "消费": ["02020", "02331", "09633", "02313", "00291", "01876", "06862"],
        "能源": ["00883", "00857", "00386", "02899", "01347", "01088"],
        "医药": ["02269", "01177", "01801", "06185", "02162", "01093", "06160"],
        "汽车": ["01211", "00175", "02015", "09863", "09866", "02333"],
        "电信": ["00941", "00728", "00762", "00788"],
        "公用事业": ["00002", "00003", "00006", "00066", "01038"],
        "原材料": ["02899", "02600", "03993", "01208", "01818"],
        "工业": ["00669", "02338", "01138", "02018"],
    }

    # v6.0: 美股行业映射（GICS 11 大行业）
    US_SECTOR_MAP = {
        "信息技术": ["AAPL", "MSFT", "NVDA", "AVGO", "ORCL", "CRM", "ADBE", "CSCO"],
        "金融": ["JPM", "BAC", "WFC", "GS", "MS", "V", "MA", "AXP"],
        "医疗保健": ["JNJ", "UNH", "PFE", "ABBV", "MRK", "LLY", "TMO", "ABT"],
        "可选消费": ["AMZN", "TSLA", "HD", "MCD", "NKE", "SBUX", "LOW", "BKNG"],
        "必需消费": ["WMT", "PG", "KO", "PEP", "COST", "PM", "MDLZ"],
        "能源": ["XOM", "CVX", "COP", "SLB", "EOG", "MPC", "PSX", "OXY"],
        "工业": ["CAT", "GE", "BA", "UPS", "RTX", "HON", "LMT", "DE"],
        "通信服务": ["GOOGL", "META", "NFLX", "DIS", "T", "VZ", "TMUS"],
        "公用事业": ["NEE", "DUK", "SO", "D", "AEP", "EXC", "SRE", "XEL"],
        "房地产": ["PLD", "AMT", "CCI", "EQIX", "SPG", "PSA", "O", "WELL"],
        "原材料": ["LIN", "SHW", "APD", "ECL", "FCX", "NEM", "DOW", "NUE"],
    }

    # v6.0: 所有市场板块映射
    ALL_SECTOR_MAPS = {
        "cn": SECTOR_MAP,
        "hk": HK_SECTOR_MAP,
        "us": US_SECTOR_MAP,
    }

    def __init__(self):
        self.market = MarketData()

    def get_sector_map(self, market: str = "cn"):
        """获取指定市场的板块映射"""
        return self.ALL_SECTOR_MAPS.get(market, self.SECTOR_MAP)

    def get_all_sectors(self, market: str = "cn") -> List[str]:
        """获取指定市场的所有板块名称"""
        return list(self.get_sector_map(market).keys())

    def analyze_sector(self, sector_name: str, market: str = "cn") -> SectorResult:
        """
        分析单个板块

        Args:
            sector_name: 板块名称
            market: cn/hk/us（v9.0 修复：此前忽略该参数，恒用 A 股映射）

        Returns:
            SectorResult
        """
        sector_map = self.get_sector_map(market)
        codes = sector_map.get(sector_name, [])
        if not codes:
            return SectorResult(name=sector_name, code=sector_name, stocks=[], market=market)

        # 获取成分股行情
        rt_data = self.market.fetch_realtime(codes)

        if not rt_data:
            return SectorResult(name=sector_name, code=sector_name, stocks=codes, market=market)

        # 统计
        total_change = 0
        up_count = 0
        down_count = 0
        total_flow = 0
        total_turnover = 0

        for code, data in rt_data.items():
            price = data.get("price", 0)
            change = data.get("change_pct", 0)
            turnover = data.get("turnover", 0)
            net_flow = data.get("main_net_flow", 0)

            if price > 0:
                total_change += change
                if change > 0:
                    up_count += 1
                elif change < 0:
                    down_count += 1

            total_flow += net_flow
            total_turnover += turnover

        n = len(rt_data)
        avg_change = total_change / n if n > 0 else 0
        avg_turnover = total_turnover / n if n > 0 else 0

        # 板块评分
        score = 0
        if avg_change > 2:
            score = 20
        elif avg_change > 1:
            score = 10
        elif avg_change < -2:
            score = -20
        elif avg_change < -1:
            score = -10

        # 资金流向评分
        if total_flow > 50000:
            score += 10
        elif total_flow < -50000:
            score -= 10

        signal = "强于大盘" if score > 10 else ("弱于大盘" if score < -10 else "中性")

        return SectorResult(
            name=sector_name,
            code=sector_name,
            stocks=codes,
            market=market,
            avg_price=sum(d.get("price", 0) for d in rt_data.values()) / n if n > 0 else 0,
            avg_change_pct=round(avg_change, 2),
            up_count=up_count,
            down_count=down_count,
            total_net_flow=round(total_flow, 2),
            avg_turnover=round(avg_turnover, 2),
            score=round(score, 1),
            signal=signal,
            rotation_signal="流入" if total_flow > 0 else "流出" if total_flow < 0 else "中性"
        )

    def analyze_all_sectors(self, market: str = "cn") -> List[SectorResult]:
        """
        分析所有板块

        Args:
            market: cn/hk/us（v9.0 修复：此前恒用 A 股）

        Returns:
            List[SectorResult]
        """
        results = []
        for sector_name in self.get_sector_map(market).keys():
            result = self.analyze_sector(sector_name, market=market)
            results.append(result)
            time.sleep(0.3)
        return results

    def get_sector_ranking(self, market: str = "cn") -> List[SectorResult]:
        """
        获取板块强弱排名

        Args:
            market: cn/hk/us（v9.0 修复：此前恒用 A 股）

        Returns:
            List[SectorResult]: 按评分降序
        """
        results = self.analyze_all_sectors(market=market)
        results.sort(key=lambda x: x.score, reverse=True)
        return results

    def get_rotation_signal(self, market: str = "cn") -> Dict:
        """
        获取板块轮动信号

        Args:
            market: cn/hk/us（v9.0：支持多市场）

        Returns:
            Dict: 轮动分析结果
        """
        results = self.get_sector_ranking(market=market)

        # 资金流入最多的板块
        inflow_sectors = sorted(results, key=lambda x: x.total_net_flow, reverse=True)

        # 涨幅最大的板块
        up_sectors = sorted(results, key=lambda x: x.avg_change_pct, reverse=True)

        # 轮动判断
        rotation = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M"),
            "rankings": [
                {
                    "name": r.name,
                    "score": r.score,
                    "avg_change": r.avg_change_pct,
                    "net_flow": r.total_net_flow,
                    "signal": r.signal,
                    "rotation": r.rotation_signal
                }
                for r in results[:10]
            ],
            "top_inflow": [s.name for s in inflow_sectors[:3] if s.total_net_flow > 0],
            "top_up": [s.name for s in up_sectors[:3] if s.avg_change_pct > 0],
            "bottom_down": [s.name for s in results[-3:] if s.avg_change_pct < 0]
        }

        return rotation

    def print_analysis(self, results: List[SectorResult] = None):
        """打印板块分析结果"""
        if results is None:
            results = self.get_sector_ranking()

        print(f"\n{'='*80}")
        print(f"  板块分析报告  {time.strftime('%Y-%m-%d %H:%M')}")
        print(f"{'='*80}")
        print(f"{'板块':<10} {'平均涨跌':>8} {'上涨家数':>8} {'下跌家数':>8} {'主力净流入':>12} {'信号':<10} {'轮动'}")
        print(f"{'-'*80}")

        for r in results:
            arrow = "▲" if r.avg_change_pct > 0 else "▼" if r.avg_change_pct < 0 else "-"
            flow_arrow = "↑" if r.total_net_flow > 0 else "↓" if r.total_net_flow < 0 else "-"
            print(f"{r.name:<10} {arrow}{abs(r.avg_change_pct):>6.1f}% {r.up_count:>6} {r.down_count:>8} {flow_arrow}{abs(r.total_net_flow):>10.0f}万 {r.signal:<10} {r.rotation_signal}")

        print(f"{'='*80}")

        # 轮动信号
        inflow = [r.name for r in results[:5] if r.total_net_flow > 10000]
        outflow = [r.name for r in results[-3:] if r.total_net_flow < -5000]

        if inflow:
            print(f"资金流入板块: {', '.join(inflow)}")
        if outflow:
            print(f"资金流出板块: {', '.join(outflow)}")


# 便捷函数
def analyze_sector(sector_name: str) -> SectorResult:
    """分析单个板块"""
    analyzer = SectorAnalyzer()
    return analyzer.analyze_sector(sector_name)


def get_sector_rankings() -> List[SectorResult]:
    """获取板块排名"""
    analyzer = SectorAnalyzer()
    return analyzer.get_sector_ranking()


def get_rotation_signal() -> Dict:
    """获取轮动信号"""
    analyzer = SectorAnalyzer()
    return analyzer.get_rotation_signal()


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_relative_strength.py
# ══════════════════════════════════════════════════════════════════════════════
# """板块相对强度分析 (v9.0.0 新增)
# ================================
# 相对价格强度 RPS（Relative Price Strength）—— 板块轮动的核心指标。
#
# 现 v8.0 板块评分仅基于「当日平均涨跌幅」，无法识别中期强势/弱势板块。
# 本模块用成分股真实收盘价构造板块代理指数，相对基准（沪深300/恒生/标普500）
# 计算多周期相对强度 + Mansfield RPS 评级 + RS 趋势，输出 0-100 百分位排名。
#
# 设计要点：
# - 纯函数（build_proxy_from_closes / rs_ratio_series / mansfield_rps ...）
# 与数据获取分离，全部可离线单测（合成序列）。
# - 真实数据：成分股收盘价来自 MarketData.fetch_history（腾讯前复权日K）。
# - 混合策略：默认用板块代表篮子（real prices, data_mode="proxy"）；
# 支持注入 constituents_provider 返回更大成分股清单（data_mode="full"）。
# - 网络失败优雅降级：返回中性结果，绝不抛异常。
#
# 用法:
# from stock_researcher.sector_analysis_relative_strength import SectorRelativeStrength, relative_strength, rps_ranking
# rs = SectorRelativeStrength().relative_strength("新能源", market="cn")
# ranking = rps_ranking(market="cn", lookups=(20, 60))
# """

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from dataclasses import dataclass, field

# ── 各市场相对强度基准 ──────────────────────────────
# 板块强度必须相对「宽基基准指数」衡量才有意义
BENCHMARK = {
    "cn": {"code": "000300", "name": "沪深300", "prefix": "sh"},
    "hk": {"code": "100.HSI", "name": "恒生指数"},
    "us": {"code": "100.SPX", "name": "标普500"},
}


@dataclass
class RelativeStrengthResult:
    """板块相对强度结果"""
    sector: str
    benchmark: str = ""
    data_mode: str = "proxy"        # proxy(代表篮子) | full(全成分股) | index(官方行业指数)
    n_stocks: int = 0               # 实际纳入的成分股数
    series_len: int = 0             # 代理序列长度（交易日）

    rs_ratio: float = 1.0           # 最新 RS 比率（proxy/benchmark）
    rs_lookups: Dict[str, float] = field(default_factory=dict)  # {"5d":..,"20d":..} RS 区间收益
    rps_score: float = 0.0          # Mansfield RPS 原始分（0=与基准持平，>0 强于基准）
    rps_percentile: float = 50.0    # 0-100 横截面百分位（仅 ranking 时有意义）
    rps_rank: int = 0               # 横截面排名（1=最强，仅 ranking 时填）
    rs_trend: str = "中性"          # 上升/下降/中性（RS vs RS均线 + 斜率）
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


# ════════════════════════════════════════════════════════════
# 纯函数层（无副作用，可离线单测）
# ════════════════════════════════════════════════════════════
def _clean(values: Sequence[float]) -> List[float]:
    """过滤 None/非正数，返回 float 列表（价格须 > 0）。"""
    out = []
    for v in values:
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f) and f > 0:
            out.append(f)
    return out


def align_and_rebase(
    closes_by_code: Dict[str, Sequence[float]],
    weights: str = "equal",
) -> Tuple[List[float], int]:
    """把多只成分股收盘价对齐→重定基准 100→加权合成板块代理指数。

    Args:
        closes_by_code: {code: [closes]}；长度可不一致（按最短公共窗口从末端对齐）
        weights: "equal" 等权（默认）；"cap" 暂降级为等权（需市值，留扩展）

    Returns:
        (proxy_closes, n_stocks)；输入无效时返回 ([], 0)
    """
    cleaned = {c: _clean(v) for c, v in closes_by_code.items()}
    cleaned = {c: v for c, v in cleaned.items() if len(v) >= 2}
    if not cleaned:
        return [], 0

    min_len = min(len(v) for v in cleaned.values())
    if min_len < 2:
        return [], 0

    # 末端对齐：各序列取最后 min_len 个点
    series = {c: v[-min_len:] for c, v in cleaned.items()}
    n = len(series)

    # 重定基准：每只股票首点归一为 100
    rebased = {}
    for c, v in series.items():
        base = v[0]
        rebased[c] = [p / base * 100.0 for p in v]

    # 等权平均（cap 权重暂降级为等权）
    proxy = []
    for i in range(min_len):
        s = sum(rebased[c][i] for c in rebased)
        proxy.append(s / n)
    return proxy, n


def rs_ratio_series(proxy: Sequence[float], benchmark: Sequence[float]) -> List[float]:
    """逐点计算 RS = proxy / benchmark（按最短长度末端对齐）。"""
    p, b = _clean(proxy), _clean(benchmark)
    if not p or not b:
        return []
    m = min(len(p), len(b))
    p, b = p[-m:], b[-m:]
    return [p[i] / b[i] for i in range(m)]


def pct_change_over(series: Sequence[float], n: int) -> Optional[float]:
    """序列最后 n 期的收益率（series[-1]/series[-1-n] - 1）。数据不足返回 None。"""
    s = _clean(series)
    if n <= 0 or len(s) <= n or s[-1 - n] <= 0:
        return None
    return s[-1] / s[-1 - n] - 1.0


def sma(series: Sequence[float], n: int) -> Optional[float]:
    """最后 n 期算术均线。不足返回 None。"""
    s = _clean(series)
    if n <= 0 or len(s) < n:
        return None
    return sum(s[-n:]) / n


def slope_sign(series: Sequence[float], n: int = 10) -> float:
    """末段 n 期线性回归斜率符号与量级（>0 上升）。用最小二乘，纯 stdlib。

    n 自动收敛到 min(n, 序列长度)，序列不足 2 点返回 0。
    """
    s = _clean(series)
    if len(s) < 2:
        return 0.0
    n = min(n, len(s))
    if n < 2:
        return 0.0
    y = s[-n:]
    x = list(range(n))
    mean_x = sum(x) / n
    mean_y = sum(y) / n
    num = sum((x[i] - mean_x) * (y[i] - mean_y) for i in range(n))
    den = sum((x[i] - mean_x) ** 2 for i in range(n))
    if den == 0:
        return 0.0
    return num / den  # 原始斜率（价格量级）


def mansfield_rps(rs_series: Sequence[float], n: int = 126) -> Optional[float]:
    """Mansfield 相对强度评级：(RS[-1] / mean(RS[-n:]) - 1) * 100。

    > 0 表示强于基准（过去约半年均值之上），越大越强。数据不足返回 None。
    n 默认 126（约半年交易日）。
    """
    s = _clean(rs_series)
    if len(s) < max(n, 20) or n <= 0:
        # 数据不足时退用全部可用长度的均值
        if len(s) < 10:
            return None
        window = s
    else:
        window = s[-n:]
    mean_rs = sum(window) / len(window)
    if mean_rs <= 0:
        return None
    return (s[-1] / mean_rs - 1.0) * 100.0


def percentile_rank(value: float, population: Sequence[float]) -> float:
    """value 在 population 中的百分位（0-100，越高越强）。

    采用「竞争百分位」：最小值→0、最大值→100、中位→50，便于排名解读。
    相等值（并列）取其平均位次。空集返回 50（中性）。
    """
    pop = [float(v) for v in population if v is not None and math.isfinite(float(v))]
    n = len(pop)
    if n == 0:
        return 50.0
    if n == 1:
        return 50.0
    less = sum(1 for v in pop if v < value)
    equal = sum(1 for v in pop if v == value)
    avg_pos = less + (equal - 1) / 2.0   # 0 基平均位次
    return avg_pos / (n - 1) * 100.0


def rs_trend_label(rs_series: Sequence[float], ma_n: int = 20) -> str:
    """RS 趋势标签：RS 位于其均线上方且斜率向上 →「上升」，反之为「下降」，否则「中性」。"""
    s = _clean(rs_series)
    if len(s) < ma_n + 2:
        return "数据不足"
    ma = sma(s, ma_n)
    if ma is None:
        return "数据不足"
    slope = slope_sign(s, ma_n)
    above = s[-1] > ma
    below = s[-1] < ma
    if above and slope > 0:
        return "上升"
    if below and slope < 0:
        return "下降"
    return "中性"


# ════════════════════════════════════════════════════════════
# 数据接线层（联网，全部 try/except 降级）
# ════════════════════════════════════════════════════════════
class SectorRelativeStrength:
    """板块相对强度分析器。

    Args:
        constituents_provider: 可选回调 (sector, market) -> List[code]，
            返回该板块的成分股清单（用于 full 模式）。不传则用代表篮子。
    """

    LOOKUPS = (5, 20, 60, 120)

    def __init__(self, constituents_provider: Optional[Callable] = None):
        self._provider = constituents_provider

    # ── 成分股清单解析 ──
    def _resolve_constituents(self, sector: str, market: str) -> Tuple[List[str], str]:
        """返回 (codes, data_mode)。优先 provider → 代表篮子。"""
        if self._provider:
            try:
                codes = list(self._provider(sector, market) or [])
                if codes:
                    return codes, "full"
            except Exception:
                pass
        # 回退到既有代表篮子映射
        reps = self._representatives(sector, market)
        return reps, "proxy"

    @staticmethod
    def _representatives(sector: str, market: str) -> List[str]:
        """复用 sector_forecast / sectors 的代表股映射（real prices）。"""
        try:
            return list(SECTOR_REPRESENTATIVES.get(market, {}).get(sector, []))
        except Exception:
            pass
        try:
            return list(SectorAnalyzer.ALL_SECTOR_MAPS.get(market, {}).get(sector, []))
        except Exception:
            return []

    # ── 数据获取 ──
    def _fetch_closes(self, codes: List[str], days: int) -> Dict[str, List[float]]:
        """并发拉取成分股前复权日K收盘价（失败代码剔除）。"""
        if not codes:
            return {}
        try:
            from stock_researcher.data_batch import fetch_batch_concurrent
            from stock_researcher.data_market import MarketData
            md = MarketData()
            raw = fetch_batch_concurrent(
                md.fetch_history, codes, max_workers=5,
                sleep_between=0.2, days=days,
            )
            out = {}
            for c, v in raw.items():
                cl = (v or {}).get("closes", []) if isinstance(v, dict) else []
                if cl:
                    out[c] = [float(p) for p in cl if p is not None]
            return out
        except Exception:
            return {}

    def _fetch_benchmark_closes(self, market: str, days: int) -> List[float]:
        """拉取基准指数收盘价。cn→沪深300(腾讯日K)；hk/us→全球指数。"""
        try:
            if market == "cn":
                from stock_researcher.data_market import MarketData
                k = MarketData().fetch_history("000300", days=days, prefix="sh") or {}
                return [float(p) for p in k.get("closes", []) if p is not None]
            # hk / us / 其它：走全球指数 kline
            from stock_researcher.data_global_market import fetch_global_kline
            code = BENCHMARK.get(market, BENCHMARK["us"])["code"]
            kl = fetch_global_kline(f"idx:{code}", days=days) or []
            return [float(k.get("close", 0)) for k in kl
                    if isinstance(k, dict) and k.get("close")]
        except Exception:
            return []

    # ── 主分析 ──
    def relative_strength(
        self,
        sector: str,
        market: str = "cn",
        lookups: Sequence[int] = None,
        days: int = 130,
    ) -> RelativeStrengthResult:
        """计算单个板块相对基准的多周期相对强度。

        Args:
            sector: 板块名
            market: cn/hk/us
            lookups: RS 收益计算周期（交易日），默认 (5,20,60,120)
            days: 拉取历史天数（需 > max(lookups)，默认 130）
        """
        lookups = list(lookups) if lookups else list(self.LOOKUPS)
        max_lookup = max(lookups) if lookups else 20
        days = max(days, max_lookup + 30)

        codes, data_mode = self._resolve_constituents(sector, market)
        bench_cfg = BENCHMARK.get(market, BENCHMARK["us"])

        if not codes:
            return RelativeStrengthResult(
                sector=sector, benchmark=bench_cfg["name"],
                note="无成分股数据",
            )

        closes = self._fetch_closes(codes, days)
        bench = self._fetch_benchmark_closes(market, days)

        if not closes or len(bench) < 2:
            return RelativeStrengthResult(
                sector=sector, benchmark=bench_cfg["name"],
                n_stocks=len(closes), data_mode=data_mode,
                note="行情数据获取失败",
            )

        proxy, n_used = align_and_rebase(closes)
        rs = rs_ratio_series(proxy, bench)
        if len(rs) < 10:
            return RelativeStrengthResult(
                sector=sector, benchmark=bench_cfg["name"],
                data_mode=data_mode, n_stocks=n_used, series_len=len(rs),
                note="对齐后序列过短",
            )

        # 多周期 RS 收益
        rs_lookups = {}
        for lk in lookups:
            r = pct_change_over(rs, lk)
            if r is not None:
                rs_lookups[f"{lk}d"] = round(r * 100, 2)

        rps = mansfield_rps(rs)
        rps_val = rps if rps is not None else 0.0

        return RelativeStrengthResult(
            sector=sector,
            benchmark=bench_cfg["name"],
            data_mode=data_mode,
            n_stocks=n_used,
            series_len=len(rs),
            rs_ratio=round(rs[-1], 4),
            rs_lookups=rs_lookups,
            rps_score=round(rps_val, 2),
            rs_trend=rs_trend_label(rs),
            note=f"基于{n_used}只成分股/{len(rs)}日 vs {bench_cfg['name']}",
        )

    def rps_ranking(
        self,
        market: str = "cn",
        lookups: Sequence[int] = (20, 60),
        top_n: Optional[int] = None,
    ) -> List[RelativeStrengthResult]:
        """全市场板块 RPS 排名（按 Mansfield RPS 降序，附横截面百分位）。

        Args:
            market: cn/hk/us
            lookups: 传给 relative_strength 的周期
            top_n: 仅返回前 N（None=全部）
        """
        sectors = self._all_sector_names(market)
        results = []
        for name in sectors:
            try:
                r = self.relative_strength(name, market=market, lookups=lookups)
                results.append(r)
            except Exception:
                continue
            time.sleep(0.1)

        # 横截面百分位 + 排名
        pop = [r.rps_score for r in results]
        for r in results:
            r.rps_percentile = round(percentile_rank(r.rps_score, pop), 1)

        results.sort(key=lambda x: x.rps_score, reverse=True)
        for i, r in enumerate(results, 1):
            r.rps_rank = i

        return results[:top_n] if top_n else results

    @staticmethod
    def _all_sector_names(market: str) -> List[str]:
        try:
            return list(SECTOR_REPRESENTATIVES.get(market, {}).keys())
        except Exception:
            pass
        try:
            return list(SectorAnalyzer.ALL_SECTOR_MAPS.get(market, {}).keys())
        except Exception:
            return []

    # ── 报告 ──
    @staticmethod
    def format_ranking(results: List[RelativeStrengthResult], market: str = "cn") -> str:
        labels = {"cn": "A股", "hk": "港股", "us": "美股"}
        lines = [
            f"\n{'=' * 78}",
            f"  📈 {labels.get(market, market)}板块相对强度(RPS)排名 v9.0",
            f"  {time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"{'=' * 78}",
            f"  {'排名':<4}{'板块':<10}{'RPS':>7}{'百分位':>8}"
            f"{'20d':>8}{'60d':>8}  {'趋势':<6}{'数据'}",
            f"  {'-' * 72}",
        ]
        for r in results:
            d20 = r.rs_lookups.get("20d", 0)
            d60 = r.rs_lookups.get("60d", 0)
            lines.append(
                f"  {r.rps_rank:<4}{r.sector:<10}{r.rps_score:>+6.1f}"
                f"{r.rps_percentile:>7.0f}%{d20:>+7.1f}%{d60:>+7.1f}%  "
                f"{r.rs_trend:<6}{r.data_mode}"
            )
        lines.append(f"{'=' * 78}")
        return "\n".join(lines)


# ── 便捷函数 ──
def relative_strength(sector: str, market: str = "cn") -> RelativeStrengthResult:
    """便捷函数：单板块相对强度。"""
    return SectorRelativeStrength().relative_strength(sector, market=market)


def rps_ranking(market: str = "cn", top_n: Optional[int] = None) -> List[RelativeStrengthResult]:
    """便捷函数：全市场 RPS 排名。"""
    return SectorRelativeStrength().rps_ranking(market=market, top_n=top_n)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_breadth.py
# ══════════════════════════════════════════════════════════════════════════════
# """板块宽度分析 (v9.0.0 新增)
# ============================
# 市场/板块宽度（Breadth）—— 判断行情健康度的关键内含指标。
#
# 「指数在涨但只有少数权重股在涨」是典型的顶背离预警。宽度指标衡量
# 参与上涨的成分股比例，是识别真假牛市、顶/底的领先信号。
#
# 本模块计算：
# - % above MA：成分股现价在 MA20/MA50/MA200 之上的占比
# - 涨跌家数：近 N 期上涨/下跌成分股数
# - 新高/新低：创 N 日新高/新低的成分股数
# - Zweig 宽度推动：>%上穿 0.5 后快速升至 0.615 的强势确认信号
# - 宽度背离：价格创新高但宽度未创新高 → 顶背离预警
#
# 设计要点：纯函数离线可测 + 真实成分股收盘价 + 优雅降级。
#
# 用法:
# from stock_researcher.sector_analysis_breadth import SectorBreadth, analyze_breadth
# b = SectorBreadth().analyze("电子", market="cn")
# """

from typing import Dict, List, Optional, Sequence


@dataclass
class BreadthResult:
    """板块宽度结果"""
    sector: str
    data_mode: str = "proxy"
    n_stocks: int = 0

    pct_above_ma20: float = 0.0     # 0-100
    pct_above_ma50: float = 0.0
    pct_above_ma200: float = 0.0

    advancers: int = 0              # 近 lookback 期上涨家数
    decliners: int = 0              # 下跌家数
    ad_ratio: float = 0.0           # 涨跌比（adv/decl，decl=0 时取大数）

    new_highs_20: int = 0           # 创 20 日新高家数
    new_lows_20: int = 0            # 创 20 日新低
    new_highs_60: int = 0
    new_lows_60: int = 0

    breadth_thrust: bool = False    # Zweig 宽度推动触发
    divergence: str = "无"          # 无/顶背离/底背离（需 proxy 配合）
    health: str = "中性"            # 健康/过热/冰点/中性
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


def pct_above_ma(closes_by_code: Dict[str, Sequence[float]], ma_n: int) -> float:
    """计算成分股现价在 MA(ma_n) 之上的占比（0-100）。

    数据不足（序列短于 ma_n）的股票计入分母但不算「之上」。
    """
    if not closes_by_code:
        return 0.0
    above = 0
    total = 0
    for code, vals in closes_by_code.items():
        s = _clean(vals)
        if len(s) < 2:
            continue
        total += 1
        ma = sma(s, ma_n)
        if ma is not None and s[-1] > ma:
            above += 1
    return (above / total * 100.0) if total else 0.0


def adv_dec_counts(
    closes_by_code: Dict[str, Sequence[float]], lookback: int = 20,
) -> tuple:
    """近 lookback 期上涨/下跌成分股家数。"""
    adv = dec = 0
    for vals in closes_by_code.values():
        s = _clean(vals)
        if len(s) <= lookback or lookback <= 0:
            continue
        ret = s[-1] / s[-1 - lookback] - 1.0
        if ret > 0.0005:    # 忽略近似走平
            adv += 1
        elif ret < -0.0005:
            dec += 1
    return adv, dec


def new_highs_lows(
    closes_by_code: Dict[str, Sequence[float]], window: int = 20,
) -> tuple:
    """创 window 日新高 / 新低 的家数（现价 = window 内最高/最低）。"""
    hi = lo = 0
    for vals in closes_by_code.values():
        s = _clean(vals)
        if len(s) < window or window < 2:
            continue
        win = s[-window:]
        mx, mn = max(win), min(win)
        # 现价贴近极值（容差 1e-6）即计
        if abs(s[-1] - mx) < 1e-6:
            hi += 1
        if abs(s[-1] - mn) < 1e-6:
            lo += 1
    return hi, lo


def zweig_thrust_series(
    closes_by_code: Dict[str, Sequence[float]], ma_n: int = 20,
) -> List[float]:
    """逐日计算 %above_MA(ma_n) 序列（用于检测 Zweig 推动）。

    返回长度 = 公共窗口长度（末端对齐到最短）。计算成本随成分股数线性增长，
    建议仅在 full 模式或小篮子下调用。
    """
    cleaned = {c: _clean(v) for c, v in closes_by_code.items() if len(_clean(v)) >= ma_n + 2}
    if not cleaned:
        return []
    min_len = min(len(v) for v in cleaned.values())
    if min_len < ma_n + 2:
        return []
    codes = list(cleaned.keys())
    series = []
    # 从第 ma_n 个点起算（每个位置回看 ma_n）
    for i in range(ma_n, min_len):
        above = 0
        for c in codes:
            v = cleaned[c]
            ma = sum(v[i - ma_n + 1: i + 1]) / ma_n
            if v[i] > ma:
                above += 1
        series.append(above / len(codes))
    return series


def detect_thrust(pct_series: Sequence[float]) -> bool:
    """Zweig 宽度推动：%above_MA 序列在 10 期内由 ≤0.5 升至 ≥0.615。"""
    s = [float(x) for x in pct_series if x is not None]
    if len(s) < 2:
        return False
    window = s[-10:]
    start = window[0]
    return start <= 0.5 and max(window) >= 0.615


def health_label(pct_above_ma20: float, pct_above_ma50: float) -> str:
    """宽度健康度标签。"""
    avg = (pct_above_ma20 + pct_above_ma50) / 2.0
    if pct_above_ma20 >= 80:
        return "过热"      # 几乎全线在均线之上 → 短期过热
    if avg <= 20:
        return "冰点"      # 极度超卖，常伴底部
    if avg >= 60:
        return "健康"
    if avg <= 35:
        return "偏弱"
    return "中性"


def detect_divergence(
    proxy_closes: Sequence[float], pct_series: Sequence[float],
) -> str:
    """价格 vs 宽度背离检测（需 proxy 与 %above 序列末端对齐）。

    价格创新高但宽度未创新高 → 顶背离；价格创新低但宽度未创新低 → 底背离。
    """
    p = _clean(proxy_closes)
    b = [float(x) for x in pct_series if x is not None]
    if len(p) < 20 or len(b) < 20:
        return "无"
    m = min(len(p), len(b))
    p, b = p[-m:], b[-m:]
    half = m // 2
    price_new_hi = p[-1] >= max(p[:half]) * 0.999
    price_new_lo = p[-1] <= min(p[:half]) * 1.001
    breadth_new_hi = b[-1] >= max(b[:half]) * 0.999
    breadth_new_lo = b[-1] <= min(b[:half]) * 1.001
    if price_new_hi and not breadth_new_hi:
        return "顶背离"
    if price_new_lo and not breadth_new_lo:
        return "底背离"
    return "无"


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class SectorBreadth:
    """板块宽度分析器。"""

    def __init__(self, constituents_provider=None):
        self._provider = constituents_provider

    def _resolve(self, sector: str, market: str):
        if self._provider:
            try:
                codes = list(self._provider(sector, market) or [])
                if codes:
                    return codes, "full"
            except Exception:
                pass
        try:
            return list(SectorAnalyzer.ALL_SECTOR_MAPS.get(market, {}).get(sector, [])), "proxy"
        except Exception:
            return [], "proxy"

    def _fetch_closes(self, codes, days=220):
        if not codes:
            return {}
        try:
            from stock_researcher.data_batch import fetch_batch_concurrent
            from stock_researcher.data_market import MarketData
            md = MarketData()
            raw = fetch_batch_concurrent(
                md.fetch_history, codes, max_workers=5,
                sleep_between=0.2, days=days,
            )
            out = {}
            for c, v in raw.items():
                cl = (v or {}).get("closes", []) if isinstance(v, dict) else []
                if cl:
                    out[c] = [float(p) for p in cl if p is not None]
            return out
        except Exception:
            return {}

    def analyze(
        self, sector: str, market: str = "cn", days: int = 220,
    ) -> BreadthResult:
        """分析板块宽度。days 默认 220（覆盖 MA200 + 余量）。"""
        codes, data_mode = self._resolve(sector, market)
        if not codes:
            return BreadthResult(sector=sector, note="无成分股数据")

        closes = self._fetch_closes(codes, days)
        if not closes:
            return BreadthResult(sector=sector, data_mode=data_mode, note="行情获取失败")

        p20 = pct_above_ma(closes, 20)
        p50 = pct_above_ma(closes, 50)
        p200 = pct_above_ma(closes, 200)
        adv, dec = adv_dec_counts(closes, lookback=20)
        hi20, lo20 = new_highs_lows(closes, 20)
        hi60, lo60 = new_highs_lows(closes, 60)

        # Zweig 推动（仅 full/小篮子下计算以控制成本）
        pct_series = []
        thrust = False
        try:
            pct_series = zweig_thrust_series(closes, 20)
            thrust = detect_thrust(pct_series)
        except Exception:
            pass

        # 背离需 proxy：用等权代理近似
        div = "无"
        try:
            proxy, _ = align_and_rebase(closes)
            if proxy and pct_series:
                div = detect_divergence(proxy, pct_series)
        except Exception:
            pass

        ad_ratio = (adv / dec) if dec > 0 else float(adv)

        return BreadthResult(
            sector=sector, data_mode=data_mode, n_stocks=len(closes),
            pct_above_ma20=round(p20, 1),
            pct_above_ma50=round(p50, 1),
            pct_above_ma200=round(p200, 1),
            advancers=adv, decliners=dec,
            ad_ratio=round(ad_ratio, 2),
            new_highs_20=hi20, new_lows_20=lo20,
            new_highs_60=hi60, new_lows_60=lo60,
            breadth_thrust=thrust,
            divergence=div,
            health=health_label(p20, p50),
            note=f"基于{len(closes)}只成分股",
        )

    @staticmethod
    def format(b: BreadthResult) -> str:
        return (
            f"[{b.sector}] 宽度: MA20↑{b.pct_above_ma20:.0f}% "
            f"MA50↑{b.pct_above_ma50:.0f}% | 涨跌 {b.advancers}/{b.decliners} "
            f"| 新高/低20日 {b.new_highs_20}/{b.new_lows_20} | "
            f"{'宽度推动🔥' if b.breadth_thrust else ''}"
            f"{'⚠'+b.divergence if b.divergence != '无' else ''} "
            f"健康度:{b.health} ({b.data_mode})"
        )


def analyze_breadth(sector: str, market: str = "cn") -> BreadthResult:
    """便捷函数：板块宽度。"""
    return SectorBreadth().analyze(sector, market=market)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_dispersion.py
# ══════════════════════════════════════════════════════════════════════════════
# """板块离散度分析 (v9.0.0 新增)
# ==============================
# 横截面离散度（Cross-sectional Dispersion）—— 判断板块内部一致性。
#
# - 高离散 + 齐涨：趋势确立，龙头领涨
# - 低离散 / 分化：见顶/见底信号（齐涨后开始分道扬镳）
# - 集中度过高：少数龙头撑场，行情根基不稳
#
# 本模块计算：
# - 横截面标准差：成分股区间收益的离散度（年化可比）
# - 龙头-落后差：头部五分位均收益 - 尾部五分位均收益
# - 集中度：涨幅最大成分股对板块平均的贡献占比
# - 一致性标签：齐涨/齐跌/分化/中性
#
# 纯函数离线可测 + 真实成分股收盘价 + 优雅降级。
#
# 用法:
# from stock_researcher.sector_analysis_dispersion import SectorDispersion, analyze_dispersion
# d = SectorDispersion().analyze("计算机", market="cn")
# """


@dataclass
class DispersionResult:
    """板块离散度结果"""
    sector: str
    data_mode: str = "proxy"
    n_stocks: int = 0
    lookback: int = 20

    mean_return: float = 0.0       # 成分股区间均收益(%)
    median_return: float = 0.0
    stdev_return: float = 0.0      # 横截面标准差(%)
    leader_return: float = 0.0     # 头部五分位均收益(%)
    lagger_return: float = 0.0     # 尾部五分位均收益(%)
    leader_lagger_gap: float = 0.0 # 龙头-落后差(%)
    top1_contrib: float = 0.0      # 涨幅最大者相对均值的贡献占比(0-1+)
    skew: float = 0.0              # 偏度：>0 龙头拉动少数大涨
    cohesion: str = "中性"         # 齐涨/齐跌/分化/中性
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


# ════════════════════════════════════════════════════════════
# 纯函数层
# ════════════════════════════════════════════════════════════
def period_returns(closes_by_code: Dict[str, Sequence[float]], lookback: int) -> List[float]:
    """计算各成分股最近 lookback 期收益率（小数，如 0.05=5%）。

    数据不足的股票跳过。返回有序列表（按输入顺序）。
    """
    rets = []
    if lookback <= 0:
        return rets
    for vals in closes_by_code.values():
        s = [float(v) for v in vals if _is_pos(v)]
        if len(s) <= lookback or s[-1 - lookback] <= 0:
            continue
        rets.append(s[-1] / s[-1 - lookback] - 1.0)
    return rets


def _is_pos(v) -> bool:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f) and f > 0


def mean(values: Sequence[float]) -> float:
    v = [float(x) for x in values if x is not None and math.isfinite(float(x))]
    return sum(v) / len(v) if v else 0.0


def median(values: Sequence[float]) -> float:
    v = sorted(float(x) for x in values if x is not None and math.isfinite(float(x)))
    n = len(v)
    if n == 0:
        return 0.0
    mid = n // 2
    return v[mid] if n % 2 == 1 else (v[mid - 1] + v[mid]) / 2.0


def stdev(values: Sequence[float]) -> float:
    """样本标准差（n-1）。"""
    v = [float(x) for x in values if x is not None and math.isfinite(float(x))]
    n = len(v)
    if n < 2:
        return 0.0
    m = sum(v) / n
    var = sum((x - m) ** 2 for x in v) / (n - 1)
    return math.sqrt(var)


def skewness(values: Sequence[float]) -> float:
    """偏度（Fisher-Pearson，样本）。需 ≥3 个点，否则 0。"""
    v = [float(x) for x in values if x is not None and math.isfinite(float(x))]
    n = len(v)
    if n < 3:
        return 0.0
    m = sum(v) / n
    s = stdev(v)
    if s == 0:
        return 0.0
    return (sum((x - m) ** 3 for x in v) / n) / (s ** 3)


def quintile_gap(values: Sequence[float]) -> tuple:
    """头部五分位均值 - 尾部五分位均值。返回 (leader, lagger, gap)。"""
    v = sorted(float(x) for x in values if x is not None and math.isfinite(float(x)))
    n = len(v)
    if n < 5:
        # 数据少时用最大/最小作近似
        if not v:
            return 0.0, 0.0, 0.0
        return v[-1], v[0], v[-1] - v[0]
    k = max(1, n // 5)
    top = v[-k:]
    bot = v[:k]
    leader = sum(top) / len(top)
    lagger = sum(bot) / len(bot)
    return leader, lagger, leader - lagger


def top1_contribution(returns: Sequence[float]) -> float:
    """涨幅最大者相对均值的贡献占比。

    定义：max(r) / mean(r)（均值 ≤0 时返回 0，无意义）。
    >1 表示头部贡献超过平均 → 行情集中。
    """
    r = [float(x) for x in returns if x is not None and math.isfinite(float(x))]
    if not r:
        return 0.0
    m = sum(r) / len(r)
    if m <= 0:
        return 0.0
    return max(r) / m


def cohesion_label(
    mean_ret: float, stdev_ret: float, n: int,
    pos_ratio: float, neg_ratio: float,
) -> str:
    """板块一致性标签。

    - 齐涨：均收益明显为正且大多数(≥70%)上涨、离散适中
    - 齐跌：均收益明显为负且大多数(≥70%)下跌
    - 分化：涨跌各半（pos/neg 都在 30%-70%）或离散极高
    - 中性：其余
    """
    if n < 3:
        return "数据不足"
    high_disp = stdev_ret > abs(mean_ret) * 1.5 and stdev_ret > 0.03
    if mean_ret > 0.01 and pos_ratio >= 0.70 and not high_disp:
        return "齐涨"
    if mean_ret < -0.01 and neg_ratio >= 0.70 and not high_disp:
        return "齐跌"
    if 0.30 <= pos_ratio <= 0.70 or high_disp:
        return "分化"
    return "中性"


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class SectorDispersion:
    """板块离散度分析器。"""

    def __init__(self, constituents_provider=None):
        self._provider = constituents_provider

    def _resolve(self, sector: str, market: str):
        if self._provider:
            try:
                codes = list(self._provider(sector, market) or [])
                if codes:
                    return codes, "full"
            except Exception:
                pass
        try:
            return list(SectorAnalyzer.ALL_SECTOR_MAPS.get(market, {}).get(sector, [])), "proxy"
        except Exception:
            return [], "proxy"

    def _fetch_closes(self, codes, days=90):
        if not codes:
            return {}
        try:
            from stock_researcher.data_batch import fetch_batch_concurrent
            from stock_researcher.data_market import MarketData
            md = MarketData()
            raw = fetch_batch_concurrent(
                md.fetch_history, codes, max_workers=5,
                sleep_between=0.2, days=days,
            )
            out = {}
            for c, v in raw.items():
                cl = (v or {}).get("closes", []) if isinstance(v, dict) else []
                if cl:
                    out[c] = [float(p) for p in cl if p is not None]
            return out
        except Exception:
            return {}

    def analyze(
        self, sector: str, market: str = "cn", lookback: int = 20, days: int = 90,
    ) -> DispersionResult:
        """分析板块离散度。lookback 默认 20（近一月）。"""
        codes, data_mode = self._resolve(sector, market)
        if not codes:
            return DispersionResult(sector=sector, note="无成分股数据")

        closes = self._fetch_closes(codes, days)
        if not closes:
            return DispersionResult(
                sector=sector, data_mode=data_mode, lookback=lookback, note="行情获取失败")

        rets = period_returns(closes, lookback)
        if len(rets) < 2:
            return DispersionResult(
                sector=sector, data_mode=data_mode, n_stocks=len(closes),
                lookback=lookback, note="区间收益数据不足")

        m = mean(rets)
        md_ = median(rets)
        sd = stdev(rets)
        leader, lagger, gap = quintile_gap(rets)
        contrib = top1_contribution(rets)
        sk = skewness(rets)
        pos_ratio = sum(1 for r in rets if r > 0) / len(rets)
        neg_ratio = sum(1 for r in rets if r < 0) / len(rets)

        return DispersionResult(
            sector=sector, data_mode=data_mode, n_stocks=len(rets),
            lookback=lookback,
            mean_return=round(m * 100, 2),
            median_return=round(md_ * 100, 2),
            stdev_return=round(sd * 100, 2),
            leader_return=round(leader * 100, 2),
            lagger_return=round(lagger * 100, 2),
            leader_lagger_gap=round(gap * 100, 2),
            top1_contrib=round(contrib, 2),
            skew=round(sk, 2),
            cohesion=cohesion_label(m, sd, len(rets), pos_ratio, neg_ratio),
            note=f"基于{len(rets)}只成分股/{lookback}日",
        )

    @staticmethod
    def format(d: DispersionResult) -> str:
        return (
            f"[{d.sector}] 离散度: 均值{d.mean_return:+.1f}% "
            f"σ{d.stdev_return:.1f}% 龙头-落后{d.leader_lagger_gap:+.1f}% "
            f"集中度{d.top1_contrib:.2f} 偏度{d.skew:+.2f} → {d.cohesion} ({d.data_mode})"
        )


def analyze_dispersion(sector: str, market: str = "cn", lookback: int = 20) -> DispersionResult:
    """便捷函数：板块离散度。"""
    return SectorDispersion().analyze(sector, market=market, lookback=lookback)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_themes.py
# ══════════════════════════════════════════════════════════════════════════════
# """概念/主题板块分析 (v9.0.0 新增)
# ==============================
# 现 v8.0 仅有申万一级行业（银行/电子/…）。但 A 股活跃资金常沿「主题概念」轮动
# （AI算力、人形机器人、低空经济、固态电池…），这类板块跨越传统行业分类。
#
# 本模块提供主题概念板块的代表股映射，并复用 SectorAnalyzer/SectorRelativeStrength
# 等既有分析器，对主题板块做与行业板块一致的强度/宽度/离散度/资金分析。
#
# 用法:
# from stock_researcher.sector_analysis_themes import THEME_SECTOR_MAP, list_themes, analyze_theme
# print(list_themes("cn"))
# r = analyze_theme("AI算力", market="cn")
# """

# ── A 股主题概念板块 → 代表股（跨行业，按市值/流动性/纯度精选） ──
# 说明：代表股为各主题内最具辨识度与流动性的标的，用于构造主题代理指数。
# 主题随市场演进会变化，后续可经 data/index_constituents 动态扩充。
THEME_SECTOR_MAP: Dict[str, Dict[str, List[str]]] = {
    "cn": {
        "AI算力": ["002230", "000977", "300033", "300474", "600839", "688041"],
        "人形机器人": ["300124", "002747", "688169", "002527", "300759", "300024"],
        "低空经济": ["002097", "688322", "300449", "002013", "600118", "300853"],
        "固态电池": ["300750", "300073", "002460", "600884", "300331", "688006"],
        "氢能": ["002249", "300471", "600875", "000723", "002648", "300435"],
        "创新药": ["603259", "300122", "300601", "688180", "300896", "300683"],
        "数据要素": ["300033", "002230", "300212", "603881", "300245", "688561"],
        "卫星互联网": ["002025", "600118", "688566", "300698", "300853", "002465"],
        "半导体设备": ["688012", "300604", "688200", "688036", "300236", "002371"],
        "跨境电商": ["300464", "300597", "601113", "300866", "001317", "300839"],
        "脑机接口": ["300780", "300624", "603696", "688223", "300024", "002223"],
        "稀土永磁": ["600111", "600392", "000795", "002600", "300127", "600259"],
        "光伏": ["601012", "300274", "002459", "688599", "002129", "601877"],
        "军工信息化": ["600760", "000768", "002414", "688566", "300034", "300526"],
        "券商": ["601318", "600030", "601688", "000166", "600837", "601066"],
    },
    "hk": {
        "AI与互联网": ["00700", "09988", "03690", "09888", "02015", "09618"],
        "新能源车": ["01211", "09866", "09863", "00175", "02015", "02238"],
        "创新医药": ["02269", "01801", "06185", "01177", "01093", "02162"],
        "半导体": ["01347", "02013", "09885", "01368", "02500", "02878"],
        "新消费": ["02020", "09633", "02331", "06862", "01876", "09999"],
    },
    "us": {
        "AI算力龙头": ["NVDA", "AMD", "AVGO", "MRVL", "ARM", "SMCI"],
        "云与互联网": ["MSFT", "GOOGL", "META", "AMZN", "NFLX", "CRM"],
        "电动车与自动驾驶": ["TSLA", "RIVN", "LCID", "F", "GM", "MBLY"],
        "生物科技": ["MRNA", "VRTX", "REGN", "GILD", "BNTX", "ILMN"],
        "半导体设备": ["ASML", "AMAT", "LRCX", "KLAC", "NXPI", "QCOM"],
        "网络安全": ["CRWD", "PANW", "ZS", "FTNT", "S", "OKTA"],
    },
}


def list_themes(market: str = "cn") -> List[str]:
    """列出指定市场的全部主题概念板块名。"""
    return list(THEME_SECTOR_MAP.get(market, {}).keys())


def get_theme_stocks(theme: str, market: str = "cn") -> List[str]:
    """取主题板块代表股。"""
    return list(THEME_SECTOR_MAP.get(market, {}).get(theme, []))


def analyze_theme(
    theme: str, market: str = "cn", depth: str = "full",
) -> Dict:
    """对主题板块做综合分析（复用既有分析器）。

    Args:
        theme: 主题名（见 list_themes）
        market: cn/hk/us
        depth: "full"=相对强度+宽度+离散度+资金；"quick"=仅强度+资金

    Returns:
        dict: {theme, market, stocks, strength, breadth?, dispersion?, money_flow?, realtime}
    """
    stocks = get_theme_stocks(theme, market)
    out: Dict = {
        "theme": theme, "market": market, "stocks": stocks,
        "data_mode": "proxy", "note": "",
    }
    if not stocks:
        out["note"] = "未知主题，请用 list_themes 查看"
        return out

    # 实时行情 + 资金（cn）
    try:
        from stock_researcher.data_market import MarketData
        rt = MarketData().fetch_realtime(stocks)
        if rt:
            chgs = [d.get("change_pct", 0) for d in rt.values() if d.get("price", 0) > 0]
            flows = [d.get("main_net_flow", 0) for d in rt.values()]
            out["realtime"] = {
                "avg_change_pct": round(sum(chgs) / len(chgs), 2) if chgs else 0,
                "total_net_flow": round(sum(flows), 2),
                "up": sum(1 for c in chgs if c > 0),
                "down": sum(1 for c in chgs if c < 0),
            }
    except Exception:
        pass

    # 相对强度
    try:
        out["strength"] = SectorRelativeStrength().relative_strength(theme, market=market)
    except Exception as e:
        out["strength"] = None
        out["note"] = f"强度分析失败: {e}"

    if depth == "quick":
        return out

    # 宽度
    try:
        out["breadth"] = SectorBreadth().analyze(theme, market=market)
    except Exception:
        out["breadth"] = None

    # 离散度
    try:
        out["dispersion"] = SectorDispersion().analyze(theme, market=market)
    except Exception:
        out["dispersion"] = None

    return out


def rank_themes(market: str = "cn", top_n: Optional[int] = None) -> List[Dict]:
    """主题板块按 RPS 排名。"""
    try:
        srs = SectorRelativeStrength()

        # 临时把主题映射注入代表篮子（通过 provider）
        def _provider(sector, mkt):
            return THEME_SECTOR_MAP.get(mkt, {}).get(sector, [])

        srs._provider = _provider
        results = []
        for name in list_themes(market):
            try:
                r = srs.relative_strength(name, market=market)
                results.append(r)
            except Exception:
                continue
        results.sort(key=lambda x: x.rps_score, reverse=True)
        for i, r in enumerate(results, 1):
            r.rps_rank = i
        return results[:top_n] if top_n else results
    except Exception:
        return []


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_rotation.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 板块轮动分析
# Sector Rotation Analysis
# """


class SectorRotation:
    """
    板块轮动分析

    功能：
    - 识别当前强势板块
    - 预测板块轮动方向
    - 提供板块配置建议
    """

    def __init__(self):
        self.sector_analyzer = SectorAnalyzer()

    def identify_leading_sector(self, sectors: List[SectorResult]) -> List[SectorResult]:
        """
        识别领先板块

        Args:
            sectors: 板块分析结果列表

        Returns:
            List[SectorResult]: 领先板块（按评分降序）
        """
        # 筛选条件：
        # 1. 涨幅大于平均
        # 2. 资金净流入
        # 3. 强于大盘信号

        leading = []
        for s in sectors:
            if s.avg_change_pct > 0 and s.total_net_flow > 0 and s.signal == "强于大盘":
                leading.append(s)

        leading.sort(key=lambda x: (x.avg_change_pct, x.total_net_flow), reverse=True)
        return leading

    def predict_rotation_direction(self, sectors: List[SectorResult]) -> Dict:
        """
        预测板块轮动方向

        Args:
            sectors: 板块分析结果列表

        Returns:
            Dict: 轮动预测
        """
        # 分析资金流向
        inflow_sectors = [s for s in sectors if s.total_net_flow > 0]
        outflow_sectors = [s for s in sectors if s.total_net_flow < 0]

        # 计算平均资金流向
        avg_flow = sum(s.total_net_flow for s in sectors) / len(sectors) if sectors else 0

        # 轮动方向判断
        if len(inflow_sectors) > len(outflow_sectors) * 2:
            direction = "资金分散布局，多板块轮动"
        elif len(outflow_sectors) > len(inflow_sectors) * 2:
            direction = "资金集中流出，市场谨慎"
        elif avg_flow > 10000:
            direction = "资金整体流入，市场活跃"
        elif avg_flow < -10000:
            direction = "资金整体流出，观望为主"
        else:
            direction = "资金博弈，板块分化"

        # 热门板块
        hot_sectors = [s.name for s in sectors[:5] if s.avg_change_pct > 1]
        cold_sectors = [s.name for s in sectors[-3:] if s.avg_change_pct < -1]

        return {
            "direction": direction,
            "hot_sectors": hot_sectors,
            "cold_sectors": cold_sectors,
            "avg_net_flow": round(avg_flow, 2),
            "inflow_count": len(inflow_sectors),
            "outflow_count": len(outflow_sectors),
            "recommendation": self._generate_recommendation(sectors)
        }

    def _generate_recommendation(self, sectors: List[SectorResult]) -> Dict:
        """生成板块配置建议"""
        # 强势买入
        strong_buy = [s.name for s in sectors[:3] if s.score > 15 and s.avg_change_pct > 1.5]

        # 观望
        neutral = [s.name for s in sectors[3:7] if s.score > -10]

        # 回避
        avoid = [s.name for s in sectors[-3:] if s.score < -15 and s.avg_change_pct < -1]

        return {
            "strong_buy": strong_buy,
            "neutral": neutral,
            "avoid": avoid
        }

    def get_rotation_opportunities(self) -> List[Dict]:
        """
        获取轮动机会

        Returns:
            List[Dict]: 轮动机会列表
        """
        sectors = self.sector_analyzer.get_sector_ranking()
        leading = self.identify_leading_sector(sectors)
        prediction = self.predict_rotation_direction(sectors)

        opportunities = []

        for sector in leading[:3]:
            opportunities.append({
                "sector": sector.name,
                "type": "强势板块",
                "reason": f"涨幅{sector.avg_change_pct:.1f}%，资金净流入{sector.total_net_flow:.0f}万",
                "action": "可考虑介入，注意止损"
            })

        # 超跌反弹机会
        oversold = [s for s in sectors if s.avg_change_pct < -2 and s.total_net_flow > 0]
        for sector in oversold[:2]:
            opportunities.append({
                "sector": sector.name,
                "type": "超跌反弹",
                "reason": f"跌幅{sector.avg_change_pct:.1f}%，但有资金流入",
                "action": "关注反弹机会，设置止损"
            })

        return opportunities

    def print_rotation_report(self):
        """打印轮动报告"""
        sectors = self.sector_analyzer.get_sector_ranking()
        prediction = self.predict_rotation_direction(sectors)
        opportunities = self.get_rotation_opportunities()

        print(f"\n{'='*70}")
        print(f"  板块轮动报告  {__import__('time').strftime('%Y-%m-%d %H:%M')}")
        print(f"{'='*70}")

        print(f"\n轮动方向: {prediction['direction']}")
        print(f"平均资金流向: {prediction['avg_net_flow']:.0f}万")
        print(f"流入板块数: {prediction['inflow_count']}, 流出板块数: {prediction['outflow_count']}")

        if prediction['hot_sectors']:
            print(f"\n热门板块: {', '.join(prediction['hot_sectors'])}")
        if prediction['cold_sectors']:
            print(f"冷门板块: {', '.join(prediction['cold_sectors'])}")

        if opportunities:
            print(f"\n轮动机会:")
            for i, op in enumerate(opportunities, 1):
                print(f"  {i}. {op['sector']} ({op['type']})")
                print(f"     原因: {op['reason']}")
                print(f"     建议: {op['action']}")

        rec = prediction['recommendation']
        if rec['strong_buy']:
            print(f"\n强势板块: {', '.join(rec['strong_buy'])}")
        if rec['avoid']:
            print(f"回避板块: {', '.join(rec['avoid'])}")

        print(f"{'='*70}")


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_rotation_cycle.py
# ══════════════════════════════════════════════════════════════════════════════
# """板块轮动周期阶段检测 (v9.0.0 新增)
# ====================================
# 经典美林时钟 / Martin Pring 风格的经济周期板块轮动模型。
#
# 不同经济周期阶段（早周期 / 中周期 / 晚周期 / 衰退）受益板块不同：
# - 早周期（复苏）：可选消费、金融、地产、工业、原材料（经济触底回升）
# - 中周期（扩张）：科技、通信、资本品、工业（增长强劲，风险偏好高）
# - 晚周期（过热）：能源、大宗、必需消费、公用事业（通胀升温，防御资源）
# - 衰退：公用事业、医疗、必需消费、债券（避险为主）
#
# 本模块综合「全球风险偏好 + 利率/通胀趋势 + 板块相对强度结构」推断当前
# 所处阶段概率，给出受益/回避板块与配置倾斜建议。
#
# 注意：阶段判定基于公开宏观与价格信号的启发式综合，非精确预测，仅供决策参考。
#
# 用法:
# from stock_researcher.sector_analysis_rotation_cycle import RotationCycleDetector
# stage = RotationCycleDetector().detect(market="cn")
# print(stage.stage, stage.favored_sectors)
# """

# ── 周期阶段 → 受益/回避板块（A 股口径，跨市场可近似） ──
CYCLE_SECTOR_MAP = {
    "早周期": {
        "favored": ["可选消费", "汽车", "房地产", "非银金融", "银行", "化工", "有色金属", "机械设备"],
        "avoid": ["公用事业", "必需消费", "医药生物"],
        "rationale": "经济触底复苏，利率低位，周期与可选消费领先",
    },
    "中周期": {
        "favored": ["电子", "计算机", "通信", "传媒", "新能源", "军工", "机械设备"],
        "avoid": ["公用事业", "房地产"],
        "rationale": "扩张期增长强劲、风险偏好高，成长与科技跑赢",
    },
    "晚周期": {
        "favored": ["有色金属", "化工", "能源", "食品饮料", "医药生物", "银行"],
        "avoid": ["可选消费", "房地产", "军工"],
        "rationale": "通胀升温、利率走高，资源品与防御价值占优",
    },
    "衰退": {
        "favored": ["公用事业", "医药生物", "食品饮料", "银行", "通信"],
        "avoid": ["可选消费", "有色金属", "化工", "军工", "房地产"],
        "rationale": "经济下行、避险为主，必需消费与稳定现金流板块抗跌",
    },
}

STAGE_KEYS = ["早周期", "中周期", "晚周期", "衰退"]


@dataclass
class CycleStageResult:
    """轮动周期阶段结果"""
    market: str = "cn"
    stage: str = "中周期"              # 早周期/中周期/晚周期/衰退
    probabilities: Dict[str, float] = field(default_factory=dict)  # 各阶段概率 0-1
    confidence: float = 0.0           # 置信度 0-1
    favored_sectors: List[str] = field(default_factory=list)
    avoid_sectors: List[str] = field(default_factory=list)
    rationale: str = ""
    signals: Dict = field(default_factory=dict)   # 原始信号明细
    note: str = ""

    def get(self, key, default=None):
        return getattr(self, key, default)


# ════════════════════════════════════════════════════════════
# 纯函数：从信号 → 阶段概率（离线可测）
# ════════════════════════════════════════════════════════════
def stage_probabilities(
    growth_signal: float,
    inflation_signal: float,
    risk_appetite: float,
    weights: Optional[Dict[str, float]] = None,
) -> Dict[str, float]:
    """由增长/通胀/风险偏好三信号推断各周期阶段概率。

    Args:
        growth_signal: 增长动能，>0 扩张、<0 收缩（如 PMI-50、或工业产出趋势）
        inflation_signal: 通胀趋势，>0 上行、<0 下行（如 CPI 同比变化）
        risk_appetite: 风险偏好，>0 risk-on、<0 risk-off（如全球风险偏好分）
        weights: 可选阶段权重先验

    Returns:
        {阶段: 概率}，四阶段之和=1
    逻辑（简化美林时钟）：
        早周期: 增长回升(+)、通胀低(-)、风险偏好回升(+) → growth↑, infl<=0
        中周期: 增长强(++)、通胀温和、risk-on(++) → growth>0 & risk>0
        晚周期: 增长见顶、通胀高(++)、风险偏好见顶 → infl>0
        衰退: 增长下行(--)、通胀回落、risk-off(--) → growth<0 & risk<0
    """
    g = float(growth_signal)
    i = float(inflation_signal)
    r = float(risk_appetite)

    raw = {
        "早周期": max(0.05, 0.2 + 0.5 * g - 0.3 * i + 0.3 * r),
        "中周期": max(0.05, 0.2 + 0.4 * g + 0.1 * i + 0.5 * r),
        "晚周期": max(0.05, 0.2 - 0.1 * g + 0.6 * i + 0.1 * r),
        "衰退":   max(0.05, 0.2 - 0.5 * g - 0.2 * i - 0.5 * r),
    }
    # 应用先验权重
    if weights:
        for k in raw:
            raw[k] *= weights.get(k, 1.0)
    total = sum(raw.values())
    if total <= 0:
        return {k: 0.25 for k in STAGE_KEYS}
    return {k: round(v / total, 3) for k, v in raw.items()}


def pick_stage(probs: Dict[str, float]) -> tuple:
    """选概率最高阶段。返回 (stage, confidence)。"""
    if not probs:
        return "中周期", 0.0
    stage = max(probs, key=probs.get)
    return stage, probs[stage]


# ════════════════════════════════════════════════════════════
# 数据接线层
# ════════════════════════════════════════════════════════════
class RotationCycleDetector:
    """板块轮动周期阶段检测器。"""

    def detect(self, market: str = "cn") -> CycleStageResult:
        growth = self._growth_signal(market)
        inflation = self._inflation_signal(market)
        risk = self._risk_signal()
        signals = {
            "growth_signal": round(growth, 3),
            "inflation_signal": round(inflation, 3),
            "risk_appetite": round(risk, 3),
        }
        probs = stage_probabilities(growth, inflation, risk)
        stage, conf = pick_stage(probs)
        cfg = CYCLE_SECTOR_MAP.get(stage, CYCLE_SECTOR_MAP["中周期"])

        return CycleStageResult(
            market=market, stage=stage, probabilities=probs,
            confidence=round(conf, 3),
            favored_sectors=list(cfg["favored"]),
            avoid_sectors=list(cfg["avoid"]),
            rationale=cfg["rationale"],
            signals=signals,
            note="基于宏观+风险偏好+板块结构的启发式综合",
        )

    # ── 增长信号：PMI-50（>0 扩张）；失败降级 0 ──
    def _growth_signal(self, market: str) -> float:
        try:
            from stock_researcher.data_macro import MacroData
            md = MacroData()
            pmi = md.fetch_macro_indicator("pmi") or {}
            val = float(pmi.get("value", 0) or 0)
            if val > 0:
                return val - 50.0  # PMI 围绕 50 荣枯线
        except Exception:
            pass
        return 0.0

    # ── 通胀信号：CPI 同比变化方向（>0 上行）；失败降级 0 ──
    def _inflation_signal(self, market: str) -> float:
        try:
            from stock_researcher.data_macro import MacroData
            md = MacroData()
            cpi = md.fetch_macro_indicator("cpi") or {}
            val = float(cpi.get("value", 0) or 0)
            prev = float(cpi.get("previous", 0) or 0)
            # 用同比绝对水平 + 环比变化方向
            return (val - 2.0) / 2.0 + (val - prev) / 1.0  # 偏离 2% 目标 + 环比
        except Exception:
            pass
        return 0.0

    # ── 风险偏好：全球风险偏好分（-100..+100 归一） ──
    def _risk_signal(self) -> float:
        try:
            from stock_researcher.data_global_market import get_global_risk_appetite
            ra = get_global_risk_appetite() or {}
            score = float(ra.get("score", 0) or 0)
            return score / 100.0  # 归一到 -1..+1
        except Exception:
            pass
        return 0.0

    @staticmethod
    def format(r: CycleStageResult) -> str:
        probs = " ".join(f"{k}:{v:.0%}" for k, v in r.probabilities.items())
        return (
            f"周期阶段: {r.stage} (置信{r.confidence:.0%}) | {probs}\n"
            f"  受益: {', '.join(r.favored_sectors)}\n"
            f"  回避: {', '.join(r.avoid_sectors)}\n"
            f"  逻辑: {r.rationale}"
        )


def detect_cycle_stage(market: str = "cn") -> CycleStageResult:
    """便捷函数：当前轮动周期阶段。"""
    return RotationCycleDetector().detect(market=market)


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sector_analysis_sector_forecast.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 板块趋势预测 (v7.0.0)
# =======================
# 多周期（1M/3M/6M）板块走势趋势预测。
# 支持 A股/港股/美股板块，融合资金流向+政策驱动+宏观环境+代表股信号。
#
# 纯 Python 标准库，零依赖。
#
# 用法:
# from stock_researcher.sector_analysis_sector_forecast import SectorForecaster
# fc = SectorForecaster()
# result = fc.forecast("新能源", market="cn", horizons=["1M", "3M"])
# ranking = fc.rank_sectors(market="cn", horizon="1M")
# """

from datetime import datetime
from pathlib import Path
import sys

SKILL_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(SKILL_DIR / "scripts"))


@dataclass
class SectorForecastResult:
    """板块预测结果"""
    sector: str
    market: str
    timestamp: str

    # 各周期预测
    horizons: Dict[str, dict] = field(default_factory=dict)

    # 综合评分
    momentum_score: float = 0      # 动量得分（近期涨跌）
    flow_score: float = 0          # 资金流向得分
    policy_score: float = 0        # 政策驱动得分
    macro_score: float = 0         # 宏观适配得分
    composite_score: float = 0     # 综合得分

    # 排名与推荐
    rank: int = 0
    recommendation: str = ""       # "强烈推荐"/"推荐"/"中性"/"回避"
    risk_factors: List[str] = field(default_factory=list)
    summary: str = ""

# ── 板块映射（跨市场） ──────────────────────
# 各市场板块 → 代表股列表
SECTOR_REPRESENTATIVES = {
    "cn": {
        "银行": ["600036", "601318", "600016"],
        "非银金融": ["601601", "600837", "601628"],
        "房地产": ["600048", "001979", "600383"],
        "医药生物": ["600276", "000538", "600196"],
        "食品饮料": ["600519", "000858", "002304"],
        "汽车": ["600104", "002594", "000625"],
        "电子": ["000725", "002241", "603986"],
        "计算机": ["000977", "002230", "601360"],
        "通信": ["600570", "000063", "002312"],
        "传媒": ["002027", "300058", "603444"],
        "军工": ["600760", "000768", "601989"],
        "新能源": ["300750", "002594", "600900"],
        "化工": ["600309", "000792", "002601"],
        "有色金属": ["600111", "000333", "601899"],
        "机械设备": ["601669", "600031", "002352"],
    },
    "hk": {
        "科技": ["00700", "09988", "03690"],
        "金融": ["00005", "00388", "01299"],
        "地产建筑": ["00016", "00017", "00688"],
        "消费": ["02020", "02331", "09633"],
        "能源": ["00883", "00857", "00386"],
        "医药": ["02269", "01177", "01801"],
        "汽车": ["01211", "00175", "09863"],
        "电信": ["00941", "00728", "00762"],
    },
    "us": {
        "信息技术": ["AAPL", "MSFT", "NVDA"],
        "金融": ["JPM", "BAC", "GS"],
        "医疗保健": ["JNJ", "UNH", "PFE"],
        "消费": ["AMZN", "TSLA", "HD"],
        "能源": ["XOM", "CVX", "COP"],
        "工业": ["CAT", "GE", "BA"],
        "通信服务": ["GOOGL", "META", "NFLX"],
    },
}

# 板块 → 关注的政策类别
SECTOR_POLICY_SENSITIVITY = {
    "新能源": ["能源政策", "碳中和", "补贴"],
    "银行": ["货币政策", "利率", "金融监管"],
    "房地产": ["房地产调控", "信贷政策", "土地政策"],
    "医药生物": ["医疗改革", "药品集采", "FDA审批"],
    "科技": ["科技监管", "反垄断", "数据安全"],
    "汽车": ["新能源汽车补贴", "排放标准", "贸易关税"],
    "电子": ["半导体政策", "出口管制", "技术制裁"],
    "军工": ["国防预算", "地缘政治", "军备"],
    "能源": ["OPEC+", "碳中和", "能源转型"],
    "消费": ["消费刺激", "居民收入", "零售政策"],
}


class SectorForecaster:
    """
    板块趋势预测器。

    评分维度：
      1. 动量面(25%): 代表股近期涨跌趋势
      2. 资金面(25%): 板块资金净流向
      3. 政策面(30%): 对板块影响最大的政策信号
      4. 宏观面(20%): 全球风险偏好适配度

    预测周期：1M(22日) / 3M(63日) / 6M(126日)
    """

    HORIZON_DAYS = {"1M": 22, "3M": 63, "6M": 126}
    HORIZON_LABELS = {"1M": "未来一个月", "3M": "未来三个月", "6M": "未来半年"}

    # 周期权重分配
    HORIZON_WEIGHTS = {
        "1M": {"momentum": 0.35, "flow": 0.30, "policy": 0.20, "macro": 0.15},
        "3M": {"momentum": 0.20, "flow": 0.20, "policy": 0.35, "macro": 0.25},
        "6M": {"momentum": 0.10, "flow": 0.15, "policy": 0.40, "macro": 0.35},
    }

    def __init__(self):
        pass

    def forecast(
        self, sector: str, market: str = "cn",
        horizons: List[str] = None,
    ) -> SectorForecastResult:
        """
        预测单个板块多周期走势。

        Args:
            sector: 板块名称
            market: 市场（cn/hk/us）
            horizons: 预测周期列表

        Returns:
            SectorForecastResult
        """
        horizons = horizons or list(self.HORIZON_DAYS.keys())
        reps = SECTOR_REPRESENTATIVES.get(market, {}).get(sector, [])

        # 1) 动量分析（v9.0：优先用真实多周期相对强度 RS，单日动量作降级）
        momentum = self._analyze_momentum(sector, reps, market)

        # 2) 资金流向分析
        flow = self._analyze_flow(sector, market, reps)

        # 3) 政策分析
        policy = self._analyze_policy(sector, market)

        # 4) 宏观适配分析
        macro = self._analyze_macro_fit(sector)

        # 各周期预测
        horizon_results = {}
        risk_factors = []

        for h in horizons:
            h_result = self._predict_horizon(
                momentum, flow, policy, macro, h, sector
            )
            horizon_results[h] = h_result
            risk_factors.extend(h_result.get("risks", []))

        risk_factors = list(dict.fromkeys(risk_factors))[:5]

        # 综合得分
        w = self.HORIZON_WEIGHTS.get("1M", {})
        composite = (
            momentum["score"] * w.get("momentum", 0.25) +
            flow["score"] * w.get("flow", 0.25) +
            policy["score"] * w.get("policy", 0.30) +
            macro["score"] * w.get("macro", 0.20)
        )

        # 推荐级别
        if composite > 30:
            recommendation = "强烈推荐"
        elif composite > 10:
            recommendation = "推荐"
        elif composite > -15:
            recommendation = "中性"
        else:
            recommendation = "回避"

        summary = f"{sector}板块综合得分{composite:+d}/100，{recommendation}。"

        return SectorForecastResult(
            sector=sector,
            market=market,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            horizons=horizon_results,
            momentum_score=momentum["score"],
            flow_score=flow["score"],
            policy_score=policy["score"],
            macro_score=macro["score"],
            composite_score=round(composite, 1),
            recommendation=recommendation,
            risk_factors=risk_factors,
            summary=summary,
        )

    def _analyze_momentum(self, sector: str, reps: List[str], market: str) -> dict:
        """板块动量分析（v9.0：优先真实多周期相对强度 RS，失败降级单日动量）。

        评分映射到 -100~+100：
          - Mansfield RPS（>0 强于基准，约 ±20 量级）→ ×5
          - 20 日相对收益（pct）→ ×2
          - 60 日相对收益（pct）→ ×0.8
          全部相对基准，识别中期强势/弱势，优于旧版「当日涨跌×20」。
        """
        if not reps:
            return {"score": 0, "note": "无代表股数据"}

        # 主路径：真实相对强度
        try:
            rs = SectorRelativeStrength().relative_strength(
                sector, market=market, lookups=(20, 60), days=130,
            )
            if rs.series_len >= 10:
                rps = rs.rps_score
                d20 = rs.rs_lookups.get("20d", 0.0)
                d60 = rs.rs_lookups.get("60d", 0.0)
                score = rps * 5 + d20 * 2 + d60 * 0.8
                score = max(-100.0, min(100.0, score))
                return {
                    "score": round(score, 1),
                    "rps": round(rps, 2),
                    "rs_trend": rs.rs_trend,
                    "data_mode": rs.data_mode,
                    "note": f"RS({rs.benchmark}) RPS{rps:+.1f} 20d{d20:+.1f}% 60d{d60:+.1f}%",
                }
        except Exception:
            pass

        # 降级：单日代表股动量（旧逻辑，保持可用）
        try:
            from stock_researcher.data_market import MarketData
            md = MarketData()
            rt = md.fetch_realtime(reps)
            scores = []
            for code in reps:
                if code in rt:
                    chg = rt[code].get("change_pct", 0)
                    # 涨跌幅映射到 -100~+100
                    score = max(-100, min(100, chg * 20))
                    scores.append(score)
            if scores:
                return {"score": round(sum(scores) / len(scores), 1),
                        "count": len(scores), "note": f"{len(scores)}只代表股单日动量(降级)"}
        except Exception:
            pass
        return {"score": 0, "note": "动量数据暂不可用"}

    def _analyze_flow(self, sector: str, market: str, reps: List[str]) -> dict:
        """资金流向分析"""
        if not reps or market != "cn":
            return {"score": 0, "note": "资金流向数据仅支持A股"}

        try:
            from stock_researcher.data_money_flow import MoneyFlowData
            mf = MoneyFlowData()
            flows = mf.get_money_flow(reps)
            total_score = 0
            count = 0
            for code, data in flows.items():
                score = data.get("score", 0) if isinstance(data, dict) else 0
                total_score += score
                count += 1
            if count > 0:
                return {"score": round(total_score / count, 1),
                        "note": f"{count}只代表股平均资金信号"}
        except Exception:
            pass
        return {"score": 0, "note": "资金数据暂不可用"}

    def _analyze_policy(self, sector: str, market: str) -> dict:
        """政策驱动分析"""
        try:
            from stock_researcher.policy_policy_analyzer import PolicyAnalyzer
            pa = PolicyAnalyzer()
            impact = pa.analyze_sector_impact(sector, market)
            return {
                "score": impact.get("score", 0),
                "direction": impact.get("direction", "中性"),
                "note": impact.get("summary", ""),
            }
        except Exception:
            pass

        # 回退：基于板块大类推断
        policy_keys = SECTOR_POLICY_SENSITIVITY.get(sector, [])
        return {"score": 0, "direction": "中性",
                "note": f"关注: {', '.join(policy_keys[:3])}" if policy_keys else "无特定政策驱动"}

    def _analyze_macro_fit(self, sector: str) -> dict:
        """宏观环境适配度"""
        # 不同板块在 risk-on / risk-off 环境下的表现不同
        # 防御型板块（银行/公用事业）：risk-off 时相对受益
        # 成长型板块（科技/新能源/医药）：risk-on 时更活跃
        defensive = {"银行", "公用事业", "消费", "医疗保健", "电信"}
        aggressive = {"科技", "新能源", "电子", "军工", "汽车", "信息技术"}

        try:
            from stock_researcher.data_global_market import get_global_risk_appetite
            risk = get_global_risk_appetite()
            risk_score = risk.get("score", 0)
            risk_label = risk.get("label", "neutral")

            if sector in defensive:
                # risk-off 时防御型受益
                fit_score = -risk_score * 0.3
                note = f"{'避险' if risk_score < -10 else '正常'}环境下防御属性{'受益' if risk_score < -10 else '一般'}"
            elif sector in aggressive:
                # risk-on 时成长型受益
                fit_score = risk_score * 0.3
                note = f"{'risk-on' if risk_score > 10 else '正常'}环境下成长属性{'受益' if risk_score > 10 else '一般'}"
            else:
                fit_score = 0
                note = "宏观敏感度适中"

            return {"score": round(fit_score, 1), "label": risk_label, "note": note}
        except Exception:
            pass
        return {"score": 0, "label": "neutral", "note": "宏观数据暂不可用"}

    def _predict_horizon(
        self, momentum: dict, flow: dict, policy: dict,
        macro: dict, horizon: str, sector: str,
    ) -> dict:
        """单周期预测"""
        w = self.HORIZON_WEIGHTS.get(horizon, self.HORIZON_WEIGHTS["1M"])
        composite = (
            momentum["score"] * w["momentum"] +
            flow["score"] * w["flow"] +
            policy["score"] * w["policy"] +
            macro["score"] * w["macro"]
        )

        if composite > 25:
            direction = "领涨"
        elif composite > 10:
            direction = "强于大盘"
        elif composite > -10:
            direction = "同步大盘"
        elif composite > -25:
            direction = "弱于大盘"
        else:
            direction = "领跌"

        confidence = min(0.9, 0.4 + abs(composite) / 100 * 0.5)

        risks = []
        if momentum["score"] < -30:
            risks.append("板块动量走弱")
        if flow["score"] < -20:
            risks.append("资金持续流出")
        if policy["score"] < -20:
            risks.append(f"政策面利空({sector})")

        return {
            "horizon": horizon,
            "horizon_label": self.HORIZON_LABELS.get(horizon, horizon),
            "direction": direction,
            "composite_score": round(composite, 1),
            "confidence": round(confidence, 2),
            "drivers": {
                "momentum": round(momentum["score"] * w["momentum"], 1),
                "flow": round(flow["score"] * w["flow"], 1),
                "policy": round(policy["score"] * w["policy"], 1),
                "macro": round(macro["score"] * w["macro"], 1),
            },
            "risks": risks,
        }

    def rank_sectors(
        self, market: str = "cn", horizon: str = "1M", top_n: int = 10
    ) -> List[SectorForecastResult]:
        """
        板块排名：按指定周期预测得分排序。

        Args:
            market: 市场（cn/hk/us）
            horizon: 排名周期
            top_n: 返回前N个

        Returns:
            List[SectorForecastResult] 按得分降序排列
        """
        sectors = SECTOR_REPRESENTATIVES.get(market, {})
        results = []
        for sector_name in sectors:
            try:
                result = self.forecast(sector_name, market, [horizon])
                result.composite_score = result.horizons.get(horizon, {}).get(
                    "composite_score", 0)
                results.append(result)
                time.sleep(0.1)  # 避免请求过快
            except Exception:
                pass

        results.sort(key=lambda r: r.composite_score, reverse=True)
        for i, r in enumerate(results[:top_n]):
            r.rank = i + 1

        return results[:top_n]

    def format_ranking(
        self, results: List[SectorForecastResult], market: str = "cn"
    ) -> str:
        """格式化板块排名报告"""
        market_labels = {"cn": "A股", "hk": "港股", "us": "美股"}
        lines = [
            f"\n{'='*60}",
            f"  📊 {market_labels.get(market, market)}板块趋势排名 v7.0",
            f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"{'='*60}",
            f"  {'排名':<6} {'板块':<12} {'方向':<12} {'得分':>6} {'推荐'}",
            f"  {'-'*50}",
        ]
        for r in results:
            h = r.horizons.get("1M", {})
            lines.append(
                f"  {r.rank:<6} {r.sector:<12} {h.get('direction', '--'):<12} "
                f"{r.composite_score:>+5.0f}  {r.recommendation}"
            )
        lines.append(f"{'='*60}")
        return "\n".join(lines)


# ── 便捷函数 ──
def forecast_sector(sector: str, market: str = "cn") -> SectorForecastResult:
    """便捷函数：预测板块趋势"""
    return SectorForecaster().forecast(sector, market)


def rank_sectors(market: str = "cn", horizon: str = "1M",
                 top_n: int = 10) -> List[SectorForecastResult]:
    """便捷函数：板块排名"""
    return SectorForecaster().rank_sectors(market, horizon, top_n)
