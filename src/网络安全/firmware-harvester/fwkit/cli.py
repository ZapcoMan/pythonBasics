# -*- coding: utf-8 -*-
"""命令行入口：fetch / identify / extract / scan / all"""

import argparse
import json
import os
import sys

from . import __version__
from .credscan import CredScanner, SEV_ORDER
from .extractor import Extractor
from .fetcher import Fetcher
from .identifier import format_identify, identify
from .report import build_json, write_json, write_markdown
from .utils import c, ensure_dir, err, human_size, info, ok, warn


# ---------------------------------------------------------------- 子命令

def cmd_fetch(a):
    f = Fetcher(outdir=a.out, timeout=a.timeout, insecure=a.insecure,
                verbose=a.verbose, delay=a.delay)
    res = f.crawl(start_url=a.url, html_file=a.html, keyword=a.filter,
                  max_pages=a.max_pages, max_files=a.max_files, dry_run=a.dry_run)
    print()
    ok(f"页面 {len(res['pages'])}，候选 {len(res['candidates'])}，"
       f"下载 {len(res['downloaded'])}，跳过 {len(res['skipped'])}，错误 {len(res['errors'])}")
    for d in res["downloaded"]:
        print(f"    {os.path.basename(d['path']):<46} {human_size(d['size']):>10}  {d['sha256'][:16]}…")
    if res["errors"]:
        for e in res["errors"][:10]:
            warn(e)
    if a.json:
        write_json(res, a.json)
        ok(f"JSON: {a.json}")
    return 0 if res["downloaded"] else 1


def cmd_identify(a):
    for path in a.files:
        if not os.path.isfile(path):
            err(f"文件不存在: {path}")
            continue
        res = identify(path, deep=not a.shallow, verbose=a.verbose)
        print()
        print(format_identify(res))
        if a.json:
            write_json(res, a.json)
            ok(f"JSON: {a.json}")
    return 0


def cmd_extract(a):
    ex = Extractor(a.out, max_depth=a.depth, verbose=a.verbose, carve=not a.no_carve)
    for path in a.files:
        if not os.path.isfile(path):
            err(f"文件不存在: {path}")
            continue
        info(f"解包 {path}")
        res = ex.extract(path, label=a.label)
    print()
    ok(f"产出 {len(ex.produced)} 个文件，输出目录 {ex.outdir}")
    for s in ex.results:
        amount = f"{s.get('entries')} 项" if "entries" in s else human_size(s.get("size", 0))
        print(f"    {s['stage']:<16} {s['format']:<20} {amount:>12}  {s.get('tool')}")
    if ex.missing_tools:
        warn(f"缺失外部工具: {', '.join(sorted(ex.missing_tools))}（安装后可解开对应格式）")
    if a.json:
        write_json({"results": ex.results, "missing_tools": sorted(ex.missing_tools),
                    "produced": ex.produced}, a.json)
        ok(f"JSON: {a.json}")
    return 0 if ex.produced else 1


def cmd_scan(a):
    sc = CredScanner(raw_scan=a.raw, verify=a.verify, verbose=a.verbose)
    targets = a.paths
    for t in targets:
        if not os.path.exists(t):
            err(f"路径不存在: {t}")
    sc.scan_paths([t for t in targets if os.path.exists(t)])
    findings = sc.findings
    if a.min_severity:
        lim = SEV_ORDER[a.min_severity]
        findings = [f for f in findings if SEV_ORDER.get(f["severity"], 9) <= lim]

    print()
    if not findings:
        warn("未发现凭据。若已解包，试试 --raw 对二进制做 strings 扫描。")
    else:
        print(c(f"共 {len(findings)} 条", "1"))
        print()
        for f in findings:
            icon = {"critical": "🔴", "high": "🟠", "medium": "🟡",
                    "low": "🔵", "info": "⚪"}.get(f["severity"], "  ")
            extra = f["extra"].get("desc", "")
            if f["extra"].get("mode"):
                extra += f"  [hashcat -m {f['extra']['mode']}]"
            print(f"{icon} {f['category']:<16} {f['severity']:<8} {f['file']}:{f['line']}")
            print(f"    {f['match']}")
            if extra:
                print(f"    {c(extra, '90')}")
    s = sc.summary()
    print()
    info(f"扫描 {s['files_scanned']} 文件 / {human_size(s['bytes_scanned'])}，"
         f"跳过 {s['files_skipped']}，命中 {s['total']}")
    if a.json:
        write_json({"findings": findings, "summary": s}, a.json)
        ok(f"JSON: {a.json}")
    return 0 if findings else 1


