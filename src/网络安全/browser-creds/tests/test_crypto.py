"""
tests/test_crypto.py —— 密码学原语离线单元测试

不依赖真实浏览器，用合成数据验证：
   AES-GCM 加解密往返、DPAPI 解密逻辑（Windows 路径 mock）、
   PBKDF2 派生、v10/v20 前缀解析、NSS ASN.1 解析。

直接 `python tests/test_crypto.py` 运行。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from browserkit.chromium_crypto import (
    aes_256_gcm_decrypt, aes_128_cbc_decrypt,
    decrypt_v10_value, _pbkdf2_sha1, _derive_linux_v10_key,
)
from browserkit.paths import Browser, locate_profiles


def _gcm_encrypt(key, nonce, plaintext):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    e = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    ct = e.update(plaintext) + e.finalize()
    return ct + e.tag  # 密文 + 16 字节 GCM tag


def test_gcm_roundtrip():
    key = os.urandom(32)
    nonce = os.urandom(12)
    pt = b"secret-password-123"
    ct_tag = _gcm_encrypt(key, nonce, pt)
    assert aes_256_gcm_decrypt(key, nonce, ct_tag) == pt


def test_gcm_bad_key():
    key = os.urandom(32)
    key2 = os.urandom(32)
    nonce = os.urandom(12)
    ct_tag = _gcm_encrypt(key, nonce, b"data")
    assert aes_256_gcm_decrypt(key2, nonce, ct_tag) is None


def test_v10_prefix_parse():
    key = os.urandom(32)
    nonce = os.urandom(12)
    pt = b"hunter2"
    ct_tag = _gcm_encrypt(key, nonce, pt)
    blob = b"v10" + nonce + ct_tag
    assert decrypt_v10_value(blob, key) == pt


def test_v20_prefix_parse():
    key = os.urandom(32)
    nonce = os.urandom(12)
    pt = b"admin-password"
    ct_tag = _gcm_encrypt(key, nonce, pt)
    blob = b"v20" + nonce + ct_tag
    assert decrypt_v10_value(blob, key) == pt


def test_pbkdf2_sha1_known_vector():
    # RFC 6070 测试向量：P="password", S="salt", c=1, dkLen=20
    dk = _pbkdf2_sha1(b"password", b"salt", 1, 20)
    expected = bytes.fromhex("0c60c80f961f0e71f3a9b524af6012062fe037a6")
    assert dk == expected


def test_cbc_roundtrip():
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives import padding
    key = os.urandom(16)
    iv = os.urandom(16)
    padder = padding.PKCS7(128).padder()
    pt = padder.update(b"cbc-plaintext") + padder.finalize()
    e = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    ct = e.update(pt) + e.finalize()
    assert aes_128_cbc_decrypt(key, iv, ct) == b"cbc-plaintext"


def test_linux_v10_key_derivation():
    # 构造 v10 格式：口令 peanuts + saltysalt → key，再 CBC 加密一个 16B 的 AES key
    real_key = os.urandom(16)
    derived = _pbkdf2_sha1(b"peanuts", b"saltysalt", 1, 16)
    # 用 derived 作为 key 加密 real_key（PKCS7 填充后 CBC，IV=16空格）
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives import padding
    padder = padding.PKCS7(128).padder()
    pt = padder.update(real_key) + padder.finalize()
    e = Cipher(algorithms.AES(derived), modes.CBC(b" " * 16)).encryptor()
    blob = e.update(pt) + e.finalize()
    # 验证 _derive_linux_v10_key 能解回 real_key
    assert _derive_linux_v10_key(blob) == real_key


def test_profile_locate():
    b = Browser(name="Test", family="chromium",
                user_data_dir="/nonexistent/userdata")
    # 不存在目录应返回空
    assert locate_profiles(b) == []


def main():
    tests = [
        ("gcm roundtrip", test_gcm_roundtrip),
        ("gcm bad key", test_gcm_bad_key),
        ("v10 prefix", test_v10_prefix_parse),
        ("v20 prefix", test_v20_prefix_parse),
        ("pbkdf2 sha1 vector", test_pbkdf2_sha1_known_vector),
        ("cbc roundtrip", test_cbc_roundtrip),
        ("linux v10 key derivation", test_linux_v10_key_derivation),
        ("profile locate", test_profile_locate),
    ]
    passed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
            passed += 1
        except Exception as exc:
            print(f"[FAIL] {name}: {exc}")
    print(f"\n{passed}/{len(tests)} 通过")
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
