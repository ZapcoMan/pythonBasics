"""detector.py - 注入点自动判定

对单个目标依次执行：
  1. 报错型探测（快速判断）
  2. 布尔盲注探测
  3. 时间盲注探测

返回检测结果字典，含命中的 payload 与注入类型。
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Dict, List, Optional

from . import blind, payloads as pl


def detect_target(
    url: str,
    method: str,
    param: str,
    other_params: Optional[Dict] = None,
    headers: Optional[Dict] = None,
    timeout: int = 15,
    run_bool: bool = True,
    run_time: bool = True,
) -> Optional[Dict]:
    """检测单个目标是否可注入，返回结果或 None。"""
    result = {
        "url": url,
        "method": method,
        "param": param,
        "vulnerable": False,
        "error_payload": None,
        "bool_result": None,
        "time_result": None,
    }

    # 1. 报错型探测
    for p in pl.ERROR_PAYLOADS:
        code, elapsed, body = blind.send_request(
            url, method, param, p["value"], other_params, headers, timeout
        )
        # 常见 SQL 错误特征
        err_sigs = ["SQL syntax", "mysql", "mysqli", "ORA-", "PostgreSQL",
                    "SQLite", "ODBC", "Unclosed quotation", "syntax error",
                    "Warning", "Microsoft OLE DB", "SQLSTATE"]
        if any(sig.lower() in body.lower() for sig in err_sigs):
            result["vulnerable"] = True
            result["error_payload"] = p
            result["type"] = "error"
            return result

    # 2. 布尔盲注
    if run_bool:
        br = blind.detect_bool(url, method, param, other_params, headers, timeout=timeout)
        if br:
            result["vulnerable"] = True
            result["bool_result"] = br
            result["type"] = "boolean"
            return result

    # 3. 时间盲注
    if run_time:
        tr = blind.detect_time(url, method, param, other_params, headers, timeout=timeout)
        if tr:
            result["vulnerable"] = True
            result["time_result"] = tr
            result["type"] = "time"
            return result

    return result if result["vulnerable"] else None


def detect_many(
    targets,
    headers: Optional[Dict] = None,
    timeout: int = 15,
    threads: int = 10,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> List[Dict]:
    """批量检测目标列表（多线程），返回所有命中的结果。

    参数:
      threads: 并发线程数（默认 10）
      on_progress: 进度回调 (已完成数, 总数)
    """
    hits: List[Dict] = []
    total = len(targets)
    done = 0
    lock = threading.Lock()

    def _detect(t):
        return t, detect_target(t.url, t.method, t.param, t.other_params, headers, timeout)

    with ThreadPoolExecutor(max_workers=max(1, threads)) as pool:
        futures = [pool.submit(_detect, t) for t in targets]
        for fut in as_completed(futures):
            t, r = fut.result()
            with lock:
                done += 1
                if r:
                    hits.append(r)
                if on_progress:
                    on_progress(done, total)

    return hits
