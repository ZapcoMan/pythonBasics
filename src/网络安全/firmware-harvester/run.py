#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fwkit 入口

    python run.py --help
    python run.py all --file firmware.bin -o work
    python run.py fetch --url https://vendor.com/download --filter RT-AX
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fwkit.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
