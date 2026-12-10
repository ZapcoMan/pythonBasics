#!/usr/bin/env python3
"""run.py - cryptolocker 直接运行入口

用法：
    python run.py genkeys                 # 生成 RSA 密钥对
    python run.py encrypt --pub <pub.pem> # 执行加密战役
    python run.py decrypt --priv <priv>   # 用私钥解密
    python run.py remove-persist          # 清除自启
"""
import os
import sys

# 保证从任意目录运行都能导入 clocker 包
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from clocker.master import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
