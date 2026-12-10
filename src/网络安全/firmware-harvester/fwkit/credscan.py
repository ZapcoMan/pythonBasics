# -*- coding: utf-8 -*-
"""凭据与私钥扫描：文件系统里的账号、哈希、私钥、令牌、PSK

输出结构统一为：
    {
      "severity": "critical|high|medium|low|info",
      "category": "private_key|shadow_hash|password|token|wifi_psk|...",
      "file": "相对路径", "line": 12, "match": "截断后的证据",
      "extra": {...}          # 如 hashcat_mode、用户名、hash 类型
    }
"""

import os
import re
from collections import Counter

from .utils import (human_size, is_probably_text, printable_strings, sha1_text,
                    safe_name, warn)

# ---------------------------------------------------------------- 严重级别

SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

# ---------------------------------------------------------------- 哈希模式

HASHCAT_MODES = [
    (r"^\$1\$", 500, "md5crypt"),
    (r"^\$2[aby]\$", 3200, "bcrypt"),
    (r"^\$5\$", 7400, "sha256crypt"),
    (r"^\$6\$", 1800, "sha512crypt"),
    (r"^\$apr1\$", 1600, "apache-md5"),
    (r"^\$y\$", None, "yescrypt（hashcat 需 7.x+ 或用 john）"),
    (r"^\$argon2", None, "argon2（hashcat mode 34000 视版本）"),
    (r"^[a-f0-9]{32}$", 0, "raw-md5（不确定，需确认）"),
    (r"^[a-f0-9]{40}$", 100, "raw-sha1"),
    (r"^[a-f0-9]{64}$", 1400, "raw-sha256"),
    (r"^[./0-9A-Za-z]{13}$", 1500, "descrypt"),
    (r"^[./0-9A-Za-z]{20}$", 500, "md5crypt（旧格式）"),
]


def hashcat_hint(h):
    for pat, mode, name in HASHCAT_MODES:
        if re.match(pat, h):
            return {"type": name, "mode": mode}
    return {"type": "unknown", "mode": None}


# ---------------------------------------------------------------- 内容规则

