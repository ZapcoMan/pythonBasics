"""runner.py - 扫描器主控 CLI

串联：爬取 -> 检测 -> 导出报告。
"""
from __future__ import annotations

import argparse
import os
from typing import List, Optional

from . import crawler, detector, reporter, payloads


def run_scan(
    url: str,
    max_pages: int = 50,
    timeout: int = 15,
    run_bool: bool = True,
    run_time: bool = True,
    output: Optional[str] = None,
    headers: Optional[dict] = None,
    threads: int = 10,
) -> List[dict]:
    """完整扫描流程，返回命中结果列表。"""
    print(f"[*] 开始爬取: {url}（{threads} 线程）")
    targets = crawler.crawl(url, max_pages=max_pages, headers=headers, threads=threads)
    print(f"[*] 发现 {len(targets)} 个可注入目标")

    if not targets:
        print("[!] 未发现表单或参数，尝试直接检测首页 GET 参数")
        params = crawler.extract_get_params(url)
        targets = [crawler.Target(url, "GET", p["name"], p["value"]) for p in params]
        if not targets:
            print("[!] 无可检测目标")
            return []

    print(f"[*] 开始检测注入点...（{threads} 线程）")
    hits = detector.detect_many(
        targets,
        headers=headers,
        timeout=timeout,
        threads=threads,
        on_progress=lambda d, t: print(f"\r[*] 检测进度 {d}/{t}", end="", flush=True),
    )
    print()

    print(f"[+] 命中 {len(hits)} 个注入点")
    for h in hits:
        print(f"    [{h['type']}] {h['method']} {h['url']} param={h['param']}")

    if output and hits:
        path = reporter.export(hits, output)
        print(f"[+] 报告已导出: {path}")

    return hits


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="sqli-scanner", description="自动化 SQL 注入扫描器")
    p.add_argument("url", nargs="?", help="目标 URL（--list-payloads 时可不填）")
    p.add_argument("--max-pages", type=int, default=50, help="最大爬取页数")
    p.add_argument("--timeout", type=int, default=15, help="请求超时（秒）")
    p.add_argument("--no-bool", action="store_true", help="跳过布尔盲注")
    p.add_argument("--no-time", action="store_true", help="跳过时间盲注")
    p.add_argument("-o", "--output", help="报告输出路径（.json/.csv/.html）")
    p.add_argument("--cookie", help="自定义 Cookie 头")
    p.add_argument("--threads", type=int, default=10, help="并发线程数（爬取+检测，默认 10）")
    p.add_argument("--list-payloads", action="store_true", help="列出所有内置 payload 后退出")

    args = p.parse_args(argv)

    if args.list_payloads:
        pl = payloads.build_payloads()
        print(f"共 {len(pl)} 条 payload:\n")
        for x in pl:
            print(f"  [{x.get('type','')}] {x.get('name','')}: {x.get('value','')}")
        return 0

    if not args.url:
        p.error("缺少目标 URL")

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0",
    }
    if args.cookie:
        headers["Cookie"] = args.cookie

    hits = run_scan(
        args.url,
        max_pages=args.max_pages,
        timeout=args.timeout,
        run_bool=not args.no_bool,
        run_time=not args.no_time,
        output=args.output,
        headers=headers,
        threads=args.threads,
    )
    return 0 if hits else 1


if __name__ == "__main__":
    raise SystemExit(main())
