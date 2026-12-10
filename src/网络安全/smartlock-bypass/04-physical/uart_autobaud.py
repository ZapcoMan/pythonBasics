#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
uart_autobaud.py —— UART 波特率自动识别 + 启动日志抓取

场景：找到疑似 TX 焊盘，但不知道波特率。逐个试，用"可打印字符比例 + 常见关键词"
      打分，最高分即正确波特率。

用法:
    python uart_autobaud.py --port COM3
    python uart_autobaud.py --port /dev/ttyUSB0 --bauds 115200,921600,57600
    python uart_autobaud.py --port COM3 --save boot.log

依赖: pip install pyserial
"""

import argparse
import sys
import time

try:
    import serial
    HAS_SERIAL = True
except ImportError:                      # 允许 --help 在未安装依赖时也能看
    serial = None
    HAS_SERIAL = False

DEFAULT_BAUDS = [115200, 921600, 460800, 230400, 57600, 38400, 19200, 9600, 4800, 2400]

KEYWORDS = [
    "u-boot", "boot", "kernel", "root", "login", "password", "key", "ver",
    "version", "init", "error", "fail", "flash", "spi", "nand", "mtd",
    "shell", "debug", "wifi", "ble", "pair", "lock", "motor", "mcu", "fw",
]


def score(data: bytes):
    """可打印比例 + 关键词命中 + 换行合理性"""
    if len(data) < 8:
        return 0.0, []
    printable = sum(1 for b in data if 32 <= b < 127 or b in (0x0A, 0x0D, 0x09, 0x00))
    ratio = printable / len(data)
    text = data.decode("latin-1").lower()
    hits = [k for k in KEYWORDS if k in text]

    # 正确波特率通常 >85% 可打印；错误波特率会出现大量 0xFF/0xFE 或乱码
    s = ratio * 1.0
    s += min(len(hits), 6) * 0.08
    # 惩罚连续相同字节（错误波特率的典型症状）
    max_run, run = 1, 1
    for i in range(1, len(data)):
        run = run + 1 if data[i] == data[i - 1] else 1
        max_run = max(max_run, run)
    if max_run > len(data) * 0.4:
        s -= 0.4
    if b"\xff" * 4 in data or b"\xfe" * 4 in data:
        s -= 0.3
    return s, hits


def sniff(port, baud, duration, verbose=False):
    try:
        ser = serial.Serial(port, baud, timeout=0.4, bytesize=8, parity="N", stopbits=1)
    except serial.SerialException as e:
        sys.exit(f"[-] 打开 {port} 失败: {e}")

    buf = bytearray()
    t0 = time.time()
    # 丢掉上电瞬间的残余缓冲
    ser.reset_input_buffer()
    while time.time() - t0 < duration:
        chunk = ser.read(256)
        if chunk:
            buf.extend(chunk)
    ser.close()

    if verbose and buf:
        print(f"    raw head: {bytes(buf[:48]).hex()}")

    return bytes(buf)


def main():
    ap = argparse.ArgumentParser(description="UART 波特率自动识别")
    ap.add_argument("--port", required=True, help="COM3 / /dev/ttyUSB0")
    ap.add_argument("--bauds", help="逗号分隔，默认 115200,921600,460800,...,2400")
    ap.add_argument("--duration", type=float, default=1.5, help="每个波特率采集秒数")
    ap.add_argument("--save", help="把最佳结果的原始数据存文件")
    ap.add_argument("--need-power-cycle", action="store_true",
                    help="提示：每个波特率都需要重新上电，才能抓到启动日志")
    args = ap.parse_args()

    if not HAS_SERIAL:
        sys.exit("需要 pyserial: pip install pyserial")

    bauds = [int(x) for x in args.bauds.split(",")] if args.bauds else DEFAULT_BAUDS

    print("[*] 提示：波特率判定最可靠的信号是**上电启动日志**。")
    print("    请在每次开始采集时给门锁重新上电（拔电池再插，或按复位）。")
    if args.need_power_cycle:
        input("    准备好后按回车开始（每个波特率都会提示重新上电）...")
    print()

    results = []
    for b in bauds:
        print(f"[*] 试 {b:>7} bps ...", end="", flush=True)
        if args.need_power_cycle:
            input(f"\r[*] 试 {b:>7} bps —— 现在给设备上电，然后按回车 ...")
        data = sniff(args.port, b, args.duration)
        s, hits = score(data)
        results.append((s, b, data, hits))
        flag = "  ← 命中" if s >= 0.85 else ""
        print(f"\r[*] {b:>7} bps  score={s:.2f}  {len(data):>5}B"
              f"  hits={','.join(hits[:4]) if hits else '-'}{flag}")

    results.sort(key=lambda x: -x[0])
    best = results[0]
    print("\n" + "=" * 70)
    print(f"[+] 最佳: {best[1]} bps   score={best[0]:.2f}   数据 {len(best[2])}B")
    if best[0] < 0.6:
        print("[!] 分数偏低，可能原因：")
        print("    - 该脚不是 TX（是 RX 或 GPIO）")
        print("    - 设备未上电/未启动（需要给电后才输出）")
        print("    - 电平不匹配（1.8V 逻辑需电平转换）")
        print("    - 波特率不在候选列表，加 --bauds 1000000 等再试")
    if best[2]:
        print("\n--- 抓到的内容（前 800 字节）---")
        try:
            print(best[2][:800].decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            print(best[2][:800].hex())

    if args.save and best[2]:
        with open(args.save, "wb") as f:
            f.write(best[2])
        print(f"\n[+] 已保存: {args.save}")

    print(f"\n[*] 下一步: python -m serial.tools.miniterm {args.port} {best[1]}")


if __name__ == "__main__":
    main()
