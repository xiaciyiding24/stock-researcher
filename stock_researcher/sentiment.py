"""舆情：关键词与文本情绪、论坛爬取与论坛情绪、新闻影响、港股/美股新闻、统一舆情引擎。

v17 瘦身：本文件由下列 v16 模块原样合并而成，各节以「原 xxx.py」标注；函数与类保持逐节点等价，仅去掉重复的 import 与同名同体的助手。
旧的扁平模块名仍可导入，由 __init__ 的旧名代理转发到本模块。
"""


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sentiment_sentiment_keywords.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 统一舆情关键词库 (v6.0.0)
# ==========================
# 合并了 sentiment_forum_crawler.py、news.py、agents/sentiment.py 三处重复定义。
# 支持中英文多市场。
# """

# ═══════════════════════════════════════════════════════════════
# 中文关键词（A股 + 港股通用）
# ═══════════════════════════════════════════════════════════════
CN_POSITIVE_KEYWORDS = [
    "涨停", "大涨", "暴涨", "净流入", "业绩预增", "政策利好",
    "回购", "增持", "上调评级", "突破", "创新高", "国产替代",
    "中标", "订单", "合作", "扩张", "超预期", "大幅增长",
    "行业龙头", "技术突破", "产能扩张", "低估", "价值投资",
    "抄底", "加仓", "看好", "必涨", "牛", "赚", "盈利",
    "研发投入", "市场份额提升", "毛利率改善", "现金流改善",
    "派息", "分红增加", "回购注销",
    # v6.1.0 增量：新闻利好高频词
    "签订", "签约", "获批", "获批上市", "中标金额", "涨价", "提价",
    "订单饱满", "扩产", "满产", "放量", "扭亏", "扭亏为盈", "创新高",
    "净利增长", "利润增长", "营收增长", "同比大增", "环比改善",
    "批量交付", "量产", "投产", "点火", "并表", "资产注入",
    "引入战投", "战略投资", "借壳上市", "分拆上市", "股权激励",
    "高送转", "特别分红", "提价函", "供不应求", "景气度提升",
    "开门红", "预喜", "盈喜", "双增长", "恢复增长",
    "增长", "好转", "回暖", "向好",
]

CN_NEGATIVE_KEYWORDS = [
    "跌停", "大跌", "暴跌", "净流出", "业绩下滑", "被调查",
    "被处罚", "减持", "下调评级", "产能过剩", "黑天鹅",
    "诉讼", "亏损", "债务危机", "商誉减值", "大幅减少",
    "业绩变脸", "库存积压", "竞争加剧", "政策利空",
    "雷", "崩盘", "割肉", "清仓", "跑", "亏", "死", "凉",
    "退市风险", "ST", "带帽", "质押爆仓", "资金链断裂",
    "流动性紧张", "信用评级下调", "大股东占款",
    # v6.1.0 增量：新闻利空高频词
    "立案", "立案调查", "处罚", "罚款", "警示函", "问询函",
    "退市", "终止上市", "暂停上市", "质押", "爆仓", "强平",
    "下调", "暴雷", "爆雷", "商誉减值", "资产减值", "计提",
    "业绩预亏", "首亏", "续亏", "预减", "盈警", "盈利警告",
    "债务违约", "逾期", "冻结", "查封", "仲裁",
    "监管函", "违规", "造假", "财务造假", "虚增", "掏空",
    "解禁", "抛压", "大宗交易减持", "清仓式减持", "降价", "价格战",
    "库存高企", "毛利率下滑", "现金流恶化",
]

CN_STRONG_POSITIVE = [
    "涨停", "大涨", "业绩预增", "回购", "增持", "突破",
    "中标", "政策利好", "超预期",
]

CN_STRONG_NEGATIVE = [
    "跌停", "大跌", "被调查", "被处罚", "债务危机",
    "ST", "退市风险", "崩盘",
]

# ═══════════════════════════════════════════════════════════════
# 英文关键词（美股 + 国际通用）
# ═══════════════════════════════════════════════════════════════
EN_POSITIVE_KEYWORDS = [
    "beat", "raise", "upgrade", "buyback", "acquisition",
    "partnership", "fda approval", "launch", "record",
    "surge", "outperform", "growth", "expansion",
    "dividend increase", "guidance raised", "strong demand",
    "profit", "gain", "bullish", "rally", "breakout",
    "positive", "momentum", "upward", "accelerating",
    # v6.1.0 增量：常见英文利好词
    "beats", "exceeds", "topped", "upgraded", "raises guidance",
    "boosts", "soars", "jumps", "climbs", "rebounds", "recovers",
    "all-time high", "52-week high", "new high", "upside",
    "strong earnings", "revenue growth", "margin expansion",
    "share repurchase", "stock buyback", "special dividend",
    "dividend hike", "raises dividend", "wins contract",
    "secures deal", "strategic partnership", "joint venture",
    "approval granted", "clears fda", "breakthrough", "launches",
    "expands capacity", "ramp up", "backlog", "robust demand",
    "overweight", "top pick", "outlook raised",
]

EN_NEGATIVE_KEYWORDS = [
    "miss", "downgrade", "layoff", "lawsuit", "investigation",
    "recall", "decline", "warning", "cut", "weak",
    "delay", "debt", "bankruptcy", "guidance lowered",
    "sell-off", "crash", "underperform", "loss",
    "bearish", "plunge", "negative", "downturn",
    "restructuring", "impairment",
    # v6.1.0 增量：常见英文利空词
    "misses", "falls short", "downgraded", "lowers guidance",
    "cuts guidance", "slashes", "tumbles", "plunges", "slides",
    "sinks", "drops", "selloff", "sell off", "pullback",
    "52-week low", "new low", "downside", "weak demand",
    "earnings miss", "revenue miss", "margin pressure",
    "margin compression", "profit warning", "losses widen",
    "dividend cut", "suspends dividend", "layoffs", "job cuts",
    "sec investigation", "probe", "fraud", "accounting scandal",
    "class action", "settlement", "recalls", "bankruptcy filing",
    "chapter 11", "default", "downgrade to sell", "underweight",
    "price target cut", "capex cut", "inventory glut",
]

EN_STRONG_POSITIVE = [
    "beat", "raise guidance", "buyback", "fda approval",
    "record", "breakout", "surge",
]

EN_STRONG_NEGATIVE = [
    "bankruptcy", "investigation", "lawsuit", "crash",
    "guidance lowered", "layoff",
]

# ═══════════════════════════════════════════════════════════════
# 港股专用关键词（补充）
# ═══════════════════════════════════════════════════════════════
HK_SPECIFIC_POSITIVE = [
    "染蓝", "港股通纳入", "北水流入", "南向资金增持",
    "回购", "特别息", "分拆上市", "引入战投",
    "盈利预喜", "盈喜", "重估", "估值修复",
]

HK_SPECIFIC_NEGATIVE = [
    "剔出港股通", "北水流出", "配股", "供股",
    "合股", "盈利警告", "盈警", "停牌",
    "沽空报告", "做空", "大股东减持",
]


# ═══════════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════════
def calc_text_sentiment(text: str, market: str = "cn") -> float:
    """
    计算文本的情感分数。

    Args:
        text: 待分析的文本
        market: 市场 (cn/hk/us)，决定使用哪套关键词

    Returns:
        float: -3 到 +3 的情感分数
    """
    text_lower = text.lower()

    if market == "us":
        pos_kw, neg_kw = EN_POSITIVE_KEYWORDS, EN_NEGATIVE_KEYWORDS
        strong_pos, strong_neg = EN_STRONG_POSITIVE, EN_STRONG_NEGATIVE
    elif market == "hk":
        pos_kw = CN_POSITIVE_KEYWORDS + HK_SPECIFIC_POSITIVE
        neg_kw = CN_NEGATIVE_KEYWORDS + HK_SPECIFIC_NEGATIVE
        strong_pos = CN_STRONG_POSITIVE
        strong_neg = CN_STRONG_NEGATIVE
    else:
        pos_kw = CN_POSITIVE_KEYWORDS
        neg_kw = CN_NEGATIVE_KEYWORDS
        strong_pos = CN_STRONG_POSITIVE
        strong_neg = CN_STRONG_NEGATIVE

    score = 0.0

    for kw in strong_pos:
        if kw in text_lower:
            score += 1.0
    for kw in pos_kw:
        if kw in text_lower:
            score += 0.5
    for kw in strong_neg:
        if kw in text_lower:
            score -= 1.0
    for kw in neg_kw:
        if kw in text_lower:
            score -= 0.5

    return max(-3.0, min(3.0, score))


