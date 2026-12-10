"""
extractors.py —— 凭据与 Cookie 提取器

ChromiumExtractor：读取 Login Data / Cookies 数据库，用 ChromiumCrypto 解密。
FirefoxExtractor ：读取 logins.json / cookies.sqlite，用 FirefoxCrypto 解密。

输出统一为 dict 结构，便于 formatters 层转成各种格式。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import List, Optional

from .sqlite_reader import SqliteReader
from .chromium_crypto import ChromiumCrypto
from .firefox import FirefoxCrypto


# ---------------------------------------------------------------------------
# 统一记录结构
# ---------------------------------------------------------------------------

def _now_ts() -> int:
    return int(datetime.now(timezone.utc).timestamp())


# ---------------------------------------------------------------------------
# Chromium
# ---------------------------------------------------------------------------

class ChromiumExtractor:
    """Chromium 系凭据 + Cookie 提取。"""

    def __init__(self, profile_dir: str, crypto: ChromiumCrypto):
        self.profile_dir = os.path.abspath(profile_dir)
        self.crypto = crypto
        self.login_db = os.path.join(self.profile_dir, "Login Data")
        self.cookies_db = os.path.join(self.profile_dir, "Network", "Cookies")
        # 部分版本 Cookie 直接在 Profile 根
        if not os.path.exists(self.cookies_db):
            self.cookies_db = os.path.join(self.profile_dir, "Cookies")

    # ------------------------------------------------------------- 密码

    def extract_logins(self) -> List[dict]:
        """提取登录密码，返回 dict 列表。"""
        results: List[dict] = []
        if not os.path.exists(self.login_db):
            return results
        with SqliteReader(self.login_db) as db:
            try:
                rows = db.query(
                    "SELECT origin_url, username_value, password_value, "
                    "date_created, date_last_used, times_used, blacklisted_by_user "
                    "FROM logins"
                )
            except Exception:
                # 表名可能是 logins（新）或 login（旧极少见）
                rows = []
        for origin, user, pw_blob, created, last_used, times, blacklisted in rows:
            origin = origin.decode("utf-8", "replace") if origin else ""
            user = user.decode("utf-8", "replace") if user else ""
            password = self.crypto.decrypt_to_str(pw_blob) if pw_blob else ""
            results.append({
                "origin": origin,
                "username": user,
                "password": password or "",
                "decrypted": password is not None,
                "created": self._chromium_ts(created),
                "last_used": self._chromium_ts(last_used),
                "times_used": times or 0,
                "blacklisted": bool(blacklisted),
            })
        return results

    # ------------------------------------------------------------- Cookie

    def extract_cookies(self, host_filter: Optional[str] = None) -> List[dict]:
        """提取 Cookie。host_filter 可限定域名。"""
        results: List[dict] = []
        if not os.path.exists(self.cookies_db):
            return results
        with SqliteReader(self.cookies_db) as db:
            try:
                if host_filter:
                    rows = db.query(
                        "SELECT host_key, name, encrypted_value, path, expires_utc, "
                        "is_secure, is_httponly, samesite, creation_utc, last_access_utc "
                        "FROM cookies WHERE host_key LIKE ?",
                        (f"%{host_filter}%".encode(),),
                    )
                else:
                    rows = db.query(
                        "SELECT host_key, name, encrypted_value, path, expires_utc, "
                        "is_secure, is_httponly, samesite, creation_utc, last_access_utc "
                        "FROM cookies"
                    )
            except Exception:
                rows = []

        for host, name, enc_val, path, expires, secure, httponly, samesite, created, last in rows:
            host = host.decode("utf-8", "replace") if host else ""
            name = name.decode("utf-8", "replace") if name else ""
            value = self.crypto.decrypt_to_str(enc_val) if enc_val else ""
            results.append({
                "host": host,
                "name": name,
                "value": value or "",
                "decrypted": value is not None,
                "path": path.decode("utf-8", "replace") if path else "/",
                "expires": self._chromium_ts(expires),
                "secure": bool(secure),
                "httponly": bool(httponly),
                "samesite": samesite if isinstance(samesite, int) else -1,
                "created": self._chromium_ts(created),
                "last_access": self._chromium_ts(last),
            })
        return results

    @staticmethod
    def _chromium_ts(v) -> Optional[int]:
        """Chromium 时间戳 = 1601-01-01 起的微秒数。"""
        if not v:
            return None
        try:
            v = int(v)
            return v // 1000000 - 11644473600
        except Exception:
            return None


# ---------------------------------------------------------------------------
# Firefox
# ---------------------------------------------------------------------------

class FirefoxExtractor:
    """Firefox 系凭据 + Cookie 提取。"""

    def __init__(self, profile_dir: str, crypto: FirefoxCrypto):
        self.profile_dir = os.path.abspath(profile_dir)
        self.crypto = crypto
        self.logins_json = os.path.join(self.profile_dir, "logins.json")
        self.cookies_db = os.path.join(self.profile_dir, "cookies.sqlite")

    # ------------------------------------------------------------- 密码

    def extract_logins(self) -> List[dict]:
        results: List[dict] = []
        if not os.path.exists(self.logins_json):
            return results
        try:
            with open(self.logins_json, "r", encoding="utf-8", errors="replace") as fh:
                data = json.load(fh)
        except Exception:
            return results

        key = self.crypto.aes_key
        for entry in data.get("logins", []):
            username = self._decrypt_field(entry.get("encryptedUsername"), key)
            password = self._decrypt_field(entry.get("encryptedPassword"), key)
            results.append({
                "origin": entry.get("hostname", ""),
                "username": username or "",
                "password": password or "",
                "decrypted": password is not None,
                "created": entry.get("timeCreated"),
                "last_used": entry.get("timeLastUsed"),
                "times_used": entry.get("timesUsed", 0),
                "blacklisted": False,
            })
        return results

    def _decrypt_field(self, enc: Optional[str], key: Optional[bytes]):
        if not enc or key is None:
            return None
        import base64
        try:
            raw = base64.b64decode(enc)
        except Exception:
            return None
        # Firefox 用 3DES-CBC，IV 固定为 8 个零（NSS SEED 机制）
        from .chromium_crypto import aes_128_cbc_decrypt  # 复用 CBC 去填充
        try:
            if hasattr(self.crypto, "_des3_cbc_decrypt"):
                pt = self.crypto._des3_cbc_decrypt(key[:24], b"\x00" * 8, raw)
            else:
                return None
        except Exception:
            return None
        if pt is None:
            return None
        # 去掉 PKCS 填充
        pad = pt[-1] if pt else 0
        if 0 < pad <= 8:
            pt = pt[:-pad]
        return pt.decode("utf-8", "replace")

    # ------------------------------------------------------------- Cookie

    def extract_cookies(self, host_filter: Optional[str] = None) -> List[dict]:
        results: List[dict] = []
        if not os.path.exists(self.cookies_db):
            return results
        key = self.crypto.aes_key
        with SqliteReader(self.cookies_db) as db:
            try:
                if host_filter:
                    rows = db.query(
                        "SELECT host, name, value, isPrivate, path, expiry, isSecure, "
                        "isHttpOnly, sameSite, creationTime, lastAccessed "
                        "FROM moz_cookies WHERE host LIKE ?",
                        (f"%{host_filter}%".encode(),),
                    )
                else:
                    rows = db.query(
                        "SELECT host, name, value, isPrivate, path, expiry, isSecure, "
                        "isHttpOnly, sameSite, creationTime, lastAccessed "
                        "FROM moz_cookies"
                    )
            except Exception:
                rows = []

        for host, name, value, is_private, path, expiry, secure, httponly, samesite, created, last in rows:
            host = host.decode("utf-8", "replace") if host else ""
            name = name.decode("utf-8", "replace") if name else ""
            val_raw = value if value else b""
            # private cookie 的 value 是加密的
            if is_private and key:
                dec = self._decrypt_cookie_val(val_raw, key)
                value = dec.decode("utf-8", "replace") if dec is not None else ""
            else:
                value = val_raw.decode("utf-8", "replace") if isinstance(val_raw, bytes) else str(val_raw)
            results.append({
                "host": host,
                "name": name,
                "value": value,
                "decrypted": True,
                "path": path.decode("utf-8", "replace") if isinstance(path, bytes) else str(path),
                "expires": expiry if isinstance(expiry, int) else None,
                "secure": bool(secure),
                "httponly": bool(httponly),
                "samesite": samesite if isinstance(samesite, int) else -1,
                "created": created if isinstance(created, int) else None,
                "last_access": last if isinstance(last, int) else None,
            })
        return results

    def _decrypt_cookie_val(self, raw: bytes, key: bytes):
        from .chromium_crypto import aes_128_cbc_decrypt
        try:
            pt = aes_128_cbc_decrypt(key[:16], b"\x00" * 16, raw)
            return pt
        except Exception:
            return None