def cmd_all(a):
    ensure_dir(a.out)
    work = os.path.abspath(a.out)
    payload_target = {}

    # ---- 1. 取镜像
    if a.url or a.html:
        f = Fetcher(outdir=os.path.join(work, "downloads"), timeout=a.timeout,
                    insecure=a.insecure, verbose=a.verbose, delay=a.delay)
        fres = f.crawl(start_url=a.url, html_file=a.html, keyword=a.filter,
                       max_pages=a.max_pages, max_files=a.max_files)
        if not fres["downloaded"]:
            err("没有下载到任何镜像，流程中止")
            write_json(fres, os.path.join(work, "fetch.json"))
            return 1
        target = max(fres["downloaded"], key=lambda d: d["size"])
        payload_target = {"url": target["url"], "path": target["path"],
                          "size": target["size"], "sha256": target["sha256"],
                          "name": os.path.basename(target["path"])}
        info(f"选用最大镜像: {payload_target['name']} ({human_size(target['size'])})")
    else:
        path = os.path.abspath(a.file)
        if not os.path.isfile(path):
            err(f"文件不存在: {path}")
            return 1
        from .utils import sha256_file
        payload_target = {"path": path, "size": os.path.getsize(path),
                          "sha256": sha256_file(path), "name": os.path.basename(path)}
        fres = None

    # ---- 2. 识别
    info("识别格式 ...")
    ident = identify(payload_target["path"], deep=True, verbose=a.verbose)
    print()
    print(format_identify(ident))

    # ---- 3. 解包
    info("解包 ...")
    ex = Extractor(os.path.join(work, "extracted"), max_depth=a.depth,
                   verbose=a.verbose, carve=not a.no_carve)
    ex.extract(payload_target["path"])
    ok(f"产出 {len(ex.produced)} 个文件")
    if ex.missing_tools:
        warn(f"缺失外部工具: {', '.join(sorted(ex.missing_tools))}")

    # ---- 4. 扫描
    info("扫描凭据与私钥 ...")
    sc = CredScanner(raw_scan=True, verify=a.verify, verbose=a.verbose)
    sc.scan_paths([os.path.join(work, "extracted")])
    summary = sc.summary()

    # ---- 5. 报告
    payload = build_json(payload_target, fetch=fres, ident=ident,
                         extract={"root": ex.outdir, "results": ex.results,
                                  "produced": ex.produced,
                                  "missing_tools": sorted(ex.missing_tools)},
                         scan=sc.findings, summary=summary)
    jp = a.json or os.path.join(work, "report.json")
    mp = a.md or os.path.join(work, "report.md")
    write_json(payload, jp)
    write_markdown(payload, mp)

    print()
    print(c("=" * 66, "36"))
    ok(f"报告 JSON : {jp}")
    ok(f"报告 MD   : {mp}")
    ok(f"解包目录  : {ex.outdir}")
    by = summary["by_severity"]
    line = "  ".join(f"{k}={by[k]}" for k in ("critical", "high", "medium", "low") if by.get(k))
    info(f"凭据命中: {summary['total']} 条  {line}")
    for f_ in sc.findings[:12]:
        print(f"    {f_['severity']:<8} {f_['category']:<16} {f_['file']}:{f_['line']}  {f_['match'][:60]}")
    return 0