# (类别, 级别, 正则, 说明)
CONTENT_RULES = [
    # ---------- 私钥 ----------
    ("private_key", "critical",
     re.compile(rb"-----BEGIN (?:RSA |DSA |EC |OPENSSH |PGP )?PRIVATE KEY-----", re.M),
     "PEM 私钥"),
    ("private_key", "critical",
     re.compile(rb"-----BEGIN ENCRYPTED PRIVATE KEY-----", re.M),
     "PEM 加密私钥（需口令）"),
    ("private_key", "critical",
     re.compile(rb"PuTTY-User-Key-File-\d", re.M),
     "PuTTY 私钥"),
    ("certificate", "info",
     re.compile(rb"-----BEGIN CERTIFICATE-----", re.M),
     "X.509 证书"),

    # ---------- 账号文件 ----------
    ("shadow_hash", "critical",
     re.compile(rb"^(?P<user>[A-Za-z0-9_.\-]{1,32}):(?P<hash>\$[^:\s]{6,}):(?P<rest>[^:]*:[^:]*:[^:]*:[^:]*:[^:]*:[^:]*)$", re.M),
     "/etc/shadow 口令哈希"),
    ("account", "medium",
     re.compile(rb"^(?P<user>root|admin|support|user|guest):[^:]*:0:0:", re.M),
     "passwd 中的管理员账号"),
    ("basic_auth", "high",
     re.compile(rb"^(?P<user>[^:\s]{1,32}):(?P<hash>\$apr1\$[^:\s]+|\$2[aby]\$[^:\s]+|[A-Za-z0-9./]{13,22})$", re.M),
     "htpasswd / 基础认证哈希"),

    # ---------- 配置里的口令 ----------
    ("password", "high",
     re.compile(rb"""(?ix)
        (?:password|passwd|pwd|pass|passphrase|secret|admin_pass|login_pass)
        \s*[:=]\s*
        (["']?)(?P<val>[^\s"'#;,\r\n]{3,80})\1
     """, re.M),
     "配置项中的明文口令"),
    ("password", "medium",
     re.compile(rb"""(?ix)
        (?:^|[\s"'])  (?:root|admin|telnet|supervisor)  \s*[:=]\s*
        (?P<val>[A-Za-z0-9!@#%^&*_\-+.]{3,40})  \s*$
     """, re.M),
     "管理员凭据对"),
    ("wifi_psk", "high",
     re.compile(rb"""(?ix)(?:^|[\s"'])(?:psk|wpa_passphrase|wpa-psk|wpa_psk)
        \s*[:=]\s*["']?(?P<val>[^\s"';,\r\n]{8,64})""", re.M),
     "WiFi PSK / WPA 口令"),
    ("wifi_psk", "high",
     re.compile(rb"""(?ix)option\s+(?:key|psk)\s+["'](?P<val>[^"'\r\n]{8,64})["']""", re.M),
     "OpenWrt UCI 中的 WiFi 密钥"),
    ("wifi_psk", "high",
     re.compile(rb"""(?ix)ssid\s*[:=]\s*["']?(?P<val>[^\s"';,\r\n]{1,32})""", re.M),
     "WiFi SSID"),
    ("token", "high",
     re.compile(rb"""(?ix)
        (?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|client[_-]?secret|
           secret[_-]?key|private[_-]?token|bearer)
        \s*[:=]\s*(["']?)(?P<val>[A-Za-z0-9\-_.=+/]{12,200})\1
     """, re.M),
     "API Key / Token"),
    ("token", "high",
     re.compile(rb"AKIA[0-9A-Z]{16}", re.M), "AWS Access Key ID"),
    (r"token", "high",
     re.compile(rb"(?:gh[pousr]_[A-Za-z0-9]{36,}|xox[baprs]-[A-Za-z0-9\-]{10,}|AIza[0-9A-Za-z_\-]{35})", re.M),
     "GitHub / Slack / Google 令牌"),
    ("token", "medium",
     re.compile(rb"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}", re.M),
     "JWT"),
    ("conn_string", "high",
     re.compile(rb"(?P<val>(?:mysql|postgres|postgresql|mongodb|redis|amqp|ftp|ssh|telnet)://[^\s:/@]{1,32}:[^\s@]{1,64}@[^\s/\"']+)", re.M),
     "带口令的连接串"),
    ("db_cred", "high",
     re.compile(rb"""(?ix)
        (?:db_?pass(?:word)?|mysql_?pass(?:word)?|database_?password|db_pwd)
        \s*[:=]\s*(["']?)(?P<val>[^\s"'#;,\r\n]{1,80})\1
     """, re.M),
     "数据库口令"),

    # ---------- 服务暴露面 ----------
    ("service_exposure", "high",
     re.compile(rb"(?i)(?:^|[\s\"'])(?:/usr/sbin/|/sbin/|/bin/)?(?:utelnetd|telnetd)\b"),
     "Telnet 服务（明文协议，凭据可嗅探）"),
    ("service_exposure", "info",
     re.compile(rb"(?i)(?:^|[\s\"'])(?:/usr/sbin/|/sbin/)?dropbear\b"),
     "Dropbear SSH 服务"),
    ("service_exposure", "low",
     re.compile(rb"(?i)httpd\s+-?[a-z]?.*-p\s*\d+"),
     "HTTP 服务启动项"),
    ("service_exposure", "medium",
     re.compile(rb"(?i)allow_empty_password|no_password|skip_password"),
     "跳过口令校验的配置项"),
]

# 二进制 strings 扫描时只保留这些类别（其余规则在乱序文本上误报率过高）
RAW_ALLOWED_CATEGORIES = {
    "private_key", "certificate", "shadow_hash", "token", "wifi_psk",
    "password", "conn_string", "db_cred", "basic_auth",
}

