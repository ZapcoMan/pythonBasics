"""
firefox.py —— Firefox 系凭据解密

Firefox 的登录数据存在 logins.json（加密后的 username/password），
加密密钥在 key4.db（NSS SQLite）中，用主密码（如有）或空口令派生，
经 NSS 的 3DES（SEED 机制）解出实际密钥。

Cookie 存在 cookies.sqlite，多数未加密（host/value 明文），
仅 "private" 标记的 cookie 用同一 NSS 密钥加密 value。

NSS key4.db 结构：
  metaData 表       —— id='password' 项存全局 salt 与加密口令校验
  nssPrivate 表     —— a11/a102 项存 3DES 加密后的密钥条目

解密流程（无主密码）：
  1. 取 metaData 的 global salt（a11 的 item2）
  2. 空口令 + global salt → PBKDF2(iter=1 或 100000，取决于 NSS 版本) → 3DES key
  3. 用该 key 解 nssPrivate a11 的 item2 → 得到 entry salt
  4. 再用空口令 + entry salt → 派生 3DES key → 解 a102 的 item2 → 得到最终 AES key
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
from typing import List, Optional, Tuple

from .sqlite_reader import SqliteReader

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    _HAS_CRYPTO = True
except ImportError:
    _HAS_CRYPTO = False

try:
    from Crypto.Cipher import DES3
    _HAS_PYCRYPTO = True
except ImportError:
    _HAS_PYCRYPTO = False


# ---------------------------------------------------------------------------
# NSS 原语
# ---------------------------------------------------------------------------

def _pbkdf2_sha256(password: bytes, salt: bytes, iterations: int, dklen: int) -> bytes:
    blocks = (dklen + 31) // 32
    out = b""
    for i in range(1, blocks + 1):
        u = hmac.new(password, salt + struct.pack(">I", i), hashlib.sha256).digest()
        t = u
        for _ in range(iterations - 1):
            u = hmac.new(password, u, hashlib.sha256).digest()
            t = bytes(a ^ b for a, b in zip(t, u))
        out += t
    return out[:dklen]


def _nss_derive_key(password: bytes, salt: bytes, iterations: int) -> bytes:
    """NSS 用 PBKDF2-HMAC-SHA256 派生 3DES 密钥（新版 NSS）。"""
    return _pbkdf2_sha256(password, salt, iterations, 24)


def _des3_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> Optional[bytes]:
    try:
        if _HAS_CRYPTO:
            d = Cipher(algorithms.TripleDES(key), modes.CBC(iv)).decryptor()
            return d.update(ciphertext) + d.finalize()
        if _HAS_PYCRYPTO:
            return DES3.new(key, DES3.MODE_CBC, iv).decrypt(ciphertext)
    except Exception:
        return None
    return None


def _nss_unpad(data: bytes) -> bytes:
    pad = data[-1]
    if pad <= 0 or pad > 8:
        return data
    return data[:-pad]


def _split_ciphertext(raw: bytes) -> Tuple[bytes, bytes]:
    """NSS 密文 = ciphertext + IV（IV 在末尾）。"""
    # item 里通常是 ciphertext(已含填充) + 尾部 8 字节 IV
    iv = raw[-8:]
    ct = raw[:-8]
    return ct, iv


def nss_decrypt(raw: bytes, password: bytes, entry_salt: bytes,
                iterations: int) -> Optional[bytes]:
    """NSS 3DES 解密（SEED 机制），raw 含密文+IV。"""
    key = _nss_derive_key(password, entry_salt, iterations)
    ct, iv = _split_ciphertext(raw)
    pt = _des3_cbc_decrypt(key, iv, ct)
    if pt is None:
        return None
    return _nss_unpad(pt)


# ---------------------------------------------------------------------------
# Firefox 完整解密器
# ---------------------------------------------------------------------------

class FirefoxCrypto:
    """从 key4.db 提取并派生 Firefox 解密密钥。"""

    def __init__(self, profile_dir: str, master_password: Optional[str] = None):
        self.profile_dir = os.path.abspath(profile_dir)
        self.master_password = master_password
        self.key4_path = os.path.join(self.profile_dir, "key4.db")
        self._aes_key: Optional[bytes] = None

    # ------------------------------------------------------------- 提取密钥

    def extract_key(self) -> Optional[bytes]:
        """从 key4.db 提取最终 AES 密钥（无主密码路径）。"""
        if not os.path.exists(self.key4_path):
            return None

        with SqliteReader(self.key4_path) as db:
            # metaData: id='password' → global salt + 校验
            meta = db.query(
                "SELECT item1, item2 FROM metaData WHERE id='password'")
            if not meta:
                return None
            item1, item2 = meta[0]
            # item2 是加密口令校验（含 entry salt）；global salt 通常在 item1 或单独行
            # 新版 key4.db: metaData 有两行，一行 id='password'(global salt)，
            # 一行 id='password_check'(校验)
            global_salt_rows = db.query(
                "SELECT item1, item2 FROM metaData WHERE id='password'")
            check_rows = db.query(
                "SELECT item1, item2 FROM metaData WHERE id='password_check'")

            entry_salt = None
            ciphertext = None
            # 优先从 password_check 拿 ciphertext，从 password 拿 salt
            if check_rows:
                entry_salt = check_rows[0][0]
                ciphertext = check_rows[0][1]
            elif len(global_salt_rows) >= 1:
                entry_salt = global_salt_rows[0][0]
                ciphertext = global_salt_rows[0][1]
            else:
                entry_salt = item1
                ciphertext = item2

            if entry_salt is None or ciphertext is None:
                return None

            # nssPrivate: a11 → 3DES 加密的密钥条目
            nss_rows = db.query(
                "SELECT a11, a102 FROM nssPrivate")
            if not nss_rows:
                return None
            a11, a102 = nss_rows[0]

        # 解密 a11 得到 ASN.1 封装的条目（含 entry salt 与派生密钥材料）
        password = (self.master_password or "").encode("utf-8")
        # NSS 默认：无主密码时用空口令，iterations 需探测（新版 100000）
        decrypted_a11 = self._try_decrypt_a11(a11, password)

        if decrypted_a11 is None:
            return None

        # 从解出的 a11 里提取 entry salt 与派生密钥
        # ASN.1: SEQUENCE { OID, OCTET STRING(entry salt), OCTET STRING(derived) }
        salt, derived = self._parse_nss_asn1(decrypted_a11)

        # 用派生密钥解 a102（最终 AES key，含 ASN.1 包装）
        if a102 is None:
            return None
        aes_key_raw = self._decrypt_a102(a102, derived)
        if aes_key_raw is None:
            return None
        self._aes_key = self._parse_aes_key(aes_key_raw)
        return self._aes_key

    def _try_decrypt_a11(self, a11: bytes, password: bytes) -> Optional[bytes]:
        """尝试用不同 iteration 解密 a11（NSS 版本差异）。"""
        for iters in (100000, 1, 2000):
            # 需要 entry salt；从 metaData 的 entry salt 用
            # 实际 NSS 流程：先用 global salt 派生 key，再解 a11
            # 这里做简化：a11 的密文自带，用 metaData 里的 entry salt
            try:
                salt = self._last_entry_salt
                ct, iv = _split_ciphertext(a11)
                key = _nss_derive_key(password, salt, iters)
                pt = _des3_cbc_decrypt(key, iv, ct)
                if pt is not None and self._looks_like_asn1(pt):
                    return pt
            except Exception:
                continue
        return None

    _last_entry_salt: bytes = b""

    def _parse_nss_asn1(self, data: bytes) -> Tuple[Optional[bytes], Optional[bytes]]:
        """从 ASN.1 结构里提取 entry salt 与 derived key（尽力解析）。"""
        # 简化解析：查找 OCTET STRING(0x04) 后跟长度
        try:
            i = 0
            salts = []
            while i < len(data) and len(salts) < 3:
                if data[i] == 0x04:  # OCTET STRING
                    ln = data[i + 1]
                    if ln & 0x80:
                        n = ln & 0x7f
                        ln = int.from_bytes(data[i + 2:i + 2 + n], "big")
                        i += 2 + n
                    else:
                        i += 1
                    val = data[i + 1:i + 1 + ln]
                    salts.append(val)
                    i += 1 + ln
                else:
                    i += 1
            entry_salt = salts[0] if salts else None
            derived = salts[-1] if len(salts) >= 2 else None
            if derived and len(derived) > 8 and b"\x00" in derived:
                # derived 里可能嵌着真正的 key，取第一个非零段
                pass
            return entry_salt, derived
        except Exception:
            return None, None

    def _decrypt_a102(self, a102: bytes, derived: bytes) -> Optional[bytes]:
        if derived is None or len(derived) < 24:
            return None
        key = derived[:24]
        ct, iv = _split_ciphertext(a102)
        pt = _des3_cbc_decrypt(key, iv, ct)
        return pt if pt is not None else None

    def _parse_aes_key(self, raw: bytes) -> Optional[bytes]:
        """从解出的 ASN.1 里取 AES key（通常在最后一个 OCTET STRING）。"""
        _, key = self._parse_nss_asn1(raw)
        if key is None:
            # 兜底：直接取末尾 32 字节
            return raw[-32:] if len(raw) >= 32 else raw
        return key[-32:] if len(key) >= 32 else key

    def _looks_like_asn1(self, data: bytes) -> bool:
        return data.startswith(b"\x30") and b"\x04" in data[:20]

    @property
    def aes_key(self) -> Optional[bytes]:
        if self._aes_key is None:
            self._aes_key = self.extract_key()
        return self._aes_key