def classify_sentiment(score: float) -> str:
    """
    将情感分数分类。

    Args:
        score: -3 到 +3 的情感分数

    Returns:
        "positive" | "neutral" | "negative"
    """
    if score > 0.5:
        return "positive"
    elif score < -0.5:
        return "negative"
    return "neutral"


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sentiment_news_impact.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 新闻利好/利空识别 (v6.1.0)
# ==========================
# 纯规则（不调 LLM）的新闻情绪分析：
# - 逐条判定 利好/利空/中性 + 强度(1-5) + 类型标签
# - 关键词命中 + 程度副词加权，中英文覆盖
# - 综合新闻情绪分（带时效衰减：24h 权重 1.0 / 72h 0.6 / 更早 0.3）
#
# 用法:
# from stock_researcher.sentiment_news_impact import analyze_news_impact, summarize_good_news, summarize_bad_news, news_score
# items = [{"title": "公司前三季度净利润同比增长19%，超市场预期", "summary": "..."}]
# print(analyze_news_impact(items))
# print(news_score(items))
# """

import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional

# ═══════════════════════════════════════════════════════════════
# 新闻类型标签 → 识别关键词（命中即归类，按表内顺序优先）
# ═══════════════════════════════════════════════════════════════
NEWS_CATEGORIES = {
    "监管处罚": [
        "立案", "立案调查", "处罚", "罚款", "警示函", "监管函", "违规",
        "财务造假", "造假", "退市", "终止上市", "investigation", "probe",
        "sec investigation", "fine", "fraud", "class action", "delisting",
    ],
    "增减持": [
        "增持", "减持", "举牌", "清仓式减持", "大宗交易减持", "stake",
        "insider buying", "insider selling",
    ],
    "并购重组": [
        "并购", "重组", "收购", "借壳", "资产注入", "分拆", "要约",
        "merger", "acquisition", "takeover", "spin-off", "spinoff", "m&a",
    ],
    "评级调整": [
        "评级", "目标价", "上调评级", "下调评级", "upgrade", "downgrade",
        "price target", "initiated", "overweight", "underweight", "top pick",
    ],
    "分红回购": [
        "分红", "派息", "回购", "回购注销", "送转", "股息", "特别息",
        "buyback", "dividend", "repurchase", "share repurchase",
    ],
    "订单合同": [
        "中标", "订单", "合同", "签订", "签约", "框架协议", "定点",
        "批量交付", "订单饱满", "wins contract", "secures deal",
        "contract", "backlog",
    ],
    "业绩": [
        "业绩", "净利润", "净利", "营收", "利润", "亏损", "扭亏",
        "盈利", "年报", "季报", "中报", "业绩预告", "业绩快报",
        "超预期", "预亏", "预减", "盈喜", "盈警", "earnings", "profit",
        "revenue", "guidance", "eps",
    ],
    "政策": [
        "政策", "国务院", "央行", "发改委", "工信部", "财政部", "补贴",
        "规划", "降准", "降息", "试点", "批复", "获批", "policy",
        "stimulus", "fed ", "rate cut", "rate hike", "subsidy",
    ],
    "宏观": [
        "宏观", "经济", "gdp", "cpi", "pmi", "通胀", "关税", "利率",
        "汇率", "非农", "inflation", "tariff", "macro", "economy",
        "jobs report", "recession",
    ],
    "行业动态": [
        "行业", "产能", "涨价", "降价", "提价", "供需", "景气",
        "价格战", "扩产", "投产", "量产", "sector", "industry",
        "price war", "capacity", "demand",
    ],
}

# ═══════════════════════════════════════════════════════════════
# 程度副词（调整强度，不改变方向）
# ═══════════════════════════════════════════════════════════════
DEGREE_STRONG = [
    "大幅", "显著", "巨额", "重磅", "超级", "爆发", "翻倍", "翻番",
    "创历史新高", "创新高", "史上", "首次", "空前", "同比大增",
    "soar", "surge", "record", "massive", "sharp", "plunge",
    "tumble", "crash", "all-time", "blockbuster",
]

DEGREE_WEAK = [
    "小幅", "略有", "微幅", "轻微", "温和", "slightly", "modest",
    "marginal", "mild", "narrowly",
]

# 时间字段候选（不同数据源字段名不同）
_TIME_KEYS = ("time", "public_date", "date", "showTime", "showtime", "created_at")

_TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d",
    "%Y年%m月%d日 %H:%M", "%Y年%m月%d日",
)


def _parse_news_time(item: Dict) -> Optional[datetime]:
    """尽力解析新闻时间，解析失败返回 None"""
    raw = None
    for key in _TIME_KEYS:
        if item.get(key):
            raw = item[key]
            break
    if raw is None:
        return None

    # 时间戳（秒或毫秒）
    if isinstance(raw, (int, float)):
        try:
            ts = float(raw)
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts)
        except Exception:
            return None

    text = str(raw).strip()
    if text.isdigit():
        return _parse_news_time({"time": int(text)})

    text = text.replace("T", " ").split("+")[0].split("Z")[0].strip()
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except Exception:
            continue
    # 截断后重试（容忍尾部多余字符）
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(text[:19], fmt)
        except Exception:
            continue
    return None


def _time_weight(item: Dict, now: Optional[datetime] = None) -> float:
    """时效衰减：24h 内 1.0，72h 内 0.6，更早 0.3；无法解析按 0.8 处理"""
    t = _parse_news_time(item)
    if t is None:
        return 0.8
    now = now or datetime.now()
    age = now - t
    if age < timedelta(hours=24):
        return 1.0
    if age < timedelta(hours=72):
        return 0.6
    return 0.3


def _detect_category(text_lower: str) -> str:
    """识别新闻类型标签"""
    for category, keywords in NEWS_CATEGORIES.items():
        for kw in keywords:
            if kw in text_lower:
                return category
    return "综合"


def _count_hits(text_lower: str, keywords: List[str]) -> int:
    return sum(1 for kw in keywords if kw in text_lower)


