"""
sqlite_reader.py —— SQLite 读取与文件锁绕开

运行中的浏览器会独占 SQLite 文件（Windows 上以独占句柄 + WAL 模式打开），
直接 open() 会因文件锁失败。解决方案：先把数据库复制到临时文件再读，
复制不要求独占锁，拿到的是"最近一次 checkpoint"的一致快照。

对 WAL 模式：优先尝试拷贝 -wal 文件（含未 checkpoint 的最新写入），
拷贝失败（被锁）则退化为只读主库（会丢失部分最新记录，但通常够用）。
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
from typing import List, Optional


class SqliteReader:
    """从（可能被锁定的）SQLite 文件安全读取数据。"""

    def __init__(self, db_path: str, copy_dir: Optional[str] = None,
                 cleanup: bool = True):
        self.db_path = os.path.abspath(db_path)
        self.copy_dir = copy_dir or tempfile.mkdtemp(prefix="browserkit_")
        self.cleanup = cleanup
        self._copied: List[str] = []
        self._conn: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------------ 复制

    def copy_locked(self) -> str:
        """把数据库复制到临时目录，返回副本路径。

        绕开运行中浏览器独占锁的三级方案：
          1. open() 直接读字节（共享读模式，多数情况可读）
          2. Windows esentutl /vss（卷影副本，绕开任何独占锁，需管理员）
          3. Windows CopyFileExW（带 COPY_FILE_OPEN_SOURCE_FOR_WRITE 标志）
        """
        os.makedirs(self.copy_dir, exist_ok=True)
        dst = os.path.join(self.copy_dir, os.path.basename(self.db_path))

        copied = False
        # 1. 直接读字节
        try:
            self._read_bytes(self.db_path, dst)
            copied = True
        except OSError:
            pass

        # 2. Windows VSS 卷影复制（绕开独占锁）
        if not copied and sys.platform == "win32":
            try:
                if self._vss_copy(self.db_path, dst):
                    copied = True
            except Exception:
                pass

        # 3. CopyFileExW
        if not copied and sys.platform == "win32":
            try:
                if self._copyfileex(self.db_path, dst):
                    copied = True
            except Exception:
                pass

        if not copied:
            raise PermissionError(
                f"无法读取被锁定的数据库: {self.db_path}（浏览器可能正在独占使用，"
                f"请以管理员权限运行以启用 VSS 卷影复制）"
            )

        self._copied.append(dst)

        # 尝试补 WAL
        wal_src = self.db_path + "-wal"
        if os.path.exists(wal_src):
            wal_dst = dst + "-wal"
            try:
                self._read_bytes(wal_src, wal_dst)
                self._copied.append(wal_dst)
            except OSError:
                pass
        shm_src = self.db_path + "-shm"
        if os.path.exists(shm_src):
            try:
                self._read_bytes(shm_src, dst + "-shm")
            except OSError:
                pass
        return dst

    @staticmethod
    def _read_bytes(src: str, dst: str):
        with open(src, "rb") as fh:
            data = fh.read()
        with open(dst, "wb") as fh:
            fh.write(data)

    @staticmethod
    def _vss_copy(src: str, dst: str) -> bool:
        """Windows 卷影副本复制被锁文件（esentutl /vss）。"""
        import subprocess
        r = subprocess.run(
            ["esentutl.exe", "/y", src, "/d", dst, "/vss", "/o"],
            capture_output=True, timeout=60,
        )
        return r.returncode == 0 and os.path.exists(dst) and os.path.getsize(dst) > 0

    @staticmethod
    def _copyfileex(src: str, dst: str) -> bool:
        """CopyFileExW 带 OPEN_SOURCE_FOR_WRITE 标志复制。"""
        import ctypes
        COPY_FILE_OPEN_SOURCE_FOR_WRITE = 0x00000004
        ok = ctypes.windll.kernel32.CopyFileExW(
            src, dst, None, None, False, COPY_FILE_OPEN_SOURCE_FOR_WRITE
        )
        return bool(ok) and os.path.exists(dst) and os.path.getsize(dst) > 0

    # ------------------------------------------------------------------ 查询

    def query(self, sql: str, params: tuple = ()) -> List[tuple]:
        """执行查询，返回行列表。首次调用时自动打开只读连接。"""
        if self._conn is None:
            copied = self.copy_locked()
            uri = f"file:{copied}?mode=ro&immutable=1"
            self._conn = sqlite3.connect(uri, uri=True)
            self._conn.text_factory = bytes
        cur = self._conn.execute(sql, params)
        return cur.fetchall()

    def tables(self) -> List[str]:
        rows = self.query("SELECT name FROM sqlite_master WHERE type='table'")
        return [r[0].decode("utf-8", "replace") for r in rows]

    # ------------------------------------------------------------------ 清理

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        if self.cleanup:
            for f in self._copied:
                try:
                    os.remove(f)
                except OSError:
                    pass
            try:
                shutil.rmtree(self.copy_dir, ignore_errors=True)
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def copy_locked_db(db_path: str, dest_dir: str) -> str:
    """便捷函数：复制被锁定的数据库到 dest_dir，返回副本路径。"""
    r = SqliteReader(db_path, copy_dir=dest_dir, cleanup=False)
    return r.copy_locked()
