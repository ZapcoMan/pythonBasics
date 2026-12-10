"""encryptor.py - 批量加密执行器

遍历 scanner 结果，逐个调用 crypto_engine 加密；多线程加速，带进度回传与异常隔离。
"""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, List, Optional, Tuple

from . import crypto_engine, scanner

DEFAULT_THREADS = 8


class Encryptor:
    """文件加密器：持有公钥，支持并发加密 + 回调进度。"""

    def __init__(self, public_pem: bytes, threads: int = DEFAULT_THREADS):
        self.public_pem = public_pem
        self.threads = max(1, threads)
        self.encrypted_count = 0
        self.failed_count = 0
        self.total_bytes = 0
        self._lock = threading.Lock()

    def encrypt_one(self, path: str) -> Tuple[str, bool, Optional[str]]:
        """加密单个文件，返回 (路径, 成功?, 错误)。"""
        try:
            crypto_engine.encrypt_file(path, self.public_pem)
            size = os.path.getsize(path)
            with self._lock:
                self.encrypted_count += 1
                self.total_bytes += size
            return path, True, None
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self.failed_count += 1
            return path, False, str(exc)

    def encrypt_many(
        self,
        files: List[Tuple[str, int]],
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> dict:
        """并发加密文件列表，返回统计 dict。"""
        total = len(files)
        done = 0

        with ThreadPoolExecutor(max_workers=self.threads) as pool:
            futures = {pool.submit(self.encrypt_one, p): p for p, _ in files}
            for fut in as_completed(futures):
                done += 1
                if on_progress:
                    on_progress(done, total)

        return {
            "total": total,
            "encrypted": self.encrypted_count,
            "failed": self.failed_count,
            "total_bytes": self.total_bytes,
        }

    @classmethod
    def run_full(
        cls,
        public_pem: bytes,
        roots: Optional[List[str]] = None,
        threads: int = DEFAULT_THREADS,
        on_scan: Optional[Callable[[List[Tuple[str, int]]], None]] = None,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> dict:
        """一键：扫描 -> 加密，返回统计。"""
        files = scanner.scan(roots)
        if on_scan:
            on_scan(files)
        enc = cls(public_pem, threads)
        return enc.encrypt_many(files, on_progress)
