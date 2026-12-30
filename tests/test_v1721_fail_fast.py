# -*- coding: utf-8 -*-
"""v17.2.1 失败快速降级回归：不可重试错误不得触发重试与退避 sleep。

背景：多源降级链路里每个源都无条件做 1s+2s 指数退避，离线或源被封时
一次 build_topdown 能累计上百秒 sleep（实测 127.9s）。判定收敛到
data_errors.is_retryable_error 后，DNS/拒连/TLS/4xx 立即失败。
"""
from __future__ import annotations

import errno
import http.client
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from stock_researcher.data_errors import DataSourceError, is_retryable_error


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid/x", code, "err", {}, None)


NON_RETRYABLE = [
    socket.gaierror(-2, "Name or service not known"),
    ConnectionRefusedError(111, "Connection refused"),
    urllib.error.URLError(socket.gaierror(-2, "no name")),
    urllib.error.URLError(ConnectionRefusedError(111, "refused")),
    _http_error(404),
    _http_error(403),
    ssl.SSLError("certificate verify failed"),
    ValueError("bad payload"),
    OSError("no errno, not a known transient condition"),
]

RETRYABLE = [
    TimeoutError("timed out"),
    socket.timeout("timed out"),
    urllib.error.URLError(socket.timeout("timed out")),
    urllib.error.URLError(TimeoutError("timed out")),
    _http_error(500),
    _http_error(502),
    _http_error(503),
    _http_error(429),
    _http_error(408),
    ConnectionResetError(104, "Connection reset by peer"),
    http.client.IncompleteRead(b"partial"),
    http.client.RemoteDisconnected("remote end closed"),
    OSError(errno.ECONNRESET, "reset"),
    OSError(errno.ETIMEDOUT, "timed out"),
]


@pytest.mark.parametrize("exc", NON_RETRYABLE, ids=lambda e: type(e).__name__ + str(getattr(e, "code", "")))
def test_non_retryable_errors_are_classified(exc):
    assert is_retryable_error(exc) is False


@pytest.mark.parametrize("exc", RETRYABLE, ids=lambda e: type(e).__name__ + str(getattr(e, "code", "")))
def test_retryable_errors_are_classified(exc):
    assert is_retryable_error(exc) is True


def test_none_is_not_retryable():
    assert is_retryable_error(None) is False


@pytest.fixture
def slept(monkeypatch):
    """记录退避 sleep，但不真的等待。"""
    calls = []
    monkeypatch.setattr(time, "sleep", lambda s: calls.append(s))
    return calls


def test_retry_request_fails_fast_on_dns_error(monkeypatch, slept):
    from stock_researcher import data_market

    def boom(*a, **k):
        raise urllib.error.URLError(socket.gaierror(-2, "no name"))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(urllib.error.URLError):
        data_market._retry_request("https://example.invalid/x", max_retries=3)
    assert slept == []


def test_retry_request_still_backs_off_on_transient_error(monkeypatch, slept):
    from stock_researcher import data_market

    def boom(*a, **k):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(urllib.error.URLError):
        data_market._retry_request("https://example.invalid/x", max_retries=3)
    assert slept == [1, 2]


def test_handle_request_marks_non_retryable(monkeypatch, slept):
    from stock_researcher import data_errors

    def boom(*a, **k):
        raise ConnectionRefusedError(111, "refused")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(DataSourceError) as ei:
        data_errors.handle_request("https://example.invalid/x", retries=3)
    assert ei.value.retryable is False
    assert slept == []


def test_eastmoney_client_fails_fast(monkeypatch, slept):
    client_cls = _real_data_global_market().EastMoneyClient
    monkeypatch.setattr(client_cls, "MIN_INTERVAL", 0.0)

    def boom(*a, **k):
        raise urllib.error.URLError(socket.gaierror(-2, "no name"))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    out = client_cls()._get_json("https://example.invalid/x", retries=3)
    assert "_error" in out
    assert slept == []


def test_eastmoney_client_still_backs_off_on_transient(monkeypatch, slept):
    client_cls = _real_data_global_market().EastMoneyClient
    monkeypatch.setattr(client_cls, "MIN_INTERVAL", 0.0)

    def boom(*a, **k):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    out = client_cls()._get_json("https://example.invalid/x", retries=3)
    assert "_error" in out
    assert slept == [1, 2]


def test_research_data_http_get_fails_fast(monkeypatch, slept):
    from stock_researcher import research_data

    def boom(*a, **k):
        raise urllib.error.URLError(ConnectionRefusedError(111, "refused"))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(research_data.DataAccessError):
        research_data._http_get("https://example.invalid/x")
    assert slept == []


def test_source_manager_does_not_retry_fatal_error(monkeypatch, slept):
    from stock_researcher.data_source_manager import DataSource, DataSourceManager

    calls = []

    def fetch(**kwargs):
        calls.append(1)
        raise ConnectionRefusedError(111, "refused")

    src = DataSource(name="t", fetch_func=fetch, timeout=1, max_retries=3)
    with pytest.raises(ConnectionRefusedError):
        DataSourceManager()._fetch_with_retry(src)
    assert len(calls) == 1
    assert slept == []


def _real_crawl_utils():
    """conftest 往 sys.modules 注入了 crawl_utils 桩，这里按路径载入真实模块。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_real_crawl_utils", ROOT / "pkg" / "crawl_utils.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _real_data_global_market():
    """test_v71_analysis 在收集期把该模块换成了桩，按路径载入真实模块。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_real_data_global_market", ROOT / "stock_researcher" / "data_global_market.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_crawl_utils_fails_fast(monkeypatch, slept):
    crawl_utils = _real_crawl_utils()

    def boom(*a, **k):
        raise urllib.error.URLError(socket.gaierror(-2, "no name"))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert crawl_utils.safe_request("https://example.invalid/x", retries=2) is None
    assert slept == []


def test_crawl_utils_still_retries_transient(monkeypatch, slept):
    crawl_utils = _real_crawl_utils()

    def boom(*a, **k):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert crawl_utils.safe_request("https://example.invalid/x", retries=2) is None
    assert slept == [0.5, 1.0]


def test_crawl_utils_classifier_matches_package_one():
    """pkg/crawl_utils 自带同口径判定，避免它反向依赖 stock_researcher。"""
    crawl_utils = _real_crawl_utils()
    for exc in NON_RETRYABLE:
        assert crawl_utils.is_retryable(exc) is False, exc
    for exc in RETRYABLE:
        assert crawl_utils.is_retryable(exc) is True, exc


def test_removed_dead_modules_are_gone():
    """v17.2.1 删除的三个零引用死模块不得复活。"""
    for name in ("report_stock_report_generator", "quantitative_engine",
                 "evolution_backtest_engine"):
        assert not (ROOT / "stock_researcher" / f"{name}.py").exists(), name
        with pytest.raises(ImportError):
            __import__(f"stock_researcher.{name}", fromlist=["*"])