# ---------------------------------------------------------------- 参数

def build_parser():
    p = argparse.ArgumentParser(
        prog="fwkit",
        description="路由器固件自动提取工具链：抓取 → 识别 → 解包 → 凭据扫描",
        epilog="示例:\n"
               "  python run.py fetch --url https://example.com/support/download --filter RT-AC\n"
               "  python run.py identify fw.bin\n"
               "  python run.py extract fw.bin -o out\n"
               "  python run.py scan out/\n"
               "  python run.py all --file fw.bin -o work\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-V", "--version", action="version", version=f"fwkit {__version__}")
    p.add_argument("-v", "--verbose", action="store_true")

    sub = p.add_subparsers(dest="cmd", required=True)

    # fetch
    f = sub.add_parser("fetch", help="从厂商页面抓固件镜像")
    f.add_argument("--url", help="起始页面 URL")
    f.add_argument("--html", help="本地已保存的页面 HTML（离线/JS 渲染时用）")
    f.add_argument("-o", "--out", default="downloads")
    f.add_argument("--filter", help="URL 关键词过滤（正则），如 RT-AX88U")
    f.add_argument("--max-pages", type=int, default=12)
    f.add_argument("--max-files", type=int, default=8)
    f.add_argument("--timeout", type=int, default=30)
    f.add_argument("--delay", type=float, default=0.6)
    f.add_argument("--insecure", action="store_true", help="忽略 TLS 证书错误")
    f.add_argument("--dry-run", action="store_true")
    f.add_argument("--json")
    f.set_defaults(func=cmd_fetch)

    # identify
    i = sub.add_parser("identify", help="识别格式")
    i.add_argument("files", nargs="+")
    i.add_argument("--shallow", action="store_true", help="只扫描偏移 0")
    i.add_argument("--json")
    i.set_defaults(func=cmd_identify)

    # extract
    e = sub.add_parser("extract", help="递归解包")
    e.add_argument("files", nargs="+")
    e.add_argument("-o", "--out", default="extracted")
    e.add_argument("-d", "--depth", type=int, default=4)
    e.add_argument("--label", help="输出子目录名")
    e.add_argument("--no-carve", action="store_true", help="不在未知偏移处切割重试")
    e.add_argument("--json")
    e.set_defaults(func=cmd_extract)

    # scan
    s = sub.add_parser("scan", help="扫描凭据/私钥/令牌")
    s.add_argument("paths", nargs="+")
    s.add_argument("--raw", action="store_true", help="对二进制做 strings 扫描")
    s.add_argument("--verify", action="store_true", help="对私钥做格式校验")
    s.add_argument("--min-severity", choices=list(SEV_ORDER), default=None)
    s.add_argument("--json")
    s.set_defaults(func=cmd_scan)

    # all
    a = sub.add_parser("all", help="一条龙：抓取→识别→解包→扫描→报告")
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument("--url", help="起始页面 URL")
    g.add_argument("--file", help="本地镜像路径")
    a.add_argument("--html", help="本地 HTML 页面")
    a.add_argument("-o", "--out", default="work")
    a.add_argument("-d", "--depth", type=int, default=4)
    a.add_argument("--filter")
    a.add_argument("--max-pages", type=int, default=12)
    a.add_argument("--max-files", type=int, default=8)
    a.add_argument("--timeout", type=int, default=30)
    a.add_argument("--delay", type=float, default=0.6)
    a.add_argument("--insecure", action="store_true")
    a.add_argument("--no-carve", action="store_true")
    a.add_argument("--verify", action="store_true")
    a.add_argument("--json")
    a.add_argument("--md")
    a.set_defaults(func=cmd_all)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args) or 0
    except KeyboardInterrupt:
        err("用户中断")
        return 130
    except Exception as e:  # noqa: BLE001
        err(f"未处理异常: {type(e).__name__}: {e}")
        if args.verbose:
            import traceback
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
