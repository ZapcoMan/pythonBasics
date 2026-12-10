#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
secret_scan.py —— 固件密钥扫描器

四类检测：
  1. KNOWN    已知默认密钥/常量（Zigbee 默认 TC Key、全 00/FF、常见弱密钥）
  2. ENTROPY  高熵定长块（16/32 字节，AES-128/256、LTK/IRK 候选）
  3. KEYWORD  关键词上下文（key/secret/pair/token/pwd 前后 hexdump）
  4. STRUCT   结构特征（AES S-box、相邻 16B 双块 = key+IV、base64 长串）

用法:
    python secret_scan.py fw.bin
    python secret_scan.py fw.bin --out candidates.txt --min-entropy 3.6
    python secret_scan.py fw.bin --strings-only
    python secret_scan.py fw.bin --json

输出按置信度降序，每条带文件偏移，方便在 Ghidra/IDA 里跳转。
"""

import argparse
import json
import math
import re
import sys
from collections import Counter

# ---------------------------------------------------------------- 已知常量

KNOWN = {
    bytes.fromhex("5a6967426565416c6c69616e63653039"): "ZigBeeAlliance09 (Zigbee 默认 TC Link Key)",
    bytes.fromhex("00000000000000000000000000000000"): "全零 16B（出厂默认，极高危）",
    bytes.fromhex("ffffffffffffffffffffffffffffffff"): "全 FF 16B（未初始化）",
    bytes.fromhex("30313233343536373839616263646566"): "0123456789abcdef（常见弱密钥）",
    bytes.fromhex("31323334353637383132333435363738"): "1234567812345678（常见弱密钥）",
    b"ZigBeeAlliance09": "Zigbee 默认 TC Key（ASCII）",
    b"0123456789abcdef": "弱密钥（ASCII）",
    b"AES128Key": "密钥变量名",
    b"pair_key": "配对密钥变量名",
    b"pairKey": "配对密钥变量名",
    b"bind_key": "绑定密钥变量名",
    b"bindKey": "绑定密钥变量名",
    b"admin_pin": "管理员 PIN 变量名",
    b"unlock_key": "开锁密钥变量名",
}

# AES S-box，用于定位 AES 实现（进而定位其密钥加载点）
AES_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76"
    "ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d83115"
)

KEYWORDS = [
    b"key", b"secret", b"pair", b"bind", b"token", b"passwd", b"password",
    b"pwd", b"pin", b"auth", b"crypt", b"aes", b"nonce", b"iv",
]

B64_RE = re.compile(rb"[A-Za-z0-9+/]{32,}={0,2}")
HEX_RE = re.compile(rb"(?:[0-9a-fA-F]{32,64})")


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    c = Counter(data)
    n = len(data)
    return -sum(v / n * math.log2(v / n) for v in c.values())


def printable_ratio(data: bytes) -> float:
    if not data:
        return 0.0
    ok = sum(1 for b in data if 32 <= b < 127)
    return ok / len(data)


def hexdump(data: bytes, base: int = 0, width: int = 16) -> str:
    lines = []
    for i in range(0, len(data), width):
        chunk = data[i:i + width]
        hx = " ".join(f"{b:02x}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"  {base + i:08x}  {hx:<{width * 3}}  {asc}")
    return "\n".join(lines)


class Finding:
    __slots__ = ("offset", "kind", "score", "label", "detail", "raw")

    def __init__(self, offset, kind, score, label, detail="", raw=b""):
        self.offset, self.kind, self.score = offset, kind, score
        self.label, self.detail, self.raw = label, detail, raw

    def __str__(self):
        return (f"[0x{self.offset:08x}] {self.kind:<10} score={self.score:.2f}  {self.label}"
                + (f"\n{self.detail}" if self.detail else ""))

    def to_dict(self):
        return {"offset": self.offset, "offset_hex": f"0x{self.offset:08x}",
                "kind": self.kind, "score": round(self.score, 3),
                "label": self.label, "detail": self.detail,
                "raw_hex": self.raw.hex()[:128]}


def scan_known(data):
    out = []
    for needle, label in KNOWN.items():
        start = 0
        while True:
            i = data.find(needle, start)
            if i < 0:
                break
            # 全 00/FF 只报一次（第一处），否则会刷屏
            score = 0.95 if "Zigbee" in label or "弱密钥" in label else 0.6
            if label.startswith("全零") or label.startswith("全 FF"):
                score = 0.5
            out.append(Finding(i, "KNOWN", score, label,
                               hexdump(data[max(0, i - 32):i + len(needle) + 32],
                                       max(0, i - 32)), needle))
            if label.startswith("全零") or label.startswith("全 FF"):
                break
            start = i + 1
    return out


def scan_entropy(data, min_ent=3.6, sizes=(16, 32)):
    """滑动窗口找高熵定长块。相邻命中会合并成一段。"""
    out = []
    for size in sizes:
        step = 4
        hits = []
        for i in range(0, len(data) - size + 1, step):
            blk = data[i:i + size]
            e = entropy(blk)
            # 熵高 + 不可打印 + 不是全同字节
            if e >= min_ent and printable_ratio(blk) < 0.6 and len(set(blk)) > size // 3:
                hits.append(i)
        # 合并临近命中（间隔 < size）
        merged = []
        for i in hits:
            if merged and i - merged[-1][1] < size:
                merged[-1] = (merged[-1][0], i + size)
            else:
                merged.append((i, i + size))
        for s, e_ in merged:
            if e_ - s > 4096:            # 整片高熵 = 已加密镜像，不逐个报
                out.append(Finding(s, "ENTROPY", 0.3,
                                   f"连续高熵区 {e_ - s} 字节 —— 疑似加密分区/压缩镜像",
                                   "该区域需先解密（密钥通常在明文区或 App 内）", data[s:s + 16]))
                continue
            blk = data[s:min(e_, s + size)]
            out.append(Finding(s, "ENTROPY", 0.55 if size == 16 else 0.6,
                               f"高熵 {size}B 块（熵 {entropy(blk):.2f}）—— AES-{size * 8} 候选",
                               hexdump(data[max(0, s - 16):min(len(data), s + size + 16)],
                                       max(0, s - 16)), blk))
    return out


def scan_keywords(data, window=64):
    out = []
    low = data.lower()
    for kw in KEYWORDS:
        start = 0
        count = 0
        while count < 40:
            i = low.find(kw, start)
            if i < 0:
                break
            s = max(0, i - window)
            e = min(len(data), i + len(kw) + window)
            ctx = data[s:e]
            if printable_ratio(ctx) > 0.35:
                out.append(Finding(i, "KEYWORD", 0.7, f"关键词 '{kw.decode()}'",
                                   hexdump(ctx, s), ctx[:64]))
            start = i + 1
            count += 1
    return out


def scan_struct(data):
    out = []
    i = data.find(AES_SBOX)
    while i >= 0:
        out.append(Finding(i, "STRUCT", 0.8, "AES S-box —— 附近即 AES 实现与其密钥加载点",
                           hexdump(data[max(0, i - 16):i + 48], max(0, i - 16)), AES_SBOX[:16]))
        i = data.find(AES_SBOX, i + 1)

    for m in B64_RE.finditer(data):
        if len(m.group()) >= 40:
            try:
                dec = __import__("base64").b64decode(m.group() + b"==")
            except Exception:  # noqa: BLE001
                continue
            if len(dec) >= 16 and entropy(dec) > 4.0:
                out.append(Finding(m.start(), "STRUCT", 0.6,
                                   f"Base64 串（解码 {len(dec)}B，熵 {entropy(dec):.2f}）",
                                   hexdump(data[max(0, m.start() - 16):m.end() + 16],
                                           max(0, m.start() - 16)), dec[:32]))

    for m in HEX_RE.finditer(data):
        s = m.group()
        if len(s) in (32, 64) and len(set(s)) > 6:
            out.append(Finding(m.start(), "STRUCT", 0.5,
                               f"十六进制串（{len(s)} 字符 = {len(s)//2}B）—— 疑似密钥文本形式",
                               hexdump(data[max(0, m.start() - 16):m.end() + 16],
                                       max(0, m.start() - 16)), s))

    for sig, label in ((b"-----BEGIN", "PEM 私钥/证书"), (b"ssh-rsa", "SSH 公钥"),
                       (b"AKIA", "AWS Access Key ID"), (b"PRIVATE KEY", "PEM 私钥")):
        j = data.find(sig)
        while j >= 0:
            out.append(Finding(j, "STRUCT", 0.85, label,
                               hexdump(data[max(0, j - 16):j + 80], max(0, j - 16)), sig))
            j = data.find(sig, j + 1)
    return out


def scan_strings(data, min_len=6):
    """提取可打印字符串，供人工快速浏览固件结构（分区名、URL、命令）"""
    pat = re.compile(rb"[\x20-\x7e]{%d,}" % min_len)
    return [(m.start(), m.group().decode("ascii", "replace")) for m in pat.finditer(data)]


def main():
    ap = argparse.ArgumentParser(description="固件密钥/凭据扫描")
    ap.add_argument("file")
    ap.add_argument("--out", help="输出文本报告")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--min-entropy", type=float, default=3.6)
    ap.add_argument("--strings-only", action="store_true")
    ap.add_argument("--top", type=int, default=200)
    ap.add_argument("--dump-strings", help="把全部字符串另存文件")
    args = ap.parse_args()

    try:
        data = open(args.file, "rb").read()
    except OSError as e:
        sys.exit(f"[-] 读取失败: {e}")

    print(f"[*] 文件   : {args.file}")
    print(f"[*] 大小   : {len(data)} bytes ({len(data)/1048576:.2f} MB)")
    print(f"[*] 整体熵 : {entropy(data):.3f} / 8.000"
          + ("   → 已加密或强压缩，需先解密" if entropy(data) > 7.5 else ""))

    if args.dump_strings:
        strs = scan_strings(data, 4)
        with open(args.dump_strings, "w", encoding="utf-8") as f:
            for off, s in strs:
                f.write(f"{off:08x}  {s}\n")
        print(f"[*] 字符串 : {len(strs)} 条 → {args.dump_strings}")

    if args.strings_only:
        for off, s in scan_strings(data):
            print(f"{off:08x}  {s}")
        return

    findings = []
    findings += scan_known(data)
    findings += scan_struct(data)
    findings += scan_keywords(data)
    findings += scan_entropy(data, args.min_entropy)

    # 去重（同 offset + label）
    seen, uniq = set(), []
    for f in findings:
        k = (f.offset, f.label)
        if k in seen:
            continue
        seen.add(k)
        uniq.append(f)

    uniq.sort(key=lambda x: -x.score)
    uniq = uniq[:args.top]

    if args.json:
        print(json.dumps([f.to_dict() for f in uniq], ensure_ascii=False, indent=2))
        return

    print(f"\n[*] 命中 {len(uniq)} 条（按置信度降序）\n" + "=" * 78)
    for f in uniq:
        print(f)
        print()

    # 汇总建议
    kinds = Counter(f.kind for f in uniq)
    print("=" * 78)
    print("汇总: " + "  ".join(f"{k}={v}" for k, v in kinds.items()))

    tips = []
    if any("Zigbee" in f.label for f in uniq):
        tips.append("命中 Zigbee 默认 TC Link Key → 可直接以默认密钥入网，优先级最高")
    if any(f.label.startswith("全零") for f in uniq):
        tips.append("存在全零密钥块 → 检查是否为未初始化的默认密钥（出厂未改）")
    if any("S-box" in f.label for f in uniq):
        tips.append("命中 AES S-box → 在该偏移附近反汇编（Ghidra），向上找密钥加载指令（LDR 到固定地址）")
    if any(f.kind == "ENTROPY" and f.score >= 0.55 for f in uniq):
        tips.append("存在高熵 16/32B 块 → 用 02-keys/key_locations.md 的\"使用验证\"闭环确认是否真是密钥")
    if any("PEM" in f.label or "AWS" in f.label for f in uniq):
        tips.append("存在私钥/云凭据 → 属高危，可能直接横向到云端")
    if not tips:
        tips.append("未命中明显密钥 → 大概率走 K3(UID 派生) / K4(安全元件) / K6(云端下发)，见 key_locations.md 判定树")

    print("\n建议:")
    for t in tips:
        print("  - " + t)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(f"# secret_scan: {args.file}\n")
            f.write(f"# size={len(data)} entropy={entropy(data):.3f}\n\n")
            for x in uniq:
                f.write(str(x) + "\n\n")
            f.write("## 建议\n" + "\n".join("- " + t for t in tips) + "\n")
        print(f"\n[+] 报告: {args.out}")


if __name__ == "__main__":
    main()
