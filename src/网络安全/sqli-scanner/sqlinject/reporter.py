"""reporter.py - 可复现 payload 报告导出

支持 JSON / CSV / HTML 三种格式，导出命中注入点的完整 payload，
便于红队复现与交付客户。
"""
from __future__ import annotations

import csv
import json
import html as html_mod
from typing import Dict, List, Optional


def _flatten_result(r: Dict) -> Dict:
    """把嵌套检测结果拍平成可导出的字段。"""
    out = {
        "url": r.get("url", ""),
        "method": r.get("method", ""),
        "param": r.get("param", ""),
        "type": r.get("type", ""),
        "vulnerable": r.get("vulnerable", False),
    }

    ep = r.get("error_payload")
    if ep:
        out["error_payload"] = ep.get("value", "")

    br = r.get("bool_result")
    if br:
        out["bool_true"] = br.get("true_payload", "")
        out["bool_false"] = br.get("false_payload", "")
        out["bool_diff_ratio"] = br.get("diff_ratio", "")

    tr = r.get("time_result")
    if tr:
        out["time_payload"] = tr.get("payload", "")
        out["time_dbms"] = tr.get("dbms", "")
        out["time_elapsed"] = tr.get("elapsed", "")

    return out


def export_json(results: List[Dict], path: str) -> str:
    with open(path, "w", encoding="utf-8") as f:
        json.dump([_flatten_result(r) for r in results], f, ensure_ascii=False, indent=2)
    return path


def export_csv(results: List[Dict], path: str) -> str:
    flat = [_flatten_result(r) for r in results]
    if not flat:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write("")
        return path
    # 字段名取所有结果键的并集（不同类型结果字段不同）
    fields: List[str] = []
    for r in flat:
        for k in r.keys():
            if k not in fields:
                fields.append(k)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(flat)
    return path


def export_html(results: List[Dict], path: str) -> str:
    flat = [_flatten_result(r) for r in results]
    rows = []
    for r in flat:
        rows.append(
            "<tr>" + "".join(f"<td>{html_mod.escape(str(v))}</td>" for v in r.values()) + "</tr>"
        )
    header = "".join(f"<th>{html_mod.escape(k)}</th>" for k in flat[0].keys()) if flat else ""
    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>SQLi Scan Report</title>
<style>
body{{font-family:Consolas,monospace;background:#111;color:#ddd;padding:20px}}
table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #333;padding:6px 10px;text-align:left;font-size:13px}}
th{{background:#222;color:#ff6b6b}}
tr:nth-child(even){{background:#1a1a1a}}
td:first-child{{color:#69db7c}}
</style></head><body>
<h2>SQL Injection Scan Report</h2>
<p>命中 {len(flat)} 个注入点</p>
<table><thead><tr>{header}</tr></thead><tbody>{''.join(rows)}</tbody></table>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path


def export(results: List[Dict], path: str) -> str:
    """按扩展名自动选择导出格式。"""
    ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if ext == "json":
        return export_json(results, path)
    if ext == "csv":
        return export_csv(results, path)
    if ext in ("html", "htm"):
        return export_html(results, path)
    # 默认 JSON
    return export_json(results, path)