# 文件名规则：(匹配模式, 类别, 级别, 说明)
NAME_RULES = [
    (re.compile(r"(^|/)etc/shadow-?$"), "shadow_hash", "critical", "/etc/shadow（整份口令哈希）"),
    (re.compile(r"(^|/)etc/passwd$"), "account", "medium", "/etc/passwd"),
    (re.compile(r"(^|/)etc/group$"), "account", "low", "/etc/group"),
    (re.compile(r"(^|/)etc/dropbear/"), "private_key", "critical", "Dropbear SSH 主机密钥"),
    (re.compile(r"(^|/)etc/ssh/ssh_host_.*key$"), "private_key", "critical", "OpenSSH 主机私钥"),
    (re.compile(r"(^|/)(id_rsa|id_dsa|id_ecdsa|id_ed25519)$"), "private_key", "critical", "用户 SSH 私钥"),
    (re.compile(r"\.(pem|key|p12|pfx|jks|keystore)$"), "private_key", "high", "密钥/证书文件"),
    (re.compile(r"(^|/)etc/config/(wireless|network|system|dropbear|httpd|dhcp)$"),
     "config", "medium", "OpenWrt UCI 配置"),
    (re.compile(r"(^|/)etc/(wpa_supplicant|hostapd)\.conf$"), "wifi_psk", "high", "WiFi 配置"),
    (re.compile(r"(^|/)etc/(passwd|shadow|group)$"), "account", "medium", "系统账号文件"),
    (re.compile(r"(^|/)root/\.ssh/authorized_keys$"), "ssh_key", "medium", "root 授权公钥"),
    (re.compile(r"\.(ovpn|conf|ini|cfg|yaml|yml|json|xml|env)$"), "config", "low", "配置文件"),
]


# 中间产物（压缩流/切割块）不重复扫描：其内容已由解包后的真实文件覆盖
SKIP_PATTERNS = [
    re.compile(r"^(?:gzip|xz|bzip2|lzma-alone|zstd|lz4|compress-Z|carved|uimage|trx|seama)-", re.I),
    re.compile(r"\.(?:ubifs|decompressed)$", re.I),
    re.compile(r"[\\/]_tmp[\\/]blob-", re.I),
    re.compile(r"\.part$", re.I),
]


