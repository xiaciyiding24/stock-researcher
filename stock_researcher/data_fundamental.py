#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
基本面数据获取
Fundamental Data Fetching
东方财富财务API（F10 主要指标 + push2 快照兜底）
"""

import re
import time
import json
from typing import Dict, List, Optional, Tuple

try:
    from crawl_utils import safe_request
    HAS_CRAWL_UTILS = True
except ImportError:
    try:
        from pkg.crawl_utils import safe_request
        HAS_CRAWL_UTILS = True
    except ImportError:
        safe_request = None
        HAS_CRAWL_UTILS = False


class FundamentalData:
    """
    基本面数据获取

    数据来源：东方财富
    - 财务指标: https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/ZYZBAjaxNew
    """

    def __init__(self):
        pass

    def safe_float(self, v, default=0.0):
        try:
            f = float(v)
            # v8.0: 上限 1e10→1e15（修复大市值/大营收被清零）
            return f if abs(f) < 1e15 else default
        except Exception:
            return default

    def fetch_financial_indicators(self, code: str) -> Dict:
        """
        获取财务指标

        Args:
            code: 股票代码，如 "600519"

        Returns:
            Dict: 财务指标
        """
        # 自动判断前缀
        if code.startswith(("6", "5", "9")):
            prefix = "SH"
        else:
            prefix = "SZ"

        url = f"https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/ZYZBAjaxNew?type=0&code={prefix}{code}"

        headers = {
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://emweb.securities.eastmoney.com/"
        }

        try:
            if HAS_CRAWL_UTILS:
                raw = safe_request(url, headers=headers, timeout=8)
                if isinstance(raw, tuple):
                    raw = raw[0]
            else:
                import urllib.request
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    raw = resp.read().decode("utf-8", errors="ignore")

            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", errors="ignore")

            data = json.loads(raw)
            return data
        except Exception as e:
            print(f"[FundamentalData] 获取财务指标失败: {e}")
            return {}

    def parse_financial_data(self, raw: Dict) -> Dict:
        """
        解析财务数据

        Args:
            raw: 原始财务数据

        Returns:
            Dict: 解析后的数据
        """
        result: Dict = {}
        try:
            # 解析最新季度数据
            data_list = raw.get("result", {}).get("data", [])
            if data_list and len(data_list) > 0:
                latest = data_list[0]

                # v8.0: 财务报告期 + 资产负债字段（激活 analyzer 的 data_freshness 时效校验）
                result["report_date"] = str(latest.get("REPORTDATE", ""))[:10]
                for key, field_name in (
                    ("total_assets", "TOTAL_ASSETS"),
                    ("total_liabilities", "TOTAL_LIABILITIES"),
                    ("current_assets", "TOTAL_CURRENT_ASSETS"),
                ):
                    value = latest.get(field_name)
                    if value not in (None, "", "-", "N/A"):
                        result[key] = self.safe_float(value)

                # ROE（v15.0: 对齐 F10 真实键名 ROEJQ，兼容旧 ROE）
                roe_str = latest.get("ROEJQ", latest.get("ROE", ""))
                if roe_str and roe_str not in ("-", "", "N/A"):
                    result["roe"] = self.safe_float(roe_str.replace("%", ""))

                # EPS
                eps_str = latest.get("BASIC_EPS", "")
                if eps_str and eps_str not in ("-", "", "N/A"):
                    result["eps"] = self.safe_float(eps_str)

                # 每股净资产
                bvps_str = latest.get("BPS", "")
                if bvps_str and bvps_str not in ("-", "", "N/A"):
                    result["bvps"] = self.safe_float(bvps_str)

                # 营业收入
                revenue_str = latest.get("TOTAL_OPERATE_INCOME", "")
                if revenue_str and revenue_str not in ("-", "", "N/A"):
                    result["revenue"] = self.safe_float(revenue_str)

                # 净利润
                profit_str = latest.get("PARENT_NETPROFIT", "")
                if profit_str and profit_str not in ("-", "", "N/A"):
                    result["net_profit"] = self.safe_float(profit_str)

                # 资产负债率
                debt_str = latest.get("DEBT_ASSET_RATIO", "")
                if debt_str and debt_str not in ("-", "", "N/A"):
                    result["debt_ratio"] = self.safe_float(debt_str.replace("%", ""))
                else:
                    zcfzl = latest.get("ZCFZL")
                    if zcfzl not in (None, "", "-", "N/A"):
                        result["debt_ratio"] = self.safe_float(str(zcfzl).replace("%", ""))

                # v15.0: 毛利率/净利率/成长（F10 真实键名；缺则不出键=未知，绝不填 0）
                for key, names in (
                    ("gross_margin", ("XSMLL",)),
                    ("net_margin", ("XSJLL",)),
                    ("revenue_yoy", ("TOTALOPERATEREVETZ",)),
                    ("profit_yoy", ("PARENTNETPROFITTZ",)),
                ):
                    if key in result:
                        continue
                    for field_name in names:
                        value = latest.get(field_name)
                        if value not in (None, "", "-", "N/A"):
                            result[key] = self.safe_float(str(value).replace("%", ""))
                            break

        except Exception as e:
            print(f"[FundamentalData] 解析财务数据失败: {e}")

        return result

    def get_valuation(self, code: str, history_len: int = 250) -> Dict:
        """
        获取估值指标（PE/PB/PS等）+ PE/PB 历史序列（v8.0 激活真实历史分位）。

        Args:
            code: 股票代码
            history_len: 拉取历史估值条数（默认 250，供分位计算；旧行为 pageSize=1 无历史）

        Returns:
            Dict: 估值指标（含 pe_history/pb_history/history_dates，时间升序）
        """
        # 使用东方财富估值API（RPT_VALUEANALYSIS_DET 按证券代码过滤，沪深通用）
        # v8.0: pageSize=1→history_len，拉取历史 PE_TTM/PB_MRQ 序列 → 激活 analyzer 真实分位
        url = f"https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_VALUEANALYSIS_DET&columns=ALL&filter=(SECURITY_CODE%3D%22{code}%22)&pageSize={history_len}&sortColumns=TRADE_DATE&sortTypes=-1"

        headers = {
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://data.eastmoney.com/"
        }

        try:
            if HAS_CRAWL_UTILS:
                raw = safe_request(url, headers=headers, timeout=8)
                if isinstance(raw, tuple):
                    raw = raw[0]
            else:
                import urllib.request
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    raw = resp.read().decode("utf-8", errors="ignore")

            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", errors="ignore")
            data = json.loads(raw)
            result = (data.get("result") or {}).get("data") or []
            if not result:
                return {}
            # 接口按 TRADE_DATE 降序返回 → 转升序供分位计算
            rows = sorted(result, key=lambda r: str(r.get("TRADE_DATE", "")))
            latest = rows[-1]
            pe_hist = [self.safe_float(r.get("PE_TTM")) for r in rows]
            pb_hist = [self.safe_float(r.get("PB_MRQ")) for r in rows]
            return {
                "pe": self.safe_float(latest.get("PE_TTM")),
                "pb": self.safe_float(latest.get("PB_MRQ")),
                "ps": self.safe_float(latest.get("PS_TTM")),
                "pcf": self.safe_float(latest.get("PCF_OCF_TTM")),
                "pe_history": pe_hist,
                "pb_history": pb_hist,
                "history_dates": [str(r.get("TRADE_DATE", ""))[:10] for r in rows],
                "history_len": len(rows),
            }
        except Exception as e:
            print(f"[FundamentalData] 获取估值失败: {e}")

        return {}

    def fetch_snapshot_push2(self, code: str) -> Dict:
        """v15.0: push2 快照兜底。只回真实字段，缺则不出键，绝不填 0。"""
        try:
            mkt = "1" if str(code).startswith(("6", "5", "9")) else "0"
            url = f"https://push2.eastmoney.com/api/qt/stock/get?invt=2&fltt=2&fields=f57,f58,f162,f163,f167,f55,f105,f183&secid={mkt}.{code}"
            if not HAS_CRAWL_UTILS:
                return {}
            raw = safe_request(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            if isinstance(raw, tuple):
                raw = raw[0]
            if not raw:
                return {}
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", errors="ignore")
            data = json.loads(raw)
            d = (data.get("data") or {}) if isinstance(data, dict) else {}
            if not d:
                return {}
            out: Dict = {}
            pe = self.safe_float(d.get("f162"), 0)
            pb = self.safe_float(d.get("f167"), 0)
            eps = self.safe_float(d.get("f55"), 0)
            profit = self.safe_float(d.get("f105"), 0)
            revenue = self.safe_float(d.get("f183"), 0)
            if pe > 0:
                out["pe"] = pe
            if pb > 0:
                out["pb"] = pb
            if eps > 0:
                out["eps"] = eps
            if profit > 0:
                out["net_profit"] = profit
            if revenue > 0:
                out["revenue"] = revenue
            if pe > 0 and pb > 0:
                out["roe"] = round(pb / pe * 100, 2)
                out["roe_method"] = "pb_pe_identity"
            if profit > 0 and revenue > 0:
                out["net_margin"] = round(profit / revenue * 100, 2)
            out["source"] = "eastmoney_push2_snapshot"
            out["quality"] = "derived"
            return out
        except Exception as e:
            print(f"[FundamentalData] push2 兜底失败: {e}")
            return {}

    def get_financial_summary(self, code: str) -> Dict:
        """
        获取财务摘要（综合）

        Args:
            code: 股票代码

        Returns:
            Dict: 财务摘要（v15.0: F10 解析为空时自动走 push2 快照兜底，不回零值）
        """
        fin_data = self.fetch_financial_indicators(code)
        parsed = self.parse_financial_data(fin_data)
        if not parsed:
            # v15.0: F10 被反爬挡死 → push2 快照兜底（quality=derived），绝不回零值。
            parsed = self.fetch_snapshot_push2(code)
        valuation = self.get_valuation(code)

        result = {**parsed, **valuation}
        return result