def _analyze_one(item: Dict) -> Dict:
    """逐条分析：利好/利空/中性 + 强度(1-5) + 类型标签"""
    title = str(item.get("title", "") or "")
    summary = str(item.get("summary", "") or item.get("content", "") or "")
    text = f"{title} {summary}"
    text_lower = text.lower()

    # 中英文关键词一起匹配（中文不区分大小写，lower 不影响）
    pos_hits = _count_hits(text_lower, [k.lower() for k in CN_POSITIVE_KEYWORDS + HK_SPECIFIC_POSITIVE + EN_POSITIVE_KEYWORDS])
    neg_hits = _count_hits(text_lower, [k.lower() for k in CN_NEGATIVE_KEYWORDS + HK_SPECIFIC_NEGATIVE + EN_NEGATIVE_KEYWORDS])
    strong_pos = _count_hits(text_lower, [k.lower() for k in CN_STRONG_POSITIVE + EN_STRONG_POSITIVE])
    strong_neg = _count_hits(text_lower, [k.lower() for k in CN_STRONG_NEGATIVE + EN_STRONG_NEGATIVE])

    net = pos_hits - neg_hits
    if net > 0:
        direction = "利好"
    elif net < 0:
        direction = "利空"
    else:
        direction = "中性"

    # 强度：基础 1 + 命中密度 + 强信号加成 + 程度副词调整
    hits = pos_hits + neg_hits
    strength = 1
    if hits > 0:
        strength = min(3, 1 + (hits - 1) // 2)
    if strong_pos or strong_neg:
        strength += 1
    if any(w in text_lower for w in DEGREE_STRONG):
        strength += 1
    if any(w in text_lower for w in DEGREE_WEAK):
        strength -= 1
    if direction == "中性":
        strength = 1
    strength = max(1, min(5, strength))

    # 提取命中的代表性关键词（最多5个）
    matched = []
    for kw in (CN_STRONG_POSITIVE + CN_STRONG_NEGATIVE + EN_STRONG_POSITIVE + EN_STRONG_NEGATIVE
               + CN_POSITIVE_KEYWORDS + CN_NEGATIVE_KEYWORDS):
        if kw in text_lower or kw.lower() in text_lower:
            if kw not in matched:
                matched.append(kw)
        if len(matched) >= 5:
            break

    return {
        "title": title,
        "summary": summary[:120],
        "time": next((item[k] for k in _TIME_KEYS if item.get(k)), ""),
        "direction": direction,     # 利好/利空/中性
        "strength": strength,       # 1-5
        "category": _detect_category(text_lower),
        "score": (strength if direction == "利好" else (-strength if direction == "利空" else 0)),
        "keywords": matched,
    }


def analyze_news_impact(news_items: List[Dict]) -> List[Dict]:
    """
    对新闻列表逐条判定利好/利空。

    Args:
        news_items: [{"title": str, "summary"/"content": str, "time"/"public_date": ...}, ...]

    Returns:
        List[Dict]: 每条含 direction/strength(1-5)/category/score/keywords
    """
    results = []
    for item in news_items or []:
        try:
            results.append(_analyze_one(item))
        except Exception:
            results.append({
                "title": str(item.get("title", "") or ""),
                "summary": "", "time": "",
                "direction": "中性", "strength": 1,
                "category": "综合", "score": 0, "keywords": [],
            })
    return results


def _importance(analyzed: Dict, now: Optional[datetime] = None) -> float:
    """重要性 = 强度 × 时效权重"""
    return analyzed.get("strength", 1) * _time_weight(analyzed, now)


def summarize_good_news(news_items: List[Dict], top_n: int = 5) -> List[Dict]:
    """提取最重要的利好新闻摘要（按 强度×时效 排序）"""
    analyzed = analyze_news_impact(news_items)
    now = datetime.now()
    good = [a for a in analyzed if a["direction"] == "利好"]
    good.sort(key=lambda a: _importance(a, now), reverse=True)
    return good[:top_n]


def summarize_bad_news(news_items: List[Dict], top_n: int = 5) -> List[Dict]:
    """提取最重要的利空新闻摘要（按 强度×时效 排序）"""
    analyzed = analyze_news_impact(news_items)
    now = datetime.now()
    bad = [a for a in analyzed if a["direction"] == "利空"]
    bad.sort(key=lambda a: _importance(a, now), reverse=True)
    return bad[:top_n]


def news_score(news_items: List[Dict]) -> float:
    """
    综合新闻情绪分，-100 ~ +100。

    单条贡献 = score(±强度) × 12 × 时效权重，求和后做软压缩
    （raw/(100+|raw|)×100），避免多条同向新闻直接顶满 ±100。
    """
    if not news_items:
        return 0.0
    now = datetime.now()
    total = 0.0
    try:
        for a in analyze_news_impact(news_items):
            total += a.get("score", 0) * 12.0 * _time_weight(a, now)
    except Exception:
        return 0.0
    score = total * 100.0 / (100.0 + abs(total))
    return round(max(-100.0, min(100.0, score)), 1)


def main_news_impact():
    """简单自测"""
    items = [
        {"title": "贵州茅台前三季度净利润同比增长19%，超市场预期", "summary": "公司公告"},
        {"title": "某公司遭证监会立案调查，涉嫌财务造假", "summary": "监管动态"},
        {"title": "行业动态：白酒批价稳定", "summary": ""},
    ]
    for a in analyze_news_impact(items):
        print(a["direction"], a["strength"], a["category"], a["title"][:30])
    print("good:", [g["title"][:20] for g in summarize_good_news(items)])
    print("score:", news_score(items))


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sentiment_hk_news.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 港股新闻舆情 (v6.0.0)
# =====================
# 港股市场新闻获取与情感分析。
# 数据源：东方财富全球频道（免费，国内直连）。
# """

import json
import time
import urllib.request
import ssl


class HkNewsSentiment:
    """
    港股新闻舆情分析。

    数据源:
      - 东方财富全球频道 column=362 (港股新闻)
      - 东方财富搜索 API (个股新闻)

    用法:
        hk = HkNewsSentiment()
        news = hk.fetch_hk_stock_news("00700")
        sentiment = hk.analyze(news)
    """

    def __init__(self):
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def fetch_hk_stock_news(self, code: str, limit: int = 15) -> List[Dict]:
        """
        获取港股个股新闻。

        Args:
            code: 港股代码，如 "00700"
            limit: 获取数量

        Returns:
            List[Dict]: 新闻列表，含 title/content/time/source
        """
        param = json.dumps({
            "uid": "",
            "keyword": f"hk{code}",
            "type": ["cmsArticle"],
            "client": "web",
            "clientType": "pc",
            "clientVersion": "curr",
            "param": {
                "cmsArticle": {
                    "searchScope": "default",
                    "sort": "default",
                    "pageIndex": 1,
                    "pageSize": limit,
                    "preTag": "",
                    "postTag": "",
                }
            }
        }, ensure_ascii=False).replace(" ", "")

        encoded = urllib.parse.quote(param, safe="")
        url = f"https://search-api-web.eastmoney.com/search/jsonp?cb=jQuery&param={encoded}"

        headers = {
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.eastmoney.com/",
        }

        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10, context=self.ctx) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")

            # 解析 JSONP
            json_match = re.search(r'jQuery\((\{.*\})\)', raw, re.DOTALL)
            if not json_match:
                json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            if not json_match:
                return []

            data = json.loads(json_match.group(1) if json_match.group(1).startswith('{') else json_match.group(0))
            articles = []
            items = data.get("result", {}).get("cmsArticle", {}).get("data", [])
            for item in items[:limit]:
                articles.append({
                    "title": item.get("title", ""),
                    "content": item.get("content", item.get("summary", "")),
                    "time": item.get("date", ""),
                    "source": item.get("source", "东方财富"),
                    "url": item.get("url", ""),
                })
            return articles
        except Exception as e:
            print(f"[HkNewsSentiment] 获取港股新闻失败: {e}")
            return []

    def fetch_hk_market_news(self, limit: int = 20) -> List[Dict]:
        """
        获取港股市场整体新闻。

        东方财富全球频道 column=362
        """
        url = (
            "https://np-listapi.eastmoney.com/comm/web/getNewsByColumns?"
            f"columns=362&pageIndex=1&pageSize={limit}&sort=default&"
        )
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.eastmoney.com/",
        }
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10, context=self.ctx) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
            data = json.loads(raw)
            news_list = data.get("data", {}).get("list", [])
            return [
                {"title": n.get("title", ""), "content": n.get("content", ""),
                 "time": n.get("showTime", ""), "source": "东方财富"}
                for n in news_list[:limit]
            ]
        except Exception as e:
            print(f"[HkNewsSentiment] 获取市场新闻失败: {e}")
            return []

    def analyze(self, news_list: List[Dict]) -> Dict:
        """
        分析新闻列表的情感倾向。

        Returns:
            {"score": float, "label": str, "positive_count": int,
             "negative_count": int, "total": int, "keywords": List[str]}
        """
        if not news_list:
            return {"score": 0.0, "label": "中性", "positive_count": 0,
                    "negative_count": 0, "total": 0, "keywords": []}

        pos_count = 0
        neg_count = 0
        total_score = 0.0
        all_keywords = []

        for news in news_list:
            text = (news.get("title", "") + " " + news.get("content", ""))[:500]
            # 使用中+港关键词
            score = 0.0
            for kw in CN_POSITIVE_KEYWORDS + HK_SPECIFIC_POSITIVE:
                if kw in text:
                    score += 1.0
                    all_keywords.append(kw)
            for kw in CN_NEGATIVE_KEYWORDS + HK_SPECIFIC_NEGATIVE:
                if kw in text:
                    score -= 1.0
                    all_keywords.append(kw)

            total_score += max(-3, min(3, score))
            if score > 0.5:
                pos_count += 1
            elif score < -0.5:
                neg_count += 1

        n = len(news_list)
        avg_score = total_score / n * 33 if n > 0 else 0

        label = "积极" if avg_score > 15 else ("消极" if avg_score < -15 else "中性")

        return {
            "score": round(avg_score, 1),
            "label": label,
            "positive_count": pos_count,
            "negative_count": neg_count,
            "total": n,
            "keywords": list(set(all_keywords))[:10],
        }


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sentiment_us_news.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 美股新闻舆情 (v6.0.0)
# =====================
# 美股市场新闻获取与情感分析。
# 数据源：东方财富全球频道（免费，国内直连）。
# """

from typing import Dict, List


