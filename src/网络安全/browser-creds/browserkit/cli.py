"""
cli.py —— browserkit 命令行入口

用法：
    # 枚举本机所有浏览器与 Profile（只读，不解密）
    python run.py list

    # 导出所有浏览器所有 Profile 的凭据 + Cookie
    python run.py dump -o out/

    # 只导出某个浏览器（Chrome）的指定 Profile
    python run.py dump -b Chrome -p Default -o out/

    # 只导出 Cookie，限定域名，输出 netscape 格式
    python run.py dump -b Chrome --cookies-only --host .example.com -o out/ --netscape

    # 指定便携版浏览器路径
    python run.py dump --path "D:/ChromePortable/User Data" -o out/

安全：默认 dump 也会导出敏感明文（这是工具用途），但提供 --dry-run 只枚举。
"""

from __future__ import annotations

import argparse
import os
import sys

from .paths import Browser, locate_browsers, locate_profiles
from .chromium_crypto import ChromiumCrypto
from .firefox import FirefoxCrypto
from .extractors import ChromiumExtractor, FirefoxExtractor
from .formatters import dump_all


def _print_banner():
    print("browserkit —— 浏览器凭据 / Cookie 批量导出（本机取证 / 自用迁移）")


def cmd_list(args):
    browsers = locate_browsers(args.path)
    if not browsers:
        print("[!] 未发现浏览器。可用 --path 指定自定义 User Data 目录。")
        return 1
    print(f"发现 {len(browsers)} 个浏览器：\n")
    for b in browsers:
        print(f"  {b.name:12s} [{b.family}]")
        print(f"    数据目录: {b.user_data_dir}")
        profiles = locate_profiles(b)
        for p in profiles:
            label = "Default" if p.endswith("Default") else os.path.basename(p)
            if p == b.user_data_dir:
                label = "(root)"
            print(f"      - Profile: {label}")
        print()
    return 0


def _process_browser(browser: Browser, profile: str, args, out_root: str) -> tuple:
    """处理单个 Profile，返回 (logins, cookies)。"""
    logins, cookies = [], []

    if browser.family == "chromium":
        local_state = os.path.join(browser.user_data_dir, "Local State")
        crypto = ChromiumCrypto.from_local_state(local_state)
        if crypto.key is None:
            print(f"    [!] 无法提取解密密钥（Local State: {local_state}）")
        ext = ChromiumExtractor(profile, crypto)
        logins = ext.extract_logins() if not args.cookies_only else []
        cookies = ext.extract_cookies(args.host) if not args.logins_only else []
    else:
        crypto = FirefoxCrypto(profile, master_password=args.master_password)
        ext = FirefoxExtractor(profile, crypto)
        logins = ext.extract_logins() if not args.cookies_only else []
        cookies = ext.extract_cookies(args.host) if not args.logins_only else []

    return logins, cookies


def cmd_dump(args):
    browsers = locate_browsers(args.path)

    # 按浏览器名/族过滤
    if args.browser:
        browsers = [b for b in browsers if b.name.lower() == args.browser.lower()]

    if not browsers:
        print("[!] 未发现匹配的浏览器。")
        return 1

    total_logins = 0
    total_cookies = 0
    out_root = os.path.abspath(args.output)

    for b in browsers:
        profiles = locate_profiles(b)
        if args.profile:
            matched = [p for p in profiles
                       if os.path.basename(p).lower() == args.profile.lower()
                       or (args.profile.lower() == "default" and p.endswith("Default"))]
            profiles = matched or profiles

        for prof in profiles:
            label = os.path.basename(prof) or "root"
            if prof == b.user_data_dir:
                label = "root"
            safe_name = f"{b.name}_{label}"
            out_dir = os.path.join(out_root, safe_name)

            if args.dry_run:
                print(f"  [dry-run] {b.name}/{label} -> {out_dir}")
                continue

            print(f"[*] 处理 {b.name} / {label} ...")
            logins, cookies = _process_browser(b, prof, args, out_dir)

            dec_logins = [l for l in logins if l["decrypted"]]
            dec_cookies = [c for c in cookies if c["decrypted"]]

            if args.no_output:
                # 只统计不落盘
                total_logins += len(dec_logins)
                total_cookies += len(dec_cookies)
                print(f"    登录 {len(dec_logins)} 条 / Cookie {len(dec_cookies)} 条")
                continue

            written = dump_all(
                dec_logins, dec_cookies, out_dir,
                source=f"{b.name}/{label}",
                fmt=args.format,
                netscape=args.netscape,
            )
            for fmt_name, paths in written.items():
                for p in paths:
                    print(f"    [{fmt_name}] {p}")

            total_logins += len(dec_logins)
            total_cookies += len(dec_cookies)

    print(f"\n完成：共导出登录凭据 {total_logins} 条、Cookie {total_cookies} 条 -> {out_root}")
    return 0


def main(argv=None) -> int:
    _print_banner()
    ap = argparse.ArgumentParser(prog="browserkit",
                                 description="浏览器凭据 / Cookie 批量导出")
    sub = ap.add_subparsers(dest="cmd")

    # list
    p_list = sub.add_parser("list", help="枚举浏览器与 Profile")
    p_list.add_argument("--path", action="append", help="额外的 User Data 目录")
    p_list.set_defaults(func=cmd_list)

    # dump
    p_dump = sub.add_parser("dump", help="导出凭据与 Cookie")
    p_dump.add_argument("-b", "--browser", help="浏览器名（Chrome/Edge/Firefox/...）")
    p_dump.add_argument("-p", "--profile", help="Profile 名（Default/Profile 1/...）")
    p_dump.add_argument("--path", action="append", help="额外的 User Data 目录")
    p_dump.add_argument("-o", "--output", default="out", help="输出目录")
    p_dump.add_argument("--host", help="只导出匹配该域名的 Cookie")
    p_dump.add_argument("--cookies-only", action="store_true", help="只导出 Cookie")
    p_dump.add_argument("--logins-only", action="store_true", help="只导出登录凭据")
    p_dump.add_argument("--format", default="all", choices=["all", "csv", "json", "sqlite"],
                        help="输出格式")
    p_dump.add_argument("--netscape", action="store_true", help="额外输出 netscape cookies.txt")
    p_dump.add_argument("--master-password", help="Firefox 主密码（如有）")
    p_dump.add_argument("--dry-run", action="store_true", help="只枚举不解密不落盘")
    p_dump.add_argument("--no-output", action="store_true", help="只统计不落盘")
    p_dump.set_defaults(func=cmd_dump)

    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 1
    return args.func(args)
