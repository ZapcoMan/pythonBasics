"""
browserkit —— 浏览器凭据 / Cookie 批量导出工具包

从 Chromium 系（Chrome / Edge / Brave / Chromium）与 Firefox 系浏览器中，
批量导出已保存的登录密码与 Cookie，并输出为可直接使用的格式。

核心能力：
   1. 定位各浏览器用户数据目录（User Data / Profiles）
   2. 解密 Chromium 的 AES-GCM / DPAPI 加密登录数据（v10 / v20 密码）
   3. 解密 Chromium 的 AES-256-GCM 加密 Cookie 值（v10 / v24）
   4. 解析 Firefox 的 logins.json / key4.db（NSS 3DES）+ cookies.sqlite
   5. 绕开运行中浏览器的文件锁（SQLite WAL / 句柄占用）
   6. 输出 CSV / JSON / Netscape cookies.txt / sqlite 四种格式

安全约束：
   * 仅处理本机当前登录用户可访问的数据（依赖 DPAPI 用户上下文）
   * 默认 dry-run，只枚举不解密，需显式指定才导出敏感明文
   * 不联网、不写回浏览器目录，只在输出目录落盘
   * 仅供授权的本机取证、凭据审计与自用迁移场景

依赖（均为可选，缺失时自动降级或报错提示）：
   * cryptography   —— Linux Chromium AES 解密、DPAPI 无需（Windows 用 ctypes）
   * pycryptodome   —— 备选 AES 实现
"""

__version__ = "1.0.0"

from .paths import Browser, locate_browsers, locate_profiles
from .sqlite_reader import SqliteReader, copy_locked_db
from .chromium_crypto import (
    ChromiumCrypto,
    aes_128_cbc_decrypt, aes_256_gcm_decrypt,
    dpapi_decrypt, decrypt_v10_value,
    extract_key_from_local_state,
)
from .firefox import FirefoxCrypto, nss_decrypt
from .extractors import ChromiumExtractor, FirefoxExtractor
from .formatters import (
    write_csv, write_json, write_netscape_cookies,
    to_chromium_cookie_sql, dump_all,
)
from .cli import main

__all__ = [
    "Browser",
    "locate_browsers",
    "locate_profiles",
    "SqliteReader",
    "copy_locked_db",
    "ChromiumCrypto",
    "aes_128_cbc_decrypt",
    "aes_256_gcm_decrypt",
    "dpapi_decrypt",
    "decrypt_v10_value",
    "extract_key_from_local_state",
    "FirefoxCrypto",
    "nss_decrypt",
    "ChromiumExtractor",
    "FirefoxExtractor",
    "write_csv",
    "write_json",
    "write_netscape_cookies",
    "to_chromium_cookie_sql",
    "dump_all",
    "main",
    "__version__",
]