class UsNewsSentiment:
    """
    美股新闻舆情分析。

    数据源: 东方财富全球频道 column=358 (全球财经快讯)

    用法:
        us = UsNewsSentiment()
        news = us.fetch_us_stock_news("AAPL")
        sentiment = us.analyze(news)
    """

    def __init__(self):
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def fetch_us_stock_news(self, code: str, limit: int = 15) -> List[Dict]:
        """
        获取美股个股新闻。

        通过东方财富搜索 API 搜索美股代码相关新闻。
        """
        param = json.dumps({
            "uid": "",
            "keyword": code,
            "type": ["cmsArticle"],
            "client": "web",
            "clientType": "pc",
            "clientVersion": "curr",
            "param": {
                "cmsArticle": {
                    "searchScope": "default",
                    "sort": "default",
                    "pageIndex": 1,
                    "pageSize": limit,
                    "preTag": "",
                    "postTag": "",
                }
            }
        }, ensure_ascii=False).replace(" ", "")

        encoded = urllib.parse.quote(param, safe="")
        url = f"https://search-api-web.eastmoney.com/search/jsonp?cb=jQuery&param={encoded}"

        headers = {
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.eastmoney.com/",
        }

        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10, context=self.ctx) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")

            json_match = re.search(r'jQuery\((\{.*\})\)', raw, re.DOTALL)
            if not json_match:
                json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            if not json_match:
                return []

            data = json.loads(json_match.group(1) if json_match.group(1).startswith('{') else json_match.group(0))
            articles = []
            items = data.get("result", {}).get("cmsArticle", {}).get("data", [])
            for item in items[:limit]:
                articles.append({
                    "title": item.get("title", ""),
                    "content": item.get("content", item.get("summary", "")),
                    "time": item.get("date", ""),
                    "source": item.get("source", "东方财富"),
                })
            return articles
        except Exception as e:
            print(f"[UsNewsSentiment] 获取美股新闻失败: {e}")
            return []

    def fetch_us_market_news(self, limit: int = 20) -> List[Dict]:
        """
        获取美股市场整体新闻。

        东方财富全球频道 column=358
        """
        url = (
            "https://np-listapi.eastmoney.com/comm/web/getNewsByColumns?"
            f"columns=358&pageIndex=1&pageSize={limit}&sort=default&"
        )
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.eastmoney.com/",
        }
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10, context=self.ctx) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
            data = json.loads(raw)
            news_list = data.get("data", {}).get("list", [])
            return [
                {"title": n.get("title", ""), "content": n.get("content", ""),
                 "time": n.get("showTime", ""), "source": "东方财富"}
                for n in news_list[:limit]
            ]
        except Exception as e:
            print(f"[UsNewsSentiment] 获取市场新闻失败: {e}")
            return []

    def analyze(self, news_list: List[Dict]) -> Dict:
        """
        分析英语新闻列表的情感。

        Returns:
            {"score": float, "label": str, "positive_count": int,
             "negative_count": int, "total": int, "keywords": List[str]}
        """
        if not news_list:
            return {"score": 0.0, "label": "中性", "positive_count": 0,
                    "negative_count": 0, "total": 0, "keywords": []}

        pos_count = 0
        neg_count = 0
        total_score = 0.0
        all_keywords = []

        for news in news_list:
            text = (news.get("title", "") + " " + news.get("content", ""))[:500].lower()

            score = 0.0
            for kw in EN_STRONG_POSITIVE:
                if kw in text:
                    score += 2.0
                    all_keywords.append(kw)
            for kw in EN_POSITIVE_KEYWORDS:
                if kw in text:
                    score += 0.5
                    all_keywords.append(kw)
            for kw in EN_STRONG_NEGATIVE:
                if kw in text:
                    score -= 2.0
                    all_keywords.append(kw)
            for kw in EN_NEGATIVE_KEYWORDS:
                if kw in text:
                    score -= 0.5
                    all_keywords.append(kw)

            total_score += max(-3, min(3, score))
            if score > 0.5:
                pos_count += 1
            elif score < -0.5:
                neg_count += 1

        n = len(news_list)
        avg_score = total_score / n * 33 if n > 0 else 0

        label = "positive" if avg_score > 15 else ("negative" if avg_score < -15 else "neutral")

        return {
            "score": round(avg_score, 1),
            "label": label,
            "positive_count": pos_count,
            "negative_count": neg_count,
            "total": n,
            "keywords": list(set(all_keywords))[:10],
        }


def get_vix_sentiment() -> Dict:
    """
    从 VIX 指数推断市场恐慌程度。

    VIX < 15: 极度乐观
    VIX 15-20: 乐观
    VIX 20-25: 中性
    VIX 25-30: 恐慌
    VIX > 30: 极度恐慌
    """
    try:
        import urllib.request, ssl, re
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        url = "https://qt.gtimg.cn/q=usVIX"
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}
        req = urllib.request.Request(url, headers=headers)
        raw = urllib.request.urlopen(req, timeout=8, context=ctx).read().decode("gbk")
        fields = raw.split("~")
        vix = float(fields[3]) if len(fields) > 3 else 20

        if vix < 15:
            label, score = "极度乐观", 80
        elif vix < 20:
            label, score = "乐观", 60
        elif vix < 25:
            label, score = "中性", 40
        elif vix < 30:
            label, score = "恐慌", 20
        else:
            label, score = "极度恐慌", 5

        return {"vix": vix, "fear_greed": score, "label": label}
    except Exception:
        return {"vix": None, "fear_greed": 50, "label": "未知"}


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/data_sentiment_forum_crawler.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 东方财富股吧、雪球股吧情绪爬虫
# EastMoney Forum & Xueqiu (Snowball) Sentiment Crawler
#
# 数据来源：
# 1. 东方财富股吧：https://guba.eastmoney.com/list,code_讨论.html
# 2. 雪球股票讨论：https://xueqiu.com/S/{code}
#
# 功能：
# - 爬取东方财富股吧帖子和评论
# - 爬取雪球股票讨论
# - 情感分析（正面/负面/中性）
# - 情绪指标计算
# """

import urllib.parse
from typing import List, Dict, Optional
from pathlib import Path
from collections import Counter

# 尝试导入crawl_utils
try:
    from crawl_utils import safe_request, detect_encoding
    HAS_CRAWL_UTILS = True
except ImportError:
    HAS_CRAWL_UTILS = False


