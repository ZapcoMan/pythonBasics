# -*- coding: utf-8 -*-
"""fwkit —— 路由器固件自动提取工具链

四个阶段串成一条流水线：

    fetch    从厂商下载页/固件库抓到镜像
    identify 识别容器与压缩格式（magic 扫描 + 熵图 + TRX/uImage 分区）
    extract  递归解包（gzip/xz/bzip2/lzma/zstd/lz4/tar/cpio → squashfs/ubifs/jffs2/ext/cramfs）
    scan     列出凭据、哈希、私钥、证书、令牌，并给出 hashcat 模式

设计约束：
  * 核心功能只依赖标准库，第三方库（requests/bs4/zstandard）缺失时自动降级
  * 外部解包工具（unsquashfs/jefferson/ubireader/debugfs/7z）缺失时如实报告，不静默失败
  * 所有输出落盘可复现：报告里记录每个文件的 sha256、使用的工具、原始偏移
"""

__version__ = "1.2.0"

from .utils import human_size, entropy, hexdump, which, run  # noqa: F401
from .fetcher import Fetcher  # noqa: F401
from .identifier import identify, scan_signatures, parse_trx, parse_uimage  # noqa: F401
from .extractor import Extractor  # noqa: F401
from .credscan import CredScanner  # noqa: F401

__all__ = [
    "__version__",
    "human_size", "entropy", "hexdump", "which", "run",
    "Fetcher", "identify", "scan_signatures", "parse_trx", "parse_uimage",
    "Extractor", "CredScanner",
]
