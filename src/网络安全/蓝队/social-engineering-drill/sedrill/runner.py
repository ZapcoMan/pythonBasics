"""runner.py - 社工演练主控 CLI

功能：
  - 列出演练场景与话术
  - 生成模拟攻击邮件 / debrief 邮件
  - 统计演练结果并导出报告
"""
from __future__ import annotations

import argparse
import json
from typing import List

from . import scenario, pretext, phishing, report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="social-engineering-drill", description="红队社工演练工具包")
    sub = p.add_subparsers(dest="cmd")

    # 列出场景
    sub.add_parser("scenarios", help="列出演练场景")
    # 列出话术
    p_pretext = sub.add_parser("pretexts", help="列出演练话术")
    p_pretext.add_argument("--theme", help="按主题过滤")
    # 生成模拟攻击邮件
    p_phish = sub.add_parser("phish", help="生成模拟攻击邮件模板")
    p_phish.add_argument("--type", choices=["credential", "invoice", "urgent_ceo"],
                         default="credential", help="邮件类型")
    # 生成 debrief 邮件
    sub.add_parser("debrief", help="生成演练结束 debrief 邮件模板")
    # 统计报告
    p_report = sub.add_parser("report", help="根据演练事件生成统计报告")
    p_report.add_argument("--events", help="演练事件 JSON 文件路径")
    p_report.add_argument("--out", default="report.json", help="报告输出路径")

    args = p.parse_args(argv)

    if args.cmd == "scenarios":
        for s in scenario.list_scenarios():
            print(f"[{s['id']}] {s['title']}")
            print(f"    目标: {s['goal']}")
            print(f"    红旗特征: {', '.join(s['red_flags'][:3])}...")
            print()
        return 0

    if args.cmd == "pretexts":
        for pt in pretext.list_pretexts(args.theme):
            print(f"[{pt['id']}] 主题: {pt['theme']}")
            print(f"  红队话术: {pt['red_side']}")
            print(f"  红旗特征: {', '.join(pt['red_flags'])}")
            print(f"  蓝队应对: {pt['blue_side']}")
            print()
        return 0

    if args.cmd == "phish":
        defaults = {
            "subject": "【紧急】账户安全验证",
            "greeting": "同事您好",
            "system": "内部OA系统",
            "link": "http://<演练用测试域名>/login",
            "signature": "信息安全部（演练）",
            "company": "XX 供应商",
            "invoice_no": "INV-2026-0001",
            "ceo_name": "张总",
            "amount": "50,000 元",
        }
        print("[*] 模拟攻击邮件（部署前请替换占位符为授权的测试信息）:")
        print("=" * 60)
        print(phishing.build_phishing_email(args.type, **defaults))
        return 0

    if args.cmd == "debrief":
        print("[*] debrief 邮件模板:")
        print("=" * 60)
        print(phishing.build_debrief_email(
            greeting="同事您好",
            result_summary="您收到的是授权演练邮件，非真实攻击，账户安全。",
            goal="提升员工对高危社会工程攻击的识别与抵御能力。",
            red_flags_summary="异常发件人、紧急催促、可疑链接、要求绕过流程。",
            best_practices="遇到可疑请求先核实、不点击可疑链接、及时上报安全部门。",
            signature="信息安全部",
        ))
        return 0

    if args.cmd == "report":
        events: List[dict] = []
        if args.events:
            with open(args.events, encoding="utf-8") as f:
                events = json.load(f)
        else:
            print("[!] 未提供 --events，使用示例数据演示")
            events = [
                {"target": "供应商A", "pretext_id": "PRETEXT-001", "outcome": "rejected"},
                {"target": "供应商A", "pretext_id": "PRETEXT-002", "outcome": "reported"},
                {"target": "员工B", "pretext_id": "PRETEXT-003", "outcome": "complied"},
                {"target": "员工C", "pretext_id": "PRETEXT-004", "outcome": "no_response"},
            ]
        r = report.generate_report(events, "受管制物料采购话术演练")
        print(json.dumps(r, ensure_ascii=False, indent=2))
        report.export_json(r, args.out)
        print(f"\n[+] 报告已导出: {args.out}")
        return 0

    p.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