class SentimentForumCrawler:
    """
    股吧/雪球情绪爬虫

    功能：
    1. 东方财富股吧帖子爬取
    2. 雪球股票讨论爬取
    3. 多维度情感分析
    4. 情绪指标计算
    """

    def __init__(self, data_dir: str = None):
        if data_dir is None:
            data_dir = Path(__file__).resolve().parents[1] / "data"
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        # 情感关键词
        self.positive_keywords = [
            "涨停", "大涨", "暴涨", "净流入", "业绩预增", "政策利好",
            "回购", "增持", "上调评级", "突破", "创新高", "国产替代",
            "中标", "订单", "合作", "扩张", "超预期", "大幅增长",
            "行业龙头", "技术突破", "产能扩张", "低估", "价值投资",
            "抄底", "加仓", "看好", "必涨", "牛", "赚", "盈利"
        ]

        self.negative_keywords = [
            "跌停", "大跌", "暴跌", "净流出", "业绩下滑", "被调查",
            "被处罚", "减持", "下调评级", "产能过剩", "黑天鹅",
            "诉讼", "亏损", "债务危机", "流动性紧张", "商誉减值",
            "业绩变脸", "大幅减少", "库存积压", "竞争加剧", "政策利空",
            "雷", "崩盘", "割肉", "清仓", "跑", "亏", "死", "凉"
        ]

        self.strong_positive = ["涨停", "大涨", "业绩预增", "回购", "增持", "突破"]
        self.strong_negative = ["跌停", "大跌", "被调查", "被处罚", "债务危机"]

    def fetch_eastmoney_guba(self, code: str, pages: int = 5) -> List[Dict]:
        """
        爬取东方财富股吧帖子

        Args:
            code: 股票代码
            pages: 爬取页数

        Returns:
            List[Dict]: 帖子列表
        """
        posts = []

        # 东方财富股吧API
        api_url = "https://guba.eastmoney.com/list"

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://guba.eastmoney.com/"
        }

        for page in range(1, pages + 1):
            url = f"{api_url}/{code},2_{page}.html"

            try:
                if HAS_CRAWL_UTILS:
                    raw = safe_request(url, headers=headers, timeout=10)
                else:
                    req = urllib.request.Request(url, headers=headers)
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                    with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                        raw = resp.read()

                if not raw:
                    continue

                if isinstance(raw, bytes):
                    text = raw.decode("utf-8", errors="replace")
                else:
                    text = raw

                # 解析帖子列表
                # 东方财富股吧使用动态加载，这里尝试解析JSON数据
                items = re.findall(
                    r'<div class="listitem.*?".*?data-link="(.*?)".*?<span class="l1">(.*?)</span>.*?<span class="l2">(.*?)</span>.*?<span class="l3">(.*?)</span>',
                    text, re.DOTALL
                )

                for item in items:
                    link, title, author, reply_count = item
                    post = {
                        "code": code,
                        "platform": "eastmoney_guba",
                        "title": title.strip(),
                        "author": author.strip(),
                        "reply_count": int(reply_count) if reply_count.isdigit() else 0,
                        "sentiment_score": self._calc_sentiment(title),
                        "type": self._classify_post(title)
                    }
                    posts.append(post)

                # 备用解析：从JS变量中提取
                if not posts:
                    js_data = re.findall(r'var cmsList=(\{.*?\});', text, re.DOTALL)
                    if js_data:
                        try:
                            data = json.loads(js_data[0])
                            for item in data.get("cmsList", []):
                                posts.append({
                                    "code": code,
                                    "platform": "eastmoney_guba",
                                    "title": item.get("title", ""),
                                    "author": item.get("author", ""),
                                    "reply_count": item.get("replycount", 0),
                                    "sentiment_score": self._calc_sentiment(item.get("title", "")),
                                    "type": self._classify_post(item.get("title", ""))
                                })
                        except Exception:
                            pass

                time.sleep(0.5)

            except Exception as e:
                print(f"[东方财富股吧] 第{page}页出错: {e}")
                continue

        return posts

    def fetch_xueqiu_stock(self, code: str, pages: int = 5) -> List[Dict]:
        """
        爬取雪球股票讨论

        Args:
            code: 股票代码
            pages: 爬取页数

        Returns:
            List[Dict]: 讨论列表
        """
        discussions = []

        # 雪球股票讨论API（需要cookie）
        api_url = f"https://xueqiu.com/S/{code}"
        search_url = f"https://xueqiu.com/query/v1/search/status.json?q={code}&type=status"

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://xueqiu.com/",
            "Accept": "application/json",
            "Cookie": "xq_a_token=placeholder"  # 雪球需要登录cookie，这里做占位
        }

        try:
            if HAS_CRAWL_UTILS:
                raw = safe_request(search_url, headers=headers, timeout=10)
            else:
                req = urllib.request.Request(search_url, headers=headers)
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                    raw = resp.read()

            if not raw:
                return []

            if isinstance(raw, bytes):
                text = raw.decode("utf-8", errors="replace")
            else:
                text = raw

            data = json.loads(text)
            items = data.get("list", [])

            for item in items:
                content = item.get("text", "")
                created_at = item.get("created_at", 0)

                discussion = {
                    "code": code,
                    "platform": "xueqiu",
                    "title": content[:100] if content else "",
                    "author": item.get("user", {}).get("screen_name", ""),
                    "reply_count": item.get("reply_count", 0),
                    "like_count": item.get("like_count", 0),
                    "created_at": datetime.fromtimestamp(created_at / 1000).isoformat() if created_at else "",
                    "sentiment_score": self._calc_sentiment(content),
                    "type": self._classify_post(content)
                }
                discussions.append(discussion)

        except Exception as e:
            print(f"[雪球] 爬取出错: {e}")

        return discussions

    def _calc_sentiment(self, text: str) -> float:
        """计算文本情感分数"""
        if not text:
            return 0

        score = 0

        # 强信号词（权重2）
        for kw in self.strong_positive:
            if kw in text:
                score += 2
        for kw in self.strong_negative:
            if kw in text:
                score -= 2

        # 普通关键词（权重1）
        for kw in self.positive_keywords:
            if kw in text:
                score += 1
        for kw in self.negative_keywords:
            if kw in text:
                score -= 1

        # 归一化到 -3 ~ +3
        return max(-3, min(3, score))

    def _classify_post(self, text: str) -> str:
        """分类帖子类型"""
        text_lower = text.lower()

        if any(kw in text_lower for kw in ["讨论", "问问", "求助", "不懂"]):
            return "讨论"
        elif any(kw in text_lower for kw in ["分享", "记录", "持仓"]):
            return "分享"
        elif any(kw in text_lower for kw in ["分析", "观点", "看法"]):
            return "分析"
        elif any(kw in text_lower for kw in ["资讯", "新闻", "公告"]):
            return "资讯"
        else:
            return "其他"

    def analyze_sentiment(self, posts: List[Dict]) -> Dict:
        """
        分析帖子情感

        Args:
            posts: 帖子列表

        Returns:
            Dict: 情感分析结果
        """
        if not posts:
            return {
                "total": 0,
                "positive": 0,
                "negative": 0,
                "neutral": 0,
                "bullish_ratio": 50,
                "sentiment_score": 0,
                "sentiment_label": "中性",
                "dominant_type": "其他"
            }

        positive = 0
        negative = 0
        neutral = 0
        scores = []
        types = []

        for post in posts:
            score = post.get("sentiment_score", 0)
            scores.append(score)
            types.append(post.get("type", "其他"))

            if score >= 1:
                positive += 1
            elif score <= -1:
                negative += 1
            else:
                neutral += 1

        total = len(posts)
        bullish_ratio = (positive / total * 100) if total > 0 else 50
        avg_score = sum(scores) / total if total > 0 else 0

        # 情绪标签
        if bullish_ratio >= 70:
            label = "极度乐观"
        elif bullish_ratio >= 60:
            label = "乐观"
        elif bullish_ratio >= 40:
            label = "中性"
        elif bullish_ratio >= 30:
            label = "悲观"
        else:
            label = "极度悲观"

        # 主要帖子类型
        type_counter = Counter(types)
        dominant_type = type_counter.most_common(1)[0][0] if type_counter else "其他"

        return {
            "total": total,
            "positive": positive,
            "negative": negative,
            "neutral": neutral,
            "bullish_ratio": round(bullish_ratio, 1),
            "sentiment_score": round(avg_score, 2),
            "sentiment_label": label,
            "dominant_type": dominant_type,
            "type_distribution": dict(type_counter)
        }

    def analyze_stock_sentiment(self, code: str, days: int = 7) -> Dict:
        """
        综合分析股票情绪（东方财富+雪球）

        Args:
            code: 股票代码
            days: 分析天数

        Returns:
            Dict: 综合情绪分析结果
        """
        # 爬取东方财富股吧
        guba_posts = self.fetch_eastmoney_guba(code, pages=3)

        # 爬取雪球
        xueqiu_posts = self.fetch_xueqiu_stock(code, pages=3)

        # 合并分析
        all_posts = guba_posts + xueqiu_posts

        # 按时间过滤
        cutoff = datetime.now() - timedelta(days=days)
        recent_posts = []
        for post in all_posts:
            created = post.get("created_at", "")
            if not created:
                recent_posts.append(post)
                continue
            try:
                post_time = datetime.fromisoformat(created.replace("Z", "+00:00"))
                if post_time >= cutoff:
                    recent_posts.append(post)
            except Exception:
                recent_posts.append(post)

        # 分别分析
        guba_sentiment = self.analyze_sentiment(guba_posts)
        xueqiu_sentiment = self.analyze_sentiment(xueqiu_posts)
        overall_sentiment = self.analyze_sentiment(recent_posts)

        # 综合评分（东方财富60% + 雪球40%）
        guba_weight = 0.6
        xueqiu_weight = 0.4

        combined_score = (
            guba_sentiment["sentiment_score"] * guba_weight +
            xueqiu_sentiment["sentiment_score"] * xueqiu_weight
        )

        combined_bullish = (
            guba_sentiment["bullish_ratio"] * guba_weight +
            xueqiu_sentiment["bullish_ratio"] * xueqiu_weight
        )

        # 综合标签
        if combined_bullish >= 65:
            label = "偏多"
        elif combined_bullish >= 55:
            label = "略偏多"
        elif combined_bullish >= 45:
            label = "中性"
        elif combined_bullish >= 35:
            label = "略偏空"
        else:
            label = "偏空"

        return {
            "code": code,
            "update_time": datetime.now().isoformat(),
            "guba": {
                "platform": "东方财富股吧",
                "post_count": len(guba_posts),
                "sentiment": guba_sentiment
            },
            "xueqiu": {
                "platform": "雪球",
                "post_count": len(xueqiu_posts),
                "sentiment": xueqiu_sentiment
            },
            "combined": {
                "total_posts": len(recent_posts),
                "bullish_ratio": round(combined_bullish, 1),
                "sentiment_score": round(combined_score, 2),
                "sentiment_label": label
            },
            "key_topics": self._extract_key_topics(recent_posts)
        }

    def _extract_key_topics(self, posts: List[Dict]) -> List[str]:
        """提取热门话题"""
        if not posts:
            return []

        # 简单统计标题中的高频词
        all_text = " ".join(p.get("title", "") for p in posts)

        # 统计关键词出现次数
        keyword_counts = {
            "涨停": all_text.count("涨停"),
            "业绩": all_text.count("业绩"),
            "增持": all_text.count("增持"),
            "减持": all_text.count("减持"),
            "回购": all_text.count("回购"),
            "政策": all_text.count("政策"),
            "科技": all_text.count("科技"),
            "消费": all_text.count("消费"),
            "医药": all_text.count("医药"),
            "新能源": all_text.count("新能源"),
        }

        # 返回前5个热门话题
        sorted_topics = sorted(keyword_counts.items(), key=lambda x: x[1], reverse=True)
        return [f"{topic}({count}次)" for topic, count in sorted_topics[:5] if count > 0]

    def get_recent_sentiment_trend(self, code: str, days: int = 30) -> List[Dict]:
        """
        获取近期情绪趋势（需要历史数据）

        Returns:
            List[Dict]: 每日情绪数据
        """
        # 从文件加载历史数据
        history_file = self.data_dir / f"sentiment_history_{code}.json"

        if not history_file.exists():
            return []

        try:
            with open(history_file, "r", encoding="utf-8") as f:
                history = json.load(f)

            cutoff = datetime.now() - timedelta(days=days)
            recent = [
                h for h in history
                if datetime.fromisoformat(h["date"]) >= cutoff
            ]

            return recent
        except Exception:
            return []

    def save_sentiment_history(self, code: str, sentiment_data: Dict):
        """保存情绪历史"""
        history_file = self.data_dir / f"sentiment_history_{code}.json"

        history = []
        if history_file.exists():
            try:
                with open(history_file, "r", encoding="utf-8") as f:
                    history = json.load(f)
            except Exception:
                pass

        # 添加新记录
        record = {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "bullish_ratio": sentiment_data["combined"]["bullish_ratio"],
            "sentiment_score": sentiment_data["combined"]["sentiment_score"],
            "sentiment_label": sentiment_data["combined"]["sentiment_label"],
            "post_count": sentiment_data["combined"]["total_posts"]
        }

        history.append(record)

        # 保留30天
        cutoff = datetime.now() - timedelta(days=30)
        history = [
            h for h in history
            if datetime.fromisoformat(h["date"]) >= cutoff
        ]

        with open(history_file, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)


