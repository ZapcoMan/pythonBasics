#!/usr/bin/env python3
"""run.py - waf-bypass-payloads 直接运行入口"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from generator import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