class CredScanner:
    def __init__(self, raw_scan=False, max_file_size=32 << 20, verbose=False, verify=False,
                 skip_intermediates=True):
        self.raw_scan = raw_scan          # 对二进制也做 strings 扫描
        self.max_file_size = max_file_size
        self.verbose = verbose
        self.verify = verify              # 对私钥/证书做格式校验
        self.skip_intermediates = skip_intermediates
        self.findings = []
        self._seen = set()
        self.file_stats = {"scanned": 0, "skipped": 0, "bytes": 0, "intermediate_skipped": 0}

    # ---------- 入口

    def scan_paths(self, paths):
        for p in paths:
            if os.path.isfile(p):
                self._scan_file(p, os.path.basename(p))
            elif os.path.isdir(p):
                for dp, _dn, files in os.walk(p):
                    for fn in files:
                        fp = os.path.join(dp, fn)
                        rel = os.path.relpath(fp, p)
                        self._scan_file(fp, rel)
        self.findings.sort(key=lambda f: (SEV_ORDER.get(f["severity"], 9), f["category"], f["file"]))
        return self.findings

    def summary(self):
        by_sev = Counter(f["severity"] for f in self.findings)
        by_cat = Counter(f["category"] for f in self.findings)
        return {
            "total": len(self.findings),
            "by_severity": dict(by_sev),
            "by_category": dict(by_cat),
            "files_scanned": self.file_stats["scanned"],
            "files_skipped": self.file_stats["skipped"],
            "bytes_scanned": self.file_stats["bytes"],
        }

    # ---------- 单文件

    def _scan_file(self, path, rel):
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        if size == 0:
            return
        # 中间产物跳过（内容会在解包后的真实文件里再出现一次）
        base = os.path.basename(rel.replace("\\", "/"))
        if self.skip_intermediates and any(p.search(base) for p in SKIP_PATTERNS):
            self.file_stats["intermediate_skipped"] += 1
            return
        if size > self.max_file_size:
            self.file_stats["skipped"] += 1
            if self.verbose:
                warn(f"跳过（过大 {human_size(size)}）: {rel}")
            return

        # 文件名规则（不需要读内容）
        for pat, cat, sev, desc in NAME_RULES:
            if pat.search(rel.replace("\\", "/")):
                self._add(sev, cat, rel, 0, desc, {"size": size, "by": "filename"})

        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            self.file_stats["skipped"] += 1
            return
        self.file_stats["scanned"] += 1
        self.file_stats["bytes"] += size

        text_mode = is_probably_text(data)
        blob = data
        line_base = 1
        if not text_mode:
            if not self.raw_scan:
                return
            # 二进制：抽字符串再扫，偏移不再映射到行号
            blob = "\n".join(printable_strings(data, 6)).encode("ascii", "replace")
            line_base = 0

        for cat, sev, rx, desc in CONTENT_RULES:
            if not text_mode and cat not in RAW_ALLOWED_CATEGORIES:
                continue
            for m in rx.finditer(blob):
                groups = m.groupdict() if m.groupdict() else {}
                val = ""
                for key in ("val", "hash", "user"):
                    if groups.get(key):
                        val = groups[key].decode("utf-8", "replace")
                        break
                if not val:
                    val = m.group(0).decode("utf-8", "replace")

                line = blob[:m.start()].count(b"\n") + line_base if line_base else 0
                extra = {"desc": desc, "by": "content", "length": len(val)}

                if cat == "shadow_hash" and val.startswith("$"):
                    extra.update(hashcat_hint(val))
                    extra["user"] = groups.get("user", b"").decode("utf-8", "replace")
                    # 用户名也单独记一条，避免只有哈希没有对应账号
                if cat == "basic_auth":
                    extra.update(hashcat_hint(val))
                if cat == "private_key" and self.verify:
                    extra.update(self._verify_pem(blob[m.start():m.start() + 4096]))

                # 私钥/证书/服务项本身就不是秘密值，保持原样更利于定位
                evidence = val if cat in ("private_key", "certificate", "service_exposure") \
                    else self._redact(val)
                self._add(sev, cat, rel, line, evidence, extra)

        # shadow 整份文件额外做一次全量哈希提取
        if re.search(r"(^|/)etc/shadow", rel.replace("\\", "/")):
            self._parse_shadow(data, rel)

    def _parse_shadow(self, data, rel):
        for line in data.splitlines():
            parts = line.split(b":")
            if len(parts) < 2:
                continue
            user = parts[0].decode("utf-8", "replace")
            h = parts[1].decode("utf-8", "replace").strip()

            # 空哈希 = 无口令，可直接登录（比有哈希更严重）
            if h == "":
                self._add("critical", "shadow_hash", rel, 0,
                          f"{user}:(空)", {"desc": "无口令账号，可直接登录", "user": user, "hash": ""})
                continue
            if h in ("!", "*", "!!", "!*", "x"):
                self._add("info", "account", rel, 0,
                          f"{user}:{h}", {"desc": "锁定或占位账号（不可登录）", "user": user})
                continue
            if not h.startswith("$"):
                continue

            hint = hashcat_hint(h)
            self._add("critical", "shadow_hash", rel, 0,
                      f"{user}:{h[:24]}…",
                      {"desc": f"可破解口令哈希（{hint['type']}）", "user": user,
                       "hash": h, **hint})

    # ---------- 工具

    @staticmethod
    def _verify_pem(blob):
        """校验 PEM 结构：有正确配对的 BEGIN/END 且 base64 体可解码。

        装了 cryptography 就进一步确认能否真正加载（私钥是否完整、是否加密）。
        """
        m = re.search(rb"-----BEGIN ([A-Z ]+)-----(.+?)-----END \1-----", blob, re.S)
        if not m:
            return {"key_format": "PEM（结构不完整，疑似被截断）", "key_valid": False}
        kind = m.group(1).decode("ascii", "replace")
        body = re.sub(rb"\s+", b"", m.group(2))
        import base64
        try:
            der = base64.b64decode(body + b"=" * (-len(body) % 4))
        except Exception:  # noqa: BLE001
            return {"key_format": kind, "key_valid": False}
        out = {"key_format": kind, "key_bytes": len(der), "key_valid": len(der) > 100}
        try:
            from cryptography.hazmat.primitives import serialization
            if "PRIVATE KEY" in kind and "ENCRYPTED" not in kind:
                serialization.load_pem_private_key(m.group(0), password=None)
                out["key_parsed"] = True
        except ImportError:
            pass
        except Exception:  # noqa: BLE001
            out["key_parsed"] = False
        return out

    def _add(self, sev, cat, rel, line, evidence, extra):
        key = (cat, sha1_text(evidence[:160]))
        if key in self._seen:
            return
        self._seen.add(key)
        self.findings.append({
            "severity": sev,
            "category": cat,
            "file": rel,
            "line": line,
            "match": evidence[:160],
            "extra": extra,
        })

    @staticmethod
    def _redact(v, keep=6):
        """长口令打码，保留前几位以便比对；短口令原样保留（本来就得复现）"""
        v = v.strip()
        if len(v) <= keep + 4:
            return v
        return v[:keep] + "…" + v[-2:]