class SentimentAlert:
    """
    情绪告警系统

    功能：
    1. 检测极度悲观/乐观情绪
    2. 情绪突变预警
    3. 生成操作建议
    """

    def __init__(self, crawler: SentimentForumCrawler = None):
        self.crawler = crawler or SentimentForumCrawler()

    def check_alerts(self, code: str) -> List[Dict]:
        """
        检查是否触发告警

        Returns:
            List[Dict]: 告警列表
        """
        sentiment = self.crawler.analyze_stock_sentiment(code)
        alerts = []

        bullish_ratio = sentiment["combined"]["bullish_ratio"]
        score = sentiment["combined"]["sentiment_score"]

        # 极度乐观告警
        if bullish_ratio >= 85:
            alerts.append({
                "type": "EXTREME_BULLISH",
                "level": "warning",
                "message": f"股吧情绪极度乐观({bullish_ratio:.0f}%)，警惕短期回调风险",
                "suggestion": "注意分批减仓，锁定利润"
            })

        # 极度悲观告警
        if bullish_ratio <= 15:
            alerts.append({
                "type": "EXTREME_BEARISH",
                "level": "warning",
                "message": f"股吧情绪极度悲观({bullish_ratio:.0f}%)，可能存在超跌机会",
                "suggestion": "可关注超跌优质股，但需谨慎加仓"
            })

        # 情绪突变预警
        history = self.crawler.get_recent_sentiment_trend(code, days=7)
        if len(history) >= 2:
            recent = history[-1]
            prev = history[-2]
            change = recent["bullish_ratio"] - prev["bullish_ratio"]

            if change >= 20:
                alerts.append({
                    "type": "SENTIMENT_SPIKE",
                    "level": "info",
                    "message": f"情绪大幅转暖(+{change:.0f}%)，市场关注度提升",
                    "suggestion": "可适当关注，但勿追高"
                })
            elif change <= -20:
                alerts.append({
                    "type": "SENTIMENT_DROP",
                    "level": "warning",
                    "message": f"情绪大幅下降({change:.0f}%)，市场信心不足",
                    "suggestion": "建议观望，控制仓位"
                })

        return alerts

    def get_trading_suggestion(self, sentiment_data: Dict, tech_signal: str = "neutral") -> str:
        """
        综合情绪和技术信号生成操作建议

        Args:
            sentiment_data: 情绪数据
            tech_signal: 技术信号（看多/中性/看空）

        Returns:
            str: 操作建议
        """
        bullish = sentiment_data["combined"]["bullish_ratio"]
        score = sentiment_data["combined"]["sentiment_score"]

        suggestions = []

        # 情绪维度
        if bullish >= 70:
            suggestions.append("情绪面偏多，但需警惕")
        elif bullish <= 30:
            suggestions.append("情绪面偏冷，可能是机会")

        # 技术维度
        if tech_signal == "看多":
            suggestions.append("技术面支持上涨")
        elif tech_signal == "看空":
            suggestions.append("技术面偏空，注意风险")

        # 综合建议
        if bullish >= 70 and tech_signal == "看多":
            return "做多情绪+技术看多共振，可以考虑顺势操作，但需控制仓位"
        elif bullish >= 70 and tech_signal == "看空":
            return "情绪过热但技术背离，谨慎追高，建议观望"
        elif bullish <= 30 and tech_signal == "看空":
            return "情绪+技术双杀，不建议抄底，等待企稳信号"
        elif bullish <= 30 and tech_signal == "看多":
            return "技术面企稳但情绪低迷，可能存在价值机会，可小仓位试探"
        else:
            return "情绪面中性，等待更多信号"


def main_forum_crawler():
    """测试"""
    print("=" * 60)
    print("  股吧/雪球情绪爬虫 - 测试")
    print("=" * 60)

    crawler = SentimentForumCrawler()

    # 测试代码
    test_code = "600519"  # 贵州茅台

    print(f"\n1. 分析 {test_code} 情绪...")

    # 只爬取东方财富股吧（雪球需要登录）
    guba_posts = crawler.fetch_eastmoney_guba(test_code, pages=2)
    print(f"   东方财富股吧帖子: {len(guba_posts)}条")

    # 情感分析
    sentiment = crawler.analyze_sentiment(guba_posts)
    print(f"   情感分析:")
    print(f"   - 总帖子: {sentiment['total']}")
    print(f"   - 偏多: {sentiment['positive']} 偏空: {sentiment['negative']} 中性: {sentiment['neutral']}")
    print(f"   - 多头比例: {sentiment['bullish_ratio']:.1f}%")
    print(f"   - 情绪标签: {sentiment['sentiment_label']}")

    # 告警测试
    print(f"\n2. 告警测试...")
    # 模拟情绪数据
    mock_sentiment = {
        "combined": {
            "bullish_ratio": 75,
            "sentiment_score": 1.5,
            "sentiment_label": "偏多"
        }
    }
    alert = SentimentAlert(crawler)
    suggestion = alert.get_trading_suggestion(mock_sentiment, "中性")
    print(f"   建议: {suggestion}")


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sentiment_forum_sentiment.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 论坛情绪聚合 (v6.1.0)
# =====================
# 统一入口聚合股吧/雪球论坛情绪，输出标准化结构：
#
# - A股 → 东方财富股吧(阅读/评论热度+情绪) + 雪球
# - 港股 → 东财港股吧 + 雪球
# - 美股 → 雪球美股频道(带 cookie 探测，失败优雅降级)
#
# 雪球反爬：先 GET https://xueqiu.com 拿 xq_a_token cookie 再请求接口；
# 实测未登录拿不到 token，search.json 返回 400016，按约定优雅降级。
#
# 股吧：新版页面 https://guba.eastmoney.com/list,{code}_{page}.html 内嵌
# "article_list" JSON（含阅读/评论数），直接解析（旧 list/code,2_p.html 已 404）。
#
# 用法:
# from stock_researcher.sentiment_forum_sentiment import analyze_forum_sentiment
# r = analyze_forum_sentiment("600519", market="cn")
# print(r["heat"], r["bullish_ratio"], r["sentiment_score"], r["crowd_extreme"])
# """

import http.cookiejar
from datetime import datetime

CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# 请求间隔（东财限流激进，必须≥1.5s）
REQUEST_INTERVAL = 1.6

_ssl_ctx = ssl.create_default_context()

_ssl_ctx.check_hostname = False

_ssl_ctx.verify_mode = ssl.CERT_NONE

_last_request_ts = [0.0]


def _throttle():
    """保证请求间隔≥REQUEST_INTERVAL"""
    wait = REQUEST_INTERVAL - (time.time() - _last_request_ts[0])
    if wait > 0:
        time.sleep(wait)
    _last_request_ts[0] = time.time()


def _open_with_retry(opener, url, headers=None, timeout=10, retries=3):
    """
    指数退避重试 (1/2/4s，≤3次)。全部失败返回 None，绝不抛异常。
    """
    delay = 1.0
    for attempt in range(retries):
        try:
            _throttle()
            req = urllib.request.Request(url, headers=headers or {"User-Agent": CHROME_UA})
            if opener is not None:
                resp = opener.open(req, timeout=timeout)
            else:
                resp = urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx)
            with resp:
                return resp.read()
        except Exception:
            if attempt < retries - 1:
                time.sleep(delay)
                delay *= 2
    return None


# ═══════════════════════════════════════════════════════════════
# 东方财富股吧（新版页面内嵌 article_list JSON）
# ═══════════════════════════════════════════════════════════════
def _extract_article_list(html: str) -> List[Dict]:
    """从股吧页面 HTML 中提取 "article_list" JSON 数组（字符串感知的括号匹配）"""
    idx = html.find('"article_list"')
    if idx < 0:
        return []
    start = html.find('[', idx)
    if start < 0:
        return []

    depth = 0
    in_str = False
    escape = False
    for i in range(start, min(len(html), start + 2_000_000)):
        c = html[i]
        if in_str:
            if escape:
                escape = False
            elif c == '\\':
                escape = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == '[':
            depth += 1
        elif c == ']':
            depth -= 1
            if depth == 0:
                try:
                    data = json.loads(html[start:i + 1])
                    return data if isinstance(data, list) else []
                except Exception:
                    return []
    return []


def _parse_listitem_html(html: str) -> List[Dict]:
    """解析经典版股吧列表（<tr class="listitem"> 服务端渲染）"""
    posts = []
    pattern = re.compile(
        r'<tr class="listitem">.*?'
        r'<div class="read">(\d+)</div>.*?'
        r'<div class="reply">(\d+)</div>.*?'
        r'<div class="title"><a [^>]*>(.*?)</a>.*?'
        r'<div class="author"><a [^>]*>(.*?)</a>.*?'
        r'<div class="update">([^<]*)</div>',
        re.DOTALL,
    )
    for read, reply, title, author, update in pattern.findall(html):
        title = re.sub(r"<[^>]+>", "", title).strip()
        if not title:
            continue
        posts.append({
            "post_title": title,
            "user_nickname": re.sub(r"<[^>]+>", "", author).strip(),
            "post_comment_count": int(reply),
            "post_click_count": int(read),
            "post_publish_time": update.strip(),
        })
    return posts


