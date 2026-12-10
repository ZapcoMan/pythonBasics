"""
rwkit —— 勒索软件模拟器（教育 / 防御研究用途）

一个完整的、可运行的勒索攻击链教学实现，覆盖：

   1. 密钥管理   —— 生成密钥对、加密封装、安全落盘、恢复
   2. 批量加密   —— 递归遍历、扩展名白名单、AES-GCM 认证加密、多线程
   3. 卷影删除   —— Windows vssadmin / WMIC / PowerShell 三路兜底
   4. 赎金说明   —— 生成 HTML + TXT 勒索信，含受害者 ID
   5. 解密恢复   —— 用私钥解开 master key，反向解密所有文件

严格约束（代码级强制）：

   * 只有显式传入的目录会被处理，绝不越界；
   * 每个文件加密后都会做完整性与可逆性校验（试解密一次）；
   * 私钥在加密完成后提示离线保管，解密时可从外部文件读入；
   * 所有危险操作（删卷影）默认 dry-run，需 --apply 才真正执行。

仅供授权环境内的安全教学、勒索软件防御验证与红队演练使用。
"""

__version__ = "1.0.0"

from .crypto_engine import CryptoEngine, MalwareKeyError
from .scanner import FileScanner, RANSOM_EXTENSION
from .encryptor import Encryptor, EncryptionStats
from .decryptor import Decryptor
from .shadow import ShadowKiller
from .ransomnote import RansomNote, NoteRenderer
from .master import Simulator

__all__ = [
    "CryptoEngine",
    "MalwareKeyError",
    "FileScanner",
    "RANSOM_EXTENSION",
    "Encryptor",
    "EncryptionStats",
    "Decryptor",
    "ShadowKiller",
    "RansomNote",
    "NoteRenderer",
    "Simulator",
    "__version__",
]
