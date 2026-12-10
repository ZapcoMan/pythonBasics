# -*- coding: utf-8 -*-
"""报告生成：Markdown（给人看）+ JSON（给机器看）"""

import json
import os
from datetime import datetime, timezone

from .utils import human_size, sha256_file

SEV_ICON = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🔵", "info": "⚪"}
SEV_ALIAS = {"critical": "严重", "high": "高", "medium": "中", "low": "低", "info": "信息"}


def build_json(target, fetch=None, ident=None, extract=None, scan=None, summary=None):
    return {
        "target": target,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "fetch": fetch,
        "identify": ident,
        "extract": {
            "root": extract["root"] if extract else None,
            "stages": extract["results"] if extract else [],
            "missing_tools": extract["missing_tools"] if extract else [],
            "produced_files": len(extract["produced"]) if extract else 0,
        } if extract else None,
        "credentials": scan if scan else [],
        "summary": summary,
    }


def write_json(payload, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
    return path


def build_markdown(payload):
    L = []
    t = payload["target"]
    L.append(f"# 固件分析报告：{t.get('name') or t.get('path') or t.get('url')}")
    L.append("")
    L.append(f"- 生成时间：{payload['generated_at']}")
    if t.get("url"):
        L.append(f"- 来源 URL：{t['url']}")
    if t.get("path"):
        L.append(f"- 本地镜像：`{t['path']}`")
    if t.get("sha256"):
        L.append(f"- SHA256：`{t['sha256']}`")
    if t.get("size"):
        L.append(f"- 大小：{human_size(t['size'])}")
    L.append("")

    # ---- 抓取
    fr = payload.get("fetch")
    if fr and fr.get("downloaded"):
        L.append("## 1. 抓取")
        L.append("")
        L.append("| 文件 | 大小 | SHA256 |")
        L.append("|---|---|---|")
        for d in fr["downloaded"]:
            L.append(f"| `{os.path.basename(d['path'])}` | {human_size(d.get('size'))} "
                     f"| `{d.get('sha256', '')[:16]}…` |")
        L.append("")

    # ---- 识别
    ident = payload.get("identify")
    if ident:
        L.append("## 2. 格式识别")
        L.append("")
        L.append(f"- 整体熵：**{ident['entropy']:.3f}** / 8.000"
                 + ("（疑似加密或强压缩）" if ident.get("encrypted_suspect") else ""))
        L.append(f"- 布局判断：{ident.get('layout_guess')}")
        L.append("")
        if ident.get("signatures"):
            L.append("| 偏移 | 格式 | 类别 | 说明 | 解压验证 |")
            L.append("|---|---|---|---|---|")
            for s in ident["signatures"][:30]:
                v = ("✅ " + s.get("decompressed_magic", "")) if s.get("validated") is True else \
                    ("❌ 失败" if s.get("validated") is False else "—")
                L.append(f"| `0x{s['offset']:08x}` | {s['name']} | {s['kind']} | {s['desc']} | {v} |")
            L.append("")
        for c in ident.get("containers", []):
            if c.get("type") == "trx":
                L.append(f"**TRX 容器** version={c['version']} len={c['declared_len']} "
                         f"crc_ok={c['crc_ok']}")
                L.append("")
                L.append("| 分区 | 偏移 | 大小 |")
                L.append("|---|---|---|")
                for p in c["partitions"]:
                    L.append(f"| {p['name']} | `0x{p['offset']:08x}` | {human_size(p['size'])} |")
                L.append("")
            elif c.get("type") == "uimage":
                L.append(f"**uImage** name={c['name']} arch={c['arch']} os={c['os']} "
                         f"压缩={c['compression']} 载荷={human_size(c['payload_size'])}")
                L.append("")

    # ---- 解包
    ex = payload.get("extract")
    if ex:
        L.append("## 3. 解包")
        L.append("")
        if ex.get("stages"):
            L.append("| 阶段 | 格式 | 偏移 | 产出 | 条目/大小 | 工具 |")
            L.append("|---|---|---|---|---|---|")
            for s in ex["stages"]:
                out = os.path.basename(s.get("output", "")) or "-"
                amount = f"{s['entries']} 项" if "entries" in s else human_size(s.get("size", 0))
                L.append(f"| {s['stage']} | {s['format']} | `0x{s.get('offset', 0):08x}` "
                         f"| `{out}` | {amount} | {s.get('tool')} |")
            L.append("")
        L.append(f"- 提取文件总数：**{ex.get('produced_files')}**")
        if ex.get("missing_tools"):
            L.append(f"- 缺失外部工具：`{'`, `'.join(ex['missing_tools'])}`"
                     "（安装后可解开对应格式）")
        L.append("")

    # ---- 凭据
    creds = payload.get("credentials") or []
    summary = payload.get("summary") or {}
    L.append("## 4. 凭据与私钥")
    L.append("")
    if summary:
        by_sev = summary.get("by_severity", {})
        L.append("| 级别 | 数量 |")
        L.append("|---|---|")
        for sev in ("critical", "high", "medium", "low", "info"):
            if by_sev.get(sev):
                L.append(f"| {SEV_ICON[sev]} {SEV_ALIAS[sev]} | {by_sev[sev]} |")
        L.append("")
        L.append(f"共扫描 {summary.get('files_scanned', 0)} 个文件，"
                 f"命中 **{summary.get('total', 0)}** 条。")
        L.append("")

    if creds:
        for sev in ("critical", "high", "medium", "low", "info"):
            group = [c for c in creds if c["severity"] == sev]
            if not group:
                continue
            L.append(f"### {SEV_ICON[sev]} {SEV_ALIAS[sev]}（{len(group)}）")
            L.append("")
            L.append("| 类别 | 文件 | 行 | 证据 | 备注 |")
            L.append("|---|---|---|---|---|")
            for c in group[:80]:
                desc = c["extra"].get("desc", "")
                if c["extra"].get("mode"):
                    desc += f"；hashcat -m {c['extra']['mode']}（{c['extra'].get('type')}）"
                ev = c["match"].replace("|", "\\|")
                L.append(f"| {c['category']} | `{c['file']}` | {c['line']} | `{ev}` | {desc} |")
            if len(group) > 80:
                L.append(f"| … | | | 其余 {len(group) - 80} 条见 JSON | |")
            L.append("")
    else:
        L.append("未发现凭据或私钥。可能原因：文件系统未成功解开、镜像加密、凭据在云端。")
        L.append("")

    # ---- 建议
    L.append("## 5. 结论与建议")
    L.append("")
    tips = []
    if any(c["category"] == "private_key" for c in creds):
        tips.append("镜像内存在私钥 → 可离线伪造设备身份 / 解密设备间通信；"
                    "建议厂商改为每台设备唯一密钥并在产线注入，禁止把同一私钥打进量产固件。")
    if any(c["category"] == "shadow_hash" for c in creds):
        tips.append("存在可破解的口令哈希 → 用报告中的 hashcat 模式离线跑字典；"
                    "若命中，可直接 Telnet/SSH 登录同型号设备。")
    if any(c["category"] == "wifi_psk" for c in creds):
        tips.append("存在 WiFi PSK → 注意这可能只是默认配置模板，需在实机上验证。")
    if any(c["category"] == "token" for c in creds):
        tips.append("存在 API Token → 检查是否为厂商云平台长期凭据，可能影响同型号全部设备。")
    if ident and ident.get("encrypted_suspect"):
        tips.append("镜像整体高熵 → 厂商做了加密/签名。下一步：抓 OTA 升级流程取解密后镜像，"
                    "或从 Bootloader 中定位解密例程与密钥。")
    if ex and ex.get("missing_tools"):
        tips.append(f"安装缺失工具后可进一步解开：{'、'.join(ex['missing_tools'])}。")
    if not tips:
        tips.append("未发现显著风险项。建议复核是否已完整解开根文件系统。")
    for t_ in tips:
        L.append(f"- {t_}")
    L.append("")

    L.append("---")
    L.append("")
    L.append("*本报告由 fwkit 自动生成。所有结论可复现：镜像 SHA256、解包偏移、"
             "命中文件路径均已记录，可用 `fwkit extract` 与 `fwkit scan` 重跑。*")
    return "\n".join(L)


def write_markdown(payload, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(build_markdown(payload))
    return path