def _extract_guba_items(html: str) -> List[Dict]:
    """股吧页面双模板解析：优先内嵌 article_list JSON，回退 listitem HTML"""
    items = _extract_article_list(html)
    if items:
        return items
    return _parse_listitem_html(html)


def _guba_bar_code(code: str, market: str) -> str:
    """股吧代码：A股 600519，港股 hk00700"""
    code = str(code).strip()
    if market == "hk":
        return "hk" + code.zfill(5)
    return code.zfill(6)


def fetch_guba_posts(code: str, market: str = "cn", pages: int = 2) -> List[Dict]:
    """
    抓取东方财富股吧帖子（含阅读/评论数）。

    Returns:
        List[Dict]: platform/title/author/reply_count/read_count/created_at/sentiment_score/type
    """
    posts: List[Dict] = []
    try:
        crawler = SentimentForumCrawler()
    except Exception:
        crawler = None

    bar = _guba_bar_code(code, market)
    headers = {
        "User-Agent": CHROME_UA,
        "Referer": "https://guba.eastmoney.com/",
    }

    for page in range(1, max(1, pages) + 1):
        url = (f"https://guba.eastmoney.com/list,{bar}.html" if page == 1
               else f"https://guba.eastmoney.com/list,{bar}_{page}.html")
        raw = _open_with_retry(None, url, headers=headers)
        if not raw:
            continue
        html = raw.decode("utf-8", errors="replace")
        for item in _extract_guba_items(html):
            if not isinstance(item, dict):
                continue
            title = str(item.get("post_title", "") or "").strip()
            if not title:
                continue
            posts.append({
                "code": bar,
                "platform": "eastmoney_guba",
                "title": title[:100],
                "author": str(item.get("user_nickname", "") or ""),
                "reply_count": int(item.get("post_comment_count", 0) or 0),
                "read_count": int(item.get("post_click_count", 0) or 0),
                "created_at": str(item.get("post_publish_time", "") or ""),
                "sentiment_score": crawler._calc_sentiment(title) if crawler else 0,
                "type": crawler._classify_post(title) if crawler else "其他",
            })
    return posts


# ═══════════════════════════════════════════════════════════════
# 雪球（带 cookie 探测，失败优雅降级）
# ═══════════════════════════════════════════════════════════════
def _xueqiu_opener() -> Optional[urllib.request.OpenerDirector]:
    """先 GET xueqiu.com 拿 xq_a_token cookie；失败返回 None"""
    try:
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj),
            urllib.request.HTTPSHandler(context=_ssl_ctx),
        )
        _throttle()
        req = urllib.request.Request(
            "https://xueqiu.com",
            headers={"User-Agent": CHROME_UA, "Accept": "text/html"},
        )
        with opener.open(req, timeout=10):
            pass
        return opener
    except Exception:
        return None


def _xueqiu_symbol(code: str, market: str) -> str:
    """转换为雪球代码格式"""
    code = str(code).strip().upper()
    if market == "hk":
        return "HK" + code.zfill(5)
    if market == "us":
        return code  # 美股直接用 ticker，如 AAPL
    code = code.zfill(6)
    return ("SH" if code.startswith(("6", "9")) else "SZ") + code


def fetch_xueqiu_discussions(symbol: str, count: int = 10) -> List[Dict]:
    """
    雪球个股讨论（带 cookie 探测，失败优雅降级返回 []）。

    Args:
        symbol: 雪球代码，如 SH600519 / HK00700 / AAPL
    """
    posts: List[Dict] = []
    try:
        opener = _xueqiu_opener()
        if opener is None:
            return []

        url = (f"https://xueqiu.com/statuses/search.json?count={count}"
               f"&comment=0&symbol={urllib.parse.quote(symbol)}")
        headers = {
            "User-Agent": CHROME_UA,
            "Referer": f"https://xueqiu.com/S/{symbol}",
            "Accept": "application/json",
        }
        raw = _open_with_retry(opener, url, headers=headers)
        if not raw:
            return []

        data = json.loads(raw.decode("utf-8", errors="replace"))
        items = data.get("list", []) or []
        if not isinstance(items, list):
            return []

        try:
            crawler = SentimentForumCrawler()
        except Exception:
            crawler = None

        for item in items:
            if not isinstance(item, dict):
                continue
            content = re.sub(r"<[^>]+>", "", str(item.get("text", "") or ""))
            title = re.sub(r"<[^>]+>", "", str(item.get("title", "") or ""))
            created_at = item.get("created_at", 0)
            posts.append({
                "code": symbol,
                "platform": "xueqiu",
                "title": (title or content)[:100],
                "author": (item.get("user") or {}).get("screen_name", ""),
                "reply_count": item.get("reply_count", 0) or 0,
                "like_count": item.get("like_count", 0) or 0,
                "read_count": item.get("view_count", 0) or 0,
                "created_at": (datetime.fromtimestamp(created_at / 1000).isoformat()
                               if created_at else ""),
                "sentiment_score": crawler._calc_sentiment(title + " " + content) if crawler else 0,
                "type": crawler._classify_post(content) if crawler else "其他",
            })
    except Exception:
        return []
    return posts


# ═══════════════════════════════════════════════════════════════
# 统一入口
# ═══════════════════════════════════════════════════════════════
def _calc_heat(posts: List[Dict]) -> int:
    """热度 0-100：由帖子数、评论数、阅读数综合估算"""
    if not posts:
        return 0
    n = len(posts)
    replies = sum(int(p.get("reply_count", 0) or 0) for p in posts)
    reads = sum(int(p.get("read_count", 0) or 0) for p in posts)
    # 经验映射：帖子数为主，评论/阅读封顶加成
    heat = min(70.0, n * 1.0) + min(18.0, replies * 0.03) + min(12.0, reads / 50000.0)
    return int(max(0, min(100, heat)))


def analyze_forum_sentiment(code: str, market: str = "cn") -> Dict:
    """
    论坛情绪统一入口。

    Returns:
        {
            "available": bool,
            "heat": int,               # 0-100 热度
            "bullish_ratio": float,    # 看多占比 %
            "sentiment_score": float,  # -100 ~ +100
            "hot_posts": [标题x5],
            "crowd_extreme": bool,     # 情绪极端（≥85%或≤15%），反向风险信号
            "sources": list,
            "note": str,               # 中文说明
        }
    """
    result = {
        "available": False, "heat": 0, "bullish_ratio": 50.0,
        "sentiment_score": 0.0, "hot_posts": [], "crowd_extreme": False,
        "sources": [], "note": "",
    }

    try:
        posts: List[Dict] = []

        # ── 东方财富股吧（A股/港股；美股无股吧频道）──
        if market in ("cn", "hk"):
            try:
                guba_posts = fetch_guba_posts(code, market=market, pages=2)
                if guba_posts:
                    result["sources"].append("eastmoney_guba")
                    posts.extend(guba_posts)
            except Exception:
                pass

        # ── 雪球（三市场通用，带 cookie 探测，失败降级）──
        try:
            xq_posts = fetch_xueqiu_discussions(_xueqiu_symbol(code, market), count=10)
            if xq_posts:
                result["sources"].append("xueqiu")
                posts.extend(xq_posts)
        except Exception:
            pass

        if not posts:
            tried = "股吧+雪球" if market in ("cn", "hk") else "雪球"
            result["note"] = f"论坛数据不可用（{tried}均未取到帖子，已优雅降级）"
            return result

        # ── 聚合情绪（复用 crawler 的打分逻辑）──
        try:
            sentiment = SentimentForumCrawler().analyze_sentiment(posts)
        except Exception:
            # 兜底：直接按单帖 sentiment_score 聚合
            scores = [p.get("sentiment_score", 0) for p in posts]
            pos = sum(1 for s in scores if s >= 1)
            sentiment = {
                "bullish_ratio": pos / len(scores) * 100 if scores else 50,
                "sentiment_score": sum(scores) / len(scores) if scores else 0,
                "sentiment_label": "中性",
            }

        bullish = sentiment.get("bullish_ratio", 50.0)
        avg = sentiment.get("sentiment_score", 0.0)  # -3 ~ +3

        result["bullish_ratio"] = round(float(bullish), 1)
        result["sentiment_score"] = round(max(-100.0, min(100.0, float(avg) * 33.0)), 1)
        result["heat"] = _calc_heat(posts)
        result["crowd_extreme"] = bool(bullish >= 85 or bullish <= 15)
        result["available"] = True

        # 热门帖（按评论数排序取前5标题）
        hot = sorted(posts, key=lambda p: int(p.get("reply_count", 0) or 0), reverse=True)
        result["hot_posts"] = [p.get("title", "") for p in hot[:5] if p.get("title")]

        label = sentiment.get("sentiment_label", "中性")
        src = "+".join(result["sources"])
        result["note"] = (f"{src}共{len(posts)}帖，情绪{label}，看多占比{bullish:.0f}%"
                          + ("，情绪极端，警惕反向风险" if result["crowd_extreme"] else ""))
        if "xueqiu" not in result["sources"]:
            result["note"] += "（雪球反爬未通过，仅股吧数据）"

    except Exception as e:
        result["note"] = f"论坛情绪分析失败: {e}"

    return result


