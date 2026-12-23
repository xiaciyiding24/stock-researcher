#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""持仓跟踪模块: 本地持仓、价格、分析快照与规则警报。"""
import hashlib
import json
import os
import threading
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional


_PATH_LOCKS = {}
_PATH_LOCKS_GUARD = threading.Lock()


@contextmanager
def _locked(path: Path):
    """进程内线程锁 + 跨进程文件锁；失败时不静默丢失数据。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path.resolve())
    with _PATH_LOCKS_GUARD:
        thread_lock = _PATH_LOCKS.setdefault(key, threading.RLock())
    with thread_lock, open(path, "a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _atomic_json(path: Path, value) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class PortfolioTracker:
    """跟踪用户持仓；cost 始终为每股成本，shares 为持股数量。"""

    def __init__(self, data_dir: str = None):
        if data_dir is None:
            data_dir = Path(__file__).resolve().parents[1] / "data"
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.tracking_file = self.data_dir / "stock_tracking.json"
        self.history_dir = self.data_dir / "tracking_history"
        self.history_dir.mkdir(exist_ok=True)
        self._lock = threading.RLock()
        self.tracked_stocks = self._load_tracking()

    def _load_tracking(self) -> Dict:
        if self.tracking_file.exists():
            try:
                with open(self.tracking_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    data.setdefault("stocks", {})
                    data.setdefault("alerts", [])
                    return data
            except (OSError, ValueError, TypeError):
                pass
        return {"stocks": {}, "alerts": []}

    def _save_tracking(self):
        with self._lock:
            _atomic_json(self.tracking_file, self.tracked_stocks)

    @staticmethod
    def _alert_id(code: str, alert_type: str, day: str) -> str:
        raw = f"{code}:{alert_type}:{day}".encode("utf-8")
        return "portfolio-" + hashlib.sha1(raw).hexdigest()[:16]

    def add_stock(self, code: str, name: str = None, cost: float = None,
                  shares: float = None, stop_loss: float = None,
                  take_profit: float = None) -> bool:
        code = str(code).zfill(6)
        now = datetime.now()
        with self._lock:
            self.tracked_stocks["stocks"][code] = {
                "code": code, "name": name or code, "cost": cost,
                "shares": shares, "stop_loss": stop_loss,
                "take_profit": take_profit,
                "added_date": now.strftime("%Y-%m-%d"),
                "last_update": now.strftime("%Y-%m-%d %H:%M"),
                "last_price": None, "last_change_pct": None,
                "alerts_triggered": [],
            }
            self._save_tracking()
        print(f"[跟踪] 已添加 {code} {name or ''}")
        return True

    def remove_stock(self, code: str) -> bool:
        code = str(code).zfill(6)
        with self._lock:
            if code in self.tracked_stocks["stocks"]:
                del self.tracked_stocks["stocks"][code]
                self._save_tracking()
                print(f"[跟踪] 已移除 {code}")
                return True
        return False

    def get_tracked_stocks(self) -> List[Dict]:
        with self._lock:
            return list(self.tracked_stocks["stocks"].values())

    def update_stock_price(self, code: str, price: float,
                           change_pct: float = None) -> bool:
        """更新并持久化行情；旧调用方忽略返回值仍可正常工作。"""
        code = str(code).zfill(6)
        with self._lock:
            stock = self.tracked_stocks["stocks"].get(code)
            if stock is None:
                return False
            stock["last_price"] = price
            stock["last_change_pct"] = change_pct
            stock["last_update"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            self._save_tracking()
            return True

    def check_alerts(self, code: str, current_price: float,
                     tech_data: Dict = None) -> List[Dict]:
        """返回规则警报；同一股票/类型/自然日只产生一个稳定 ID。"""
        code = str(code).zfill(6)
        now = datetime.now()
        day = now.strftime("%Y-%m-%d")
        with self._lock:
            stock = self.tracked_stocks["stocks"].get(code)
            if stock is None:
                return []
            alerts = []
            candidates = []

            stop_loss = stock.get("stop_loss")
            if stop_loss is not None and current_price <= stop_loss:
                candidates.append(("stop_loss", f"触及止损价 {stop_loss:.2f}，当前价格 {current_price:.2f}", "建议减仓或止损"))
            take_profit = stock.get("take_profit")
            if take_profit is not None and current_price >= take_profit:
                candidates.append(("take_profit", f"触及止盈价 {take_profit:.2f}，当前价格 {current_price:.2f}", "建议考虑获利了结"))

            cost = stock.get("cost")
            if cost:
                loss_pct = (current_price - cost) / cost * 100
                if loss_pct <= -10:
                    candidates.append(("loss_warning", f"亏损 {loss_pct:.1f}%，成本价 {cost:.2f}，当前价格 {current_price:.2f}", "注意风险，考虑止损"))
                elif loss_pct >= 20:
                    candidates.append(("profit_warning", f"盈利 {loss_pct:.1f}%，成本价 {cost:.2f}，当前价格 {current_price:.2f}", "注意保护利润"))

            if tech_data:
                rsi = tech_data.get("rsi14", 50)
                if rsi > 80:
                    candidates.append(("overbought", f"RSI超买 {rsi:.0f}", "注意回调风险"))
                elif rsi < 20:
                    candidates.append(("oversold", f"RSI超卖 {rsi:.0f}", "关注反弹机会"))

            history = stock.setdefault("alerts_triggered", [])
            known = {a.get("id") for a in history}
            for alert_type, message, action in candidates:
                alert_id = self._alert_id(code, alert_type, day)
                if alert_id in known:
                    continue
                alert = {
                    "id": alert_id, "type": alert_type, "code": code,
                    "name": stock.get("name", code), "message": message,
                    "time": now.strftime("%Y-%m-%d %H:%M"), "action": action,
                    "processed": False,
                }
                history.append(alert)
                alerts.append(alert)
                known.add(alert_id)
            if alerts:
                self._save_tracking()
            return alerts

    def get_all_alerts(self) -> List[Dict]:
        """获取所有未处理警报（processed 缺省视为未处理）。"""
        return [a for stock in self.get_tracked_stocks()
                for a in stock.get("alerts_triggered", [])
                if not a.get("processed", False)]

    def clear_alerts(self, code: str = None):
        with self._lock:
            if code:
                code = str(code).zfill(6)
                stock = self.tracked_stocks["stocks"].get(code)
                if stock is not None:
                    stock["alerts_triggered"] = []
            else:
                for stock in self.tracked_stocks["stocks"].values():
                    stock["alerts_triggered"] = []
            self._save_tracking()

    def save_snapshot(self, code: str, analysis_data: Dict,
                      as_of: str = None) -> str:
        """追加保存分析快照；同日多次分析不再相互覆盖，返回文件路径。"""
        code = str(code).zfill(6)
        day = date.fromisoformat(str(as_of)[:10]).strftime("%Y-%m-%d") if as_of else date.today().strftime("%Y-%m-%d")
        # code 仅作为文件名，拒绝路径分隔符。
        if "/" in code or "\\" in code or code in (".", ".."):
            raise ValueError("非法股票代码")
        path = self.history_dir / f"{code}_{day}.json"
        with self._lock, _locked(path.with_suffix(".lock")):
            snapshots = []
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        old = json.load(f)
                    snapshots = old if isinstance(old, list) else [old]
                except (OSError, ValueError, TypeError):
                    snapshots = []
            snapshots.append({
                "code": code, "date": day,
                "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "analysis": analysis_data,
            })
            _atomic_json(path, snapshots)
        return str(path)

    def get_tracking_summary(self) -> Dict:
        with self._lock:
            stocks = self.tracked_stocks["stocks"]
            total = len(stocks)
            if total == 0:
                return {"total": 0, "stocks": [], "total_cost": 0.0,
                        "total_value": 0.0, "profit_loss": 0.0,
                        "profit_loss_pct": 0.0, "unpriced_count": 0}

            rows = []
            total_cost = 0.0
            total_value = 0.0
            unpriced = 0
            for code, stock in stocks.items():
                cost = stock.get("cost") or 0
                price = stock.get("last_price") or 0
                shares = stock.get("shares") or 0
                cost_value = cost * shares
                value = price * shares
                total_cost += cost_value
                total_value += value
                if price <= 0 and shares > 0:
                    unpriced += 1
                pnl = value - cost_value
                rows.append({
                    "code": code, "name": stock.get("name", code),
                    "cost": cost, "price": price, "shares": shares,
                    "value": value, "pnl": pnl,
                    "pnl_pct": pnl / cost_value * 100 if cost_value > 0 else 0,
                })

            return {
                "total": total, "total_cost": total_cost,
                "total_value": total_value,
                "profit_loss": total_value - total_cost,
                "profit_loss_pct": (total_value - total_cost) / total_cost * 100 if total_cost > 0 else 0,
                "unpriced_count": unpriced, "stocks": rows,
            }
