"""report.py - 社工演练结果统计与报告

收集演练数据（识别/上报/配合等指标），生成统计报告，
用于向客户交付意识评估结果与改进建议。
"""
from __future__ import annotations

import csv
import json
from typing import Dict, List


def compute_metrics(events: List[Dict]) -> Dict:
    """根据演练事件列表计算各项指标。

    事件格式：
      {"target": "对象标识", "pretext_id": "...", "outcome": "rejected|reported|complied|no_response"}
    """
    total = len(events)
    if total == 0:
        return {"total": 0}

    counts = {"rejected": 0, "reported": 0, "complied": 0, "no_response": 0}
    for e in events:
        counts[e.get("outcome", "no_response")] = counts.get(e.get("outcome", "no_response"), 0) + 1

    return {
        "total": total,
        "rejected": counts["rejected"],
        "reported": counts["reported"],
        "complied": counts["complied"],
        "no_response": counts["no_response"],
        "rejection_rate": round(counts["rejected"] / total, 4),
        "report_rate": round(counts["reported"] / total, 4),
        "compliance_rate": round(counts["complied"] / total, 4),
        "no_response_rate": round(counts["no_response"] / total, 4),
    }


def generate_report(events: List[Dict], scenario_title: str = "") -> Dict:
    """生成完整报告 dict。"""
    metrics = compute_metrics(events)
    # 按话术分类统计
    by_pretext: Dict[str, Dict] = {}
    for e in events:
        pid = e.get("pretext_id", "unknown")
        by_pretext.setdefault(pid, {"total": 0, "complied": 0})
        by_pretext[pid]["total"] += 1
        if e.get("outcome") == "complied":
            by_pretext[pid]["complied"] += 1

    # 找出最易被攻破的话术
    weakest = max(by_pretext.items(), key=lambda x: x[1]["complied"] / x[1]["total"],
                  default=(None, {"complied": 0, "total": 1}))

    return {
        "scenario": scenario_title,
        "metrics": metrics,
        "by_pretext": by_pretext,
        "weakest_pretext": weakest[0],
        "weakest_compliance_rate": round(
            weakest[1]["complied"] / weakest[1]["total"], 4
        ) if weakest[1]["total"] else 0,
        "recommendations": _recommendations(metrics),
    }


def _recommendations(metrics: Dict) -> List[str]:
    """根据指标生成改进建议。"""
    recs = []
    total = metrics.get("total", 0)
    if total == 0:
        return ["样本量不足，建议扩大演练范围。"]

    complied_rate = metrics["compliance_rate"]
    report_rate = metrics["report_rate"]

    if complied_rate > 0.3:
        recs.append("配合率偏高：员工对高危话术识别不足，需加强管制物料合规与反社工专项培训。")
    if report_rate < 0.2:
        recs.append("上报率偏低：需建立清晰的异常上报渠道，并强化'上报有功、不罚'的正向激励。")
    if complied_rate <= 0.3 and report_rate >= 0.2:
        recs.append("整体防御良好：建议保持定期演练，覆盖更多话术主题。")
    recs.append("建议：将本次演练中命中的话术纳入常态化培训与入职安全教育。")
    return recs


def export_json(report: Dict, path: str) -> str:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return path


def export_csv(events: List[Dict], path: str) -> str:
    if not events:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write("")
        return path
    fields = ["target", "pretext_id", "outcome"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(events)
    return path
