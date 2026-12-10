"""结果汇总与报告输出。"""

from __future__ import annotations

import csv
import json
import os
from typing import List

from .utils import Credential, redact


def write_report(credentials: List[Credential], outdir: str,
                 title: str = "LAN 流量劫持结果") -> dict:
    """把抓到的凭据写成 CSV + JSON + 可读 TXT，返回各文件路径。"""
    os.makedirs(outdir, exist_ok=True)
    paths = {}

    # CSV
    csv_path = os.path.join(outdir, "credentials.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["源IP", "目标主机", "类别", "用户名", "口令", "额外信息"])
        for c in credentials:
            w.writerow([c.src_ip, c.dst_host, c.category,
                        c.username, c.password, c.extra])
    paths["csv"] = csv_path

    # JSON
    json_path = os.path.join(outdir, "credentials.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump([c.__dict__ for c in credentials], f,
                  ensure_ascii=False, indent=2)
    paths["json"] = json_path

    # 可读 TXT
    txt_path = os.path.join(outdir, "credentials.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(f"# {title}\n")
        f.write(f"# 共 {len(credentials)} 条凭据\n\n")
        for c in credentials:
            f.write(c.to_line() + "\n")
    paths["txt"] = txt_path

    return paths


def print_summary(credentials: List[Credential]):
    """控制台汇总（口令脱敏显示）。"""
    if not credentials:
        print("[*] 未抓到凭据")
        return
    print(f"[*] 共抓到 {len(credentials)} 条凭据：")
    for c in credentials:
        p = redact(c.password) if c.password else "-"
        u = c.username or "-"
        print(f"    {c.src_ip} -> {c.dst_host}  "
              f"u={u}  p={p}")


__all__ = ["write_report", "print_summary"]
