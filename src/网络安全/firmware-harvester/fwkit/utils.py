# -*- coding: utf-8 -*-
"""通用工具：大小格式化、熵、hexdump、外部命令调用、路径安全"""

import hashlib
import math
import os
import shutil
import subprocess
import sys
from collections import Counter

# ---------------------------------------------------------------- 输出

_COLOR = sys.stderr.isatty() and os.environ.get("NO_COLOR") is None


def c(text, code):
    if not _COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


def info(msg):
    print(c("[*] ", "36") + msg, flush=True)


def ok(msg):
    print(c("[+] ", "32") + msg, flush=True)


def warn(msg):
    print(c("[!] ", "33") + msg, flush=True)


def err(msg):
    print(c("[-] ", "31") + msg, flush=True)


# ---------------------------------------------------------------- 基础

def human_size(n):
    if n is None:
        return "?"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.2f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.2f} TB"


def entropy(data):
    """香农熵，0-8。> 7.5 基本可判为加密或强压缩。"""
    if not data:
        return 0.0
    c_ = Counter(data)
    n = len(data)
    return -sum(v / n * math.log2(v / n) for v in c_.values())


def entropy_map(data, window=4096):
    """分段熵，返回 [(offset, entropy)]，用于画熵图/定位加密区"""
    out = []
    for off in range(0, len(data), window):
        out.append((off, entropy(data[off:off + window])))
    return out


def hexdump(data, base=0, width=16, limit=2048):
    lines = []
    for i in range(0, min(len(data), limit), width):
        chunk = data[i:i + width]
        hx = " ".join(f"{b:02x}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"  {base + i:08x}  {hx:<{width * 3}}  {asc}")
    if len(data) > limit:
        lines.append(f"  ... ({len(data) - limit} more bytes)")
    return "\n".join(lines)


def which(cmd):
    return shutil.which(cmd)


def run(cmd, cwd=None, timeout=900, check=False):
    """执行外部命令，返回 (returncode, stdout+stderr)。不抛异常（除非 check）。"""
    try:
        p = subprocess.run(
            cmd, cwd=cwd, timeout=timeout,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace",
        )
        if check and p.returncode != 0:
            raise RuntimeError(f"{cmd} 失败({p.returncode}): {p.stdout[-800:]}")
        return p.returncode, p.stdout or ""
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {timeout}s: {' '.join(cmd)}"


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha1_text(s):
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()


def ensure_dir(path):
    if path:
        os.makedirs(path, exist_ok=True)
    return path


def safe_name(name, maxlen=120):
    """把任意名字变成安全的文件名"""
    bad = '<>:"/\\|?*\x00-\x1f'
    out = "".join("_" if ch in bad else ch for ch in name).strip(" .")
    return (out or "unnamed")[:maxlen]


def safe_join(root, *parts):
    """拼路径并阻止 ../ 逃逸"""
    root = os.path.abspath(root)
    p = os.path.abspath(os.path.join(root, *parts))
    if not (p == root or p.startswith(root + os.sep)):
        raise ValueError(f"路径逃逸: {p}")
    return p


def is_probably_text(data, threshold=0.85):
    if not data:
        return False
    sample = data[:8192]
    printable = sum(1 for b in sample if 32 <= b < 127 or b in (9, 10, 13))
    return printable / len(sample) >= threshold


def printable_strings(data, min_len=6, limit=200000):
    """提取可打印字符串（类似 strings）"""
    out, cur = [], bytearray()
    for b in data:
        if 32 <= b < 127 or b == 9:
            cur.append(b)
        else:
            if len(cur) >= min_len:
                out.append(bytes(cur).decode("ascii", "replace"))
                if len(out) >= limit:
                    return out
            cur = bytearray()
    if len(cur) >= min_len:
        out.append(bytes(cur).decode("ascii", "replace"))
    return out
