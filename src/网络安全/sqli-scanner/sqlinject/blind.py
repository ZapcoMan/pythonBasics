"""blind.py - 布尔盲注与时间盲注

detect_bool:   发送 TRUE/FALSE 成对 payload，比对响应差异判定布尔盲注
detect_time:   发送延时 payload，测量响应时间判定时间盲注
"""
from __future__ import annotations

import time
import urllib.parse
import urllib.request
from typing import Dict, Optional, Tuple

from . import payloads as pl


def send_request(
    url: str,
    method: str,
    param: str,
    value: str,
    other_params: Optional[Dict] = None,
    headers: Optional[Dict] = None,
    timeout: int = 15,
) -> Tuple[int, float, str]:
    """发送单个请求，返回 (状态码, 耗时秒, 响应体)。"""
    headers = headers or {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0",
    }
    other = dict(other_params or {})
    other[param] = value

    if method.upper() == "GET":
        sep = "&" if ("?" in url) else "?"
        qs = urllib.parse.urlencode(other)
        full = f"{url}{sep}{qs}"
        req = urllib.request.Request(full, headers=headers)
    else:  # POST
        body = urllib.parse.urlencode(other).encode()
        req = urllib.request.Request(url, data=body, headers=headers)

    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read().decode("utf-8", errors="ignore")
            return resp.status, time.time() - start, data
    except Exception as e:  # noqa: BLE001
        return 0, time.time() - start, str(e)


def _baseline(url, method, param, other_params, headers, timeout, value="1"):
    """取基准响应（正常参数值）。"""
    return send_request(url, method, param, value, other_params, headers, timeout)


def detect_bool(
    url: str,
    method: str,
    param: str,
    other_params: Optional[Dict] = None,
    headers: Optional[Dict] = None,
    threshold: float = 0.1,
    timeout: int = 10,
) -> Optional[Dict]:
    """布尔盲注判定：TRUE/FALSE 响应差异超过阈值即判定为注入点。"""
    for pair in pl.BOOL_PAIRS:
        _, _, resp_true = send_request(url, method, param, pair["true"], other_params, headers, timeout)
        _, _, resp_false = send_request(url, method, param, pair["false"], other_params, headers, timeout)

        # 用简单长度 + 内容差异作为差异度量
        diff = abs(len(resp_true) - len(resp_false))
        # 归一化：若两个响应长度都较大，比较相对差异
        max_len = max(len(resp_true), len(resp_false), 1)
        ratio = diff / max_len

        if ratio > threshold and len(resp_true) != len(resp_false):
            return {
                "type": "boolean",
                "name": pair["name"],
                "true_payload": pair["true"],
                "false_payload": pair["false"],
                "true_len": len(resp_true),
                "false_len": len(resp_false),
                "diff_ratio": round(ratio, 4),
            }
    return None


def detect_time(
    url: str,
    method: str,
    param: str,
    other_params: Optional[Dict] = None,
    headers: Optional[Dict] = None,
    sleep_seconds: float = 5.0,
    threshold: float = 4.0,
    timeout: int = 20,
) -> Optional[Dict]:
    """时间盲注判定：响应耗时超过阈值即判定为注入点。"""
    # 基准耗时
    _, base_time, _ = _baseline(url, method, param, other_params, headers, timeout)

    for p in pl.TIME_PAYLOADS:
        _, elapsed, _ = send_request(url, method, param, p["value"], other_params, headers, timeout)
        if elapsed - base_time >= threshold:
            return {
                "type": "time",
                "name": p["name"],
                "dbms": p.get("dbms", "unknown"),
                "payload": p["value"],
                "elapsed": round(elapsed, 2),
                "baseline": round(base_time, 2),
            }
    return None
