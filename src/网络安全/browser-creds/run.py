#!/usr/bin/env python3
"""browserkit 入口。等价于 python -m browserkit.cli。"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from browserkit.cli import main

if __name__ == "__main__":
    sys.exit(main())