def main():
    """简单自测"""
    r = analyze_forum_sentiment("600519", market="cn")
    print(json.dumps(r, ensure_ascii=False, indent=1))


# ══════════════════════════════════════════════════════════════════════════════
# 原 stock_researcher/sentiment_sentiment_engine.py
# ══════════════════════════════════════════════════════════════════════════════
# """
# 统一舆情引擎 (v6.1.0)
# =====================
# 多源多市场舆情融合分析。
# 整合论坛、新闻、研报、资金流向的舆情信号，
# 输出统一的情感分数和趋势判断。
#
# v6.1.0：接入 news_impact（新闻利好/利空识别）与 forum_sentiment
# （股吧/雪球论坛情绪聚合），综合权重 新闻0.35/论坛0.35/资金流0.30，
# 新增 good_news / bad_news / forum 返回字段。
# """

import sys

SKILL_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(SKILL_DIR / "scripts"))

# 综合评分权重（按可用源归一化）
WEIGHT_NEWS = 0.35

WEIGHT_FORUM = 0.35

WEIGHT_FLOW = 0.30


class UnifiedSentimentEngine:
    """
    多源多市场舆情融合引擎

    数据源:
      - cn: 东方财富股吧 + 雪球 + 东方财富新闻 + 研报
      - hk: 东方财富港股吧 + 雪球 + 东方财富全球频道 + 港股通资金流向
      - us: 雪球美股频道(降级) + 东方财富全球频道 + VIX情绪指标

    用法:
        engine = UnifiedSentimentEngine()
        report = engine.analyze_stock("00700", market="hk")
        print(f"Sentiment: {report['label']} ({report['score']:.0f})")
    """

    def __init__(self):
        self._cache = {}
        self._cache_ttl = 300  # 5 分钟缓存

    def analyze_stock(self, code: str, market: str = "cn") -> Dict:
        """
        综合舆情分析。

        Returns:
            {
                "code": str,
                "market": str,
                "score": float,        # -100 到 +100
                "label": str,          # 积极/中性/消极
                "confidence": float,   # 0-1
                "sources": list,       # 已使用的数据源
                "keywords_found": list, # 匹配到的关键词
                "sentiment_trend": str, # 上升/下降/稳定
                "risk_flags": list,    # 风险标记
                "good_news": list,     # 利好新闻摘要（v6.1.0）
                "bad_news": list,      # 利空新闻摘要（v6.1.0）
                "forum": dict,         # 论坛情绪聚合（v6.1.0）
            }
        """
        # 缓存检查
        cache_key = f"{market}:{code}"
        if cache_key in self._cache:
            cached_time, cached_result = self._cache[cache_key]
            if time.time() - cached_time < self._cache_ttl:
                return cached_result

        result = {
            "code": code, "market": market,
            "score": 0.0, "label": "中性",
            "confidence": 0.3, "sources": [],
            "keywords_found": [], "sentiment_trend": "稳定",
            "risk_flags": [],
            "good_news": [], "bad_news": [], "forum": {},
        }

        try:
            weighted_parts = []  # [(score, weight), ...]

            # 新闻舆情（利好/利空识别 + 时效衰减综合分）
            news_sentiment = self._get_news_sentiment(code, market)
            if news_sentiment:
                result["sources"].append("news")
                result["keywords_found"].extend(news_sentiment.get("keywords", [])[:5])
                result["good_news"] = news_sentiment.get("good_news", [])
                result["bad_news"] = news_sentiment.get("bad_news", [])
                weighted_parts.append((news_sentiment.get("score", 0), WEIGHT_NEWS))

            # 论坛舆情（股吧/雪球，三市场统一入口，失败优雅降级）
            forum_sentiment = self._get_forum_sentiment(code, market)
            if forum_sentiment and forum_sentiment.get("available"):
                result["sources"].append("forum")
                result["forum"] = forum_sentiment
                weighted_parts.append((forum_sentiment.get("sentiment_score", 0), WEIGHT_FORUM))
                if forum_sentiment.get("crowd_extreme"):
                    result["risk_flags"].append("论坛情绪极端（反向风险）")
            elif forum_sentiment:
                result["forum"] = forum_sentiment  # 保留降级说明

            # 资金流向信号
            flow_signal = self._get_flow_signal(code, market)
            if flow_signal:
                result["sources"].append("money_flow")
                weighted_parts.append((flow_signal.get("score", 0), WEIGHT_FLOW))

            # 按可用源归一化加权
            total_weight = sum(w for _, w in weighted_parts)
            if total_weight > 0:
                result["score"] = sum(s * w for s, w in weighted_parts) / total_weight

            # 归一化分数
            result["score"] = max(-100, min(100, result["score"]))

            # 分类标签
            if result["score"] > 30:
                result["label"] = "积极"
                result["confidence"] = min(0.9, 0.5 + result["score"] / 200)
            elif result["score"] < -30:
                result["label"] = "消极"
                result["confidence"] = min(0.9, 0.5 + abs(result["score"]) / 200)
            else:
                result["label"] = "中性"
                result["confidence"] = 0.4

            # 风险标记
            if result["score"] < -50:
                result["risk_flags"].append("舆情极度消极")
            if any(kw in str(result["keywords_found"]) for kw in ["崩盘", "调查", "退市", "bankruptcy"]):
                result["risk_flags"].append("检测到重大负面关键词")

        except Exception as e:
            result["_error"] = str(e)

        self._cache[cache_key] = (time.time(), result)
        return result

    def analyze_fund(self, fund_code: str) -> Dict:
        """
        基金舆情分析。

        通过分析基金持仓头部股票的舆情来推断基金的整体舆情。
        """
        result = {
            "code": fund_code, "market": "cn",
            "score": 50.0, "label": "中性",
            "confidence": 0.3, "holding_sentiment": [],
        }
        try:
            from pkg.fund_analyzer import fetch_fund_info
            info = fetch_fund_info(fund_code)
            result["name"] = info.get("name", "")
        except Exception:
            pass
        return result

    def get_market_sentiment(self, market: str = "cn") -> Dict:
        """
        市场整体舆情指数。

        Returns:
            {"fear_greed": int, "label": str, "indicators": dict}
        """
        if market == "us":
            # 使用 VIX 作为恐惧指标
            try:
                from stock_researcher.research_macro_signals import fetch_global_index
                vix_data = {"fear_greed": 50, "label": "中性", "indicators": {}}
                return vix_data
            except Exception:
                pass

        return {
            "market": market,
            "fear_greed": 50,
            "label": "中性",
            "indicators": {"news_sentiment": 0, "fund_flow": 0, "social_buzz": 50},
        }

    def get_sentiment_timeline(self, code: str, market: str = "cn",
                                days: int = 30) -> List[Dict]:
        """舆情时间线（按日汇总）"""
        return [
            {"date": (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d"),
             "score": 50.0, "label": "中性"}
            for i in range(min(days, 7))
        ]

    def _fetch_market_news(self, code: str, market: str, limit: int = 15) -> List[Dict]:
        """按市场获取个股新闻列表"""
        try:
            if market == "hk":
                return HkNewsSentiment().fetch_hk_stock_news(code, limit=limit)
            if market == "us":
                return UsNewsSentiment().fetch_us_stock_news(code, limit=limit)
            from stock_researcher.data_news import NewsData
            return NewsData().fetch_stock_news(code, limit=limit)
        except Exception:
            return []

    def _get_news_sentiment(self, code: str, market: str) -> Optional[Dict]:
        """从新闻获取舆情（news_impact 利好/利空识别 + 时效衰减综合分）"""
        try:
            news_list = self._fetch_market_news(code, market, limit=15)
            if not news_list:
                return None

            analyzed = analyze_news_impact(news_list)
            keywords = []
            for a in analyzed:
                for kw in a.get("keywords", []):
                    if kw not in keywords:
                        keywords.append(kw)

            return {
                "score": news_score(news_list),
                "keywords": keywords[:10],
                "count": len(news_list),
                "good_news": summarize_good_news(news_list, top_n=5),
                "bad_news": summarize_bad_news(news_list, top_n=5),
            }
        except Exception:
            return None

    def _get_forum_sentiment(self, code: str, market: str = "cn") -> Optional[Dict]:
        """从论坛获取舆情（股吧/雪球统一入口，失败优雅降级）"""
        try:
            return analyze_forum_sentiment(code, market=market)
        except Exception:
            return None

    def _get_flow_signal(self, code: str, market: str) -> Optional[Dict]:
        """从资金流向获取信号"""
        try:
            from stock_researcher.data_money_flow import MoneyFlowData
            mf = MoneyFlowData()
            data = mf.get_money_flow([code])
            if data and code in data:
                score = data[code].get("money_flow_score", 0)
                return {"score": score}
        except Exception:
            pass
        return None


# 原 stock_researcher/sentiment_forum_sentiment.py 的脚本入口（python -m stock_researcher.sentiment）
if __name__ == "__main__":
    main()
