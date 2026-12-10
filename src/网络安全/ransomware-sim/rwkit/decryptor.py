"""
decryptor.py —— 解密恢复器

用 master key（明文，或从攻击者私钥解封得到）反向解密所有 .rwenc 文件。
解密成功后删除密文，恢复原名。支持 dry-run 只验证不解密。
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import List

from .crypto_engine import CryptoEngine, MalwareKeyError
from .scanner import RANSOM_EXTENSION


@dataclass
class DecryptionStats:
    decrypted: int = 0
    skipped: int = 0
    failed: int = 0
    total_bytes: int = 0
    errors: List[str] = field(default_factory=list)


class Decryptor:
    """批量解密器。"""

    def __init__(self, master_key: bytes, threads: int = 8, verbose: bool = False):
        self.master_key = master_key
        self.threads = max(1, threads)
        self.verbose = verbose
        self.stats = DecryptionStats()
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- 单文件

    def _decrypt_one(self, root: str, path: str, dry_run: bool) -> tuple:
        relpath = os.path.relpath(path, root)
        # 去掉 .rwenc 后缀得到原始相对路径，用于派生密钥
        if not relpath.endswith(RANSOM_EXTENSION):
            return "skip", f"{path}: 非加密文件", 0
        orig_rel = relpath[: -len(RANSOM_EXTENSION)]

        try:
            with open(path, "rb") as fh:
                ciphertext = fh.read()
            plaintext = CryptoEngine.decrypt_bytes(self.master_key, orig_rel, ciphertext)

            if dry_run:
                return "ok", f"{path} -> 可解密 ({len(plaintext)} 字节)", len(plaintext)

            orig_path = path[: -len(RANSOM_EXTENSION)]
            with open(orig_path, "wb") as fh:
                fh.write(plaintext)
            os.remove(path)
            return "ok", f"{path} -> {orig_path}", len(plaintext)
        except MalwareKeyError as exc:
            return "fail", f"{path}: {exc}", 0
        except Exception as exc:
            return "fail", f"{path}: {exc}", 0

    # ---------------------------------------------------------------- 批量

    def run(self, root: str, dry_run: bool = False) -> DecryptionStats:
        root = os.path.abspath(root)
        self.stats = DecryptionStats()

        # 收集所有 .rwenc 文件
        targets = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for fn in filenames:
                if fn.endswith(RANSOM_EXTENSION):
                    targets.append(os.path.join(dirpath, fn))

        if self.verbose:
            mode = "试解密（dry-run）" if dry_run else "解密"
            print(f"[*] 发现 {len(targets)} 个加密文件，开始{mode}...")

        if self.threads == 1 or len(targets) <= 1:
            for path in targets:
                self._record(self._decrypt_one(root, path, dry_run))
        else:
            with ThreadPoolExecutor(max_workers=self.threads) as pool:
                futures = {pool.submit(self._decrypt_one, root, p, dry_run): p for p in targets}
                for fut in as_completed(futures):
                    self._record(fut.result())

        if self.verbose:
            print(f"[*] 完成：解密 {self.stats.decrypted}，跳过 {self.stats.skipped}，"
                  f"失败 {self.stats.failed}")
        return self.stats

    def _record(self, result: tuple):
        status, info, nbytes = result
        with self._lock:
            if status == "ok":
                self.stats.decrypted += 1
                self.stats.total_bytes += nbytes
            elif status == "skip":
                self.stats.skipped += 1
            else:
                self.stats.failed += 1
                self.stats.errors.append(info)
