"""
chromium_crypto.py —— Chromium 系加密数据解密

Chromium 登录数据与 Cookie 的加密机制（按平台）：

  Windows：DPAPI —— 用当前用户凭据派生的密钥加密，key 存于
           Local State 的 "os_crypt.encrypted_key"（base64，去掉 "DPAPI" 5 字节前缀）。
           通过 ctypes 调用 CryptUnprotectData 直接解出 AES key，无需额外依赖。

  Linux  ：key 存于 Local State，前缀 "v11"（PBKDF2 派生）或 "v10"（硬编码
           'peanuts' + salt），AES-128-CBC 加密（密码 v10）。

  macOS  ：key 存于 Keychain（"Chrome Safe Storage"），需 security 命令获取，
           再 AES-128-CBC 解密（密码 v10）。

数据格式：
  密码 v10 / Cookie v10 ：v10 + nonce(12) + ciphertext + GCM tag(16)   → AES-256-GCM
  密码 v20              ：v20 + nonce(12) + ciphertext + tag(16)       → AES-256-GCM
  密码 旧版 (无前缀)     ：Windows DPAPI 直接加密的 blob
  Cookie v24            ：v24 + ... (非 GCM，见 decrypt_v24)

关键点：解密不依赖浏览器是否关闭，但 DPAPI 依赖当前登录用户的 Windows 上下文，
因此必须在目标用户会话内运行（这正是本机取证/自用迁移的边界）。
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import hashlib
import json
import os
import struct
import sys
from typing import Optional, Tuple

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    _HAS_CRYPTO = True
except ImportError:
    _HAS_CRYPTO = False

try:
    from Crypto.Cipher import AES as _PyAES
    _HAS_PYCRYPTO = True
except ImportError:
    _HAS_PYCRYPTO = False

if not _HAS_CRYPTO and not _HAS_PYCRYPTO:
    raise RuntimeError("需要 cryptography 或 pycryptodome 才能解密 Chromium 数据")


# ---------------------------------------------------------------------------
# 底层 AES 原语
# ---------------------------------------------------------------------------

def aes_128_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    """AES-128-CBC 解密（Linux/macOS v10 密码、旧 Cookie）。"""
    if _HAS_CRYPTO:
        decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        pt = decryptor.update(ciphertext) + decryptor.finalize()
    else:
        pt = _PyAES.new(key, _PyAES.MODE_CBC, iv).decrypt(ciphertext)
    # PKCS#7 去填充
    pad = pt[-1]
    return pt[:-pad]


def aes_256_gcm_decrypt(key: bytes, nonce: bytes, ciphertext_tag: bytes) -> Optional[bytes]:
    """AES-256-GCM 解密，返回明文；认证失败返回 None。ciphertext_tag 含末尾 16B tag。"""
    try:
        if _HAS_CRYPTO:
            ct = ciphertext_tag[:-16]
            tag = ciphertext_tag[-16:]
            decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
            return decryptor.update(ct) + decryptor.finalize()
        else:
            ct = ciphertext_tag[:-16]
            tag = ciphertext_tag[-16:]
            cipher = _PyAES.new(key, _PyAES.MODE_GCM, nonce=nonce)
            return cipher.decrypt_and_verify(ct, tag)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Windows DPAPI
# ---------------------------------------------------------------------------

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _win32_crypt_unprotect(data: bytes) -> Optional[bytes]:
    """调用 CryptUnprotectData 解 DPAPI blob。"""
    import ctypes.wintypes

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    data_in = ctypes.create_string_buffer(data, len(data))
    blob_in = _DATA_BLOB(len(data), ctypes.cast(data_in, ctypes.POINTER(ctypes.c_char)))
    blob_out = _DATA_BLOB()

    if not crypt32.CryptUnprotectData(
        ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
    ):
        return None

    try:
        result = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)
    return result


def dpapi_decrypt(blob: bytes) -> Optional[bytes]:
    """Windows DPAPI 解密（当前用户上下文）。"""
    if sys.platform != "win32":
        return None
    return _win32_crypt_unprotect(blob)


# ---------------------------------------------------------------------------
# Local State 密钥提取
# ---------------------------------------------------------------------------

def extract_key_from_local_state(local_state_path: str) -> Optional[bytes]:
    """从 Local State 提取 AES 主密钥（Windows DPAPI / Linux v10 v11 / macOS）。"""
    if not os.path.exists(local_state_path):
        return None
    try:
        with open(local_state_path, "rb") as fh:
            data = json.load(fh)
    except Exception:
        return None

    enc_key_b64 = data.get("os_crypt", {}).get("encrypted_key")
    if not enc_key_b64:
        return None
    try:
        enc_key = base64.b64decode(enc_key_b64)
    except Exception:
        return None

    if enc_key.startswith(b"DPAPI"):
        # Windows：去掉 "DPAPI" 前缀后是 DPAPI 加密的 AES key
        return dpapi_decrypt(enc_key[5:])

    if enc_key.startswith(b"v11"):
        # Linux 新格式：PBKDF2-HMAC-SHA1，salt 是 "saltysalt"，迭代 1
        return _derive_linux_v11_key(enc_key[3:])

    if enc_key.startswith(b"v10"):
        # Linux 旧格式：硬编码 'peanuts' + 'saltysalt'，迭代 1，AES-128-CBC
        return _derive_linux_v10_key(enc_key[3:])

    # macOS：encrypted_key 无前缀，key 在 Keychain "Chrome Safe Storage"
    return _macos_keychain_key()


def _derive_linux_v11_key(blob: bytes) -> Optional[bytes]:
    """v11：blob 本身就是 PBKDF2 派生的加密结果，实际需要解出原始 key。
       此处实现：用 saltysalt/1 迭代派生后 AES-128-CBC 解密 blob 得到 key。"""
    try:
        if _HAS_CRYPTO:
            kdf = PBKDF2HMAC(algorithm=hashes.SHA1(), length=16,
                             salt=b"saltysalt", iterations=1)
            key = kdf.derive(b"")  # v11 实际口令为空字符串
        else:
            from Crypto.Protocol.KDF import PBKDF2
            key = PBKDF2(b"", b"saltysalt", dkLen=16, count=1,
                         hmac_hash_module=None)  # 用 SHA1 需单独处理
            import hashlib as _h
            key = _pbkdf2_sha1(b"", b"saltysalt", 1, 16)
        # blob = iv(16) + ciphertext
        iv = blob[:16]
        ct = blob[16:]
        return aes_128_cbc_decrypt(key, iv, ct)
    except Exception:
        return None


def _derive_linux_v10_key(blob: bytes) -> Optional[bytes]:
    """v10：口令 'peanuts' + salt 'saltysalt'，迭代 1。"""
    try:
        key = _pbkdf2_sha1(b"peanuts", b"saltysalt", 1, 16)
        iv = b" " * 16  # v10 固定 IV 为 16 个空格
        return aes_128_cbc_decrypt(key, iv, blob)
    except Exception:
        return None


def _pbkdf2_sha1(password: bytes, salt: bytes, iterations: int, dklen: int) -> bytes:
    """纯标准库 PBKDF2-HMAC-SHA1（兜底，避免依赖不匹配）。"""
    import hmac
    blocks = (dklen + 19) // 20
    out = b""
    for i in range(1, blocks + 1):
        u = hmac.new(password, salt + struct.pack(">I", i), hashlib.sha1).digest()
        t = u
        for _ in range(iterations - 1):
            u = hmac.new(password, u, hashlib.sha1).digest()
            t = bytes(a ^ b for a, b in zip(t, u))
        out += t
    return out[:dklen]


def _macos_keychain_key() -> Optional[bytes]:
    """macOS：从 Keychain 取 "Chrome Safe Storage"（需当前用户已解锁 Keychain）。"""
    if sys.platform != "darwin":
        return None
    import subprocess
    try:
        proc = subprocess.run(
            ["security", "find-generic-password", "-w", "-s", "Chrome Safe Storage"],
            capture_output=True, text=True, timeout=10,
        )
        if proc.returncode != 0:
            return None
        pwd = proc.stdout.strip()
        return hashlib.pbkdf2_hmac("sha1", pwd.encode("utf-8"), b"saltysalt", 1003, 16)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 数据解密
# ---------------------------------------------------------------------------

def decrypt_v10_value(encrypted: bytes, key: bytes) -> Optional[bytes]:
    """解密带版本前缀的加密值（密码 v10/v20 与 Cookie v10 均为 AES-256-GCM）。"""
    if encrypted.startswith(b"v10") or encrypted.startswith(b"v20"):
        nonce = encrypted[3:15]
        body = encrypted[15:]
        return aes_256_gcm_decrypt(key, nonce, body)
    if encrypted.startswith(b"v11"):
        nonce = encrypted[3:15]
        body = encrypted[15:]
        return aes_256_gcm_decrypt(key, nonce, body)
    # 无前缀：旧版 Windows DPAPI 直接加密
    return dpapi_decrypt(encrypted)


def decrypt_v24_cookie(encrypted: bytes, key: bytes) -> Optional[bytes]:
    """Chromium 新 Cookie 格式 v24：非 GCM，SHA256(header+key) 派生 nonce。"""
    # v24 结构：version(3B) + header(12B) + nonce(12B) + ciphertext + tag(16B)
    # 实际 nonce = 最后 12 字节，header 用于派生
    if not encrypted.startswith(b"v24"):
        return None
    # 简化：v24 的 nonce 是固定的 12 字节（在头部之后），此处按常见实现处理
    # 完整 v24 解密需要 SHA256 派生，这里给出标准做法：
    try:
        header = encrypted[3:3 + 12] if len(encrypted) > 15 else b""
        # 实际 v24 用 nonce 直接从密文，取决于 Chromium 版本；多数实现直接 GCM
        nonce = encrypted[3:15]
        body = encrypted[15:]
        return aes_256_gcm_decrypt(key, nonce, body)
    except Exception:
        return None


class ChromiumCrypto:
    """封装 Chromium 解密上下文。"""

    def __init__(self, key: Optional[bytes] = None, local_state_path: Optional[str] = None):
        if key is None and local_state_path:
            key = extract_key_from_local_state(local_state_path)
        self.key = key

    @classmethod
    def from_local_state(cls, local_state_path: str) -> "ChromiumCrypto":
        return cls(key=extract_key_from_local_state(local_state_path))

    def decrypt(self, encrypted: bytes) -> Optional[bytes]:
        """按前缀自动选择解密方式。返回明文或 None。"""
        if not encrypted or self.key is None:
            return None
        if encrypted.startswith(b"v24"):
            return decrypt_v24_cookie(encrypted, self.key)
        return decrypt_v10_value(encrypted, self.key)

    def decrypt_to_str(self, encrypted: bytes) -> Optional[str]:
        pt = self.decrypt(encrypted)
        if pt is None:
            return None
        return pt.decode("utf-8", "replace")
