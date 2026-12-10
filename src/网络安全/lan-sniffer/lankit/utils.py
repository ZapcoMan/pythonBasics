"""通用工具：接口解析、MAC 获取、子网计算、凭据正则、输出格式化。"""

from __future__ import annotations

import ipaddress
import re
import socket
import struct
from dataclasses import dataclass
from typing import List, Optional, Tuple

# ---------------------------------------------------------------------------
# 网络接口与 MAC
# ---------------------------------------------------------------------------

def get_default_iface() -> str:
    """获取默认出网网卡名（用于 ARP 欺骗的发送接口）。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return get_iface_by_ip(ip)
    except OSError:
        return ""


def get_iface_by_ip(ip: str) -> str:
    """根据本机 IP 反查网卡名。"""
    import psutil
    for name, addrs in psutil.net_if_addrs().items():
        for a in addrs:
            if a.family == socket.AF_INET and a.address == ip:
                return name
    return ""


def get_local_ip(iface: Optional[str] = None) -> str:
    """获取本机 IPv4 地址。"""
    import psutil
    iface = iface or get_default_iface()
    for name, addrs in psutil.net_if_addrs().items():
        if iface and name != iface:
            continue
        for a in addrs:
            if a.family == socket.AF_INET:
                return a.address
    return ""


def get_mac(ip: str, iface: Optional[str] = None) -> str:
    """获取指定 IP 的 MAC 地址（用 arp 表，缺省触发一次探测）。"""
    import psutil
    mac = ""
    try:
        for nic, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family == psutil.AF_LINK and getattr(a, "address", ""):
                    # 这里不直接匹配 ip，由调用方结合 arp 表判断
                    pass
    except Exception:
        pass

    # 从系统 ARP 表读
    try:
        with open("/proc/net/arp") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 4 and parts[0] == ip:
                    mac = parts[3]
                    break
    except OSError:
        pass

    # Windows: arp -a 输出解析
    if not mac and _is_windows():
        import subprocess
        r = subprocess.run(["arp", "-a"], capture_output=True, text=True)
        for line in r.stdout.splitlines():
            if ip in line:
                m = re.search(r"([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}", line)
                if m:
                    mac = m.group(0).replace("-", ":").lower()
                    break
    return mac


def _is_windows() -> bool:
    import platform
    return platform.system() == "Windows"


def parse_subnet(cidr: str) -> List[str]:
    """把 CIDR（如 192.168.1.0/24）展开为 IP 列表（去掉网络/广播地址）。"""
    net = ipaddress.ip_network(cidr, strict=False)
    hosts = list(net.hosts())
    return [str(h) for h in hosts]


def mac_to_bytes(mac: str) -> bytes:
    """把 'aa:bb:cc:dd:ee:ff' 转成 6 字节。"""
    return bytes(int(x, 16) for x in mac.split(":"))


def bytes_to_mac(b: bytes) -> str:
    return ":".join(f"{x:02x}" for x in b[:6])


# ---------------------------------------------------------------------------
# 凭据提取正则
# ---------------------------------------------------------------------------

CRED_PATTERNS: List[Tuple[str, "re.Pattern", str]] = [
    # (类别, 正则, 说明)
    ("password", re.compile(rb"(?i)(?:passwd|password|pwd|pass|psw)[=:&]\s*([^&\s\"']{1,64})"), "口令"),
    ("username", re.compile(rb"(?i)(?:username|user|login|account|email|uname)[=:&]\s*([^&\s\"']{1,64})"), "用户名"),
    ("token", re.compile(rb"(?i)(?:token|access_token|api[_-]?key|sessionid|session)[=:&]\s*([^&\s\"']{8,128})"), "令牌/Session"),
    ("authorization", re.compile(rb"(?i)authorization:\s*(Bearer\s+)?([A-Za-z0-9._~+\/-]{16,}=*)"), "Authorization 头"),
    ("cookie", re.compile(rb"(?i)(?:set-)?cookie:\s*([^\r\n]{4,256})"), "Cookie"),
    ("basic_auth", re.compile(rb"(?i)authorization:\s*Basic\s+([A-Za-z0-9+/=]{8,})"), "HTTP Basic 认证"),
]


def extract_credentials(data: bytes) -> List[dict]:
    """从一段原始字节里提取疑似凭据。"""
    found = []
    for cat, rx, desc in CRED_PATTERNS:
        for m in rx.finditer(data):
            groups = m.groups()
            val = groups[-1] if groups else b""
            try:
                val_s = val.decode("utf-8", "replace")
            except Exception:
                val_s = str(val)
            if not val_s:
                continue
            found.append({
                "category": cat,
                "desc": desc,
                "value": val_s,
            })
    return found


# ---------------------------------------------------------------------------
# 输出格式化
# ---------------------------------------------------------------------------

@dataclass
class Credential:
    """一条抓到的凭据。"""
    src_ip: str
    dst_host: str
    category: str
    username: str = ""
    password: str = ""
    extra: str = ""

    def to_line(self) -> str:
        return (f"[{self.src_ip}] {self.dst_host}  "
                f"{self.category}  u={self.username or '-'}  p={self.password or '-'}  "
                f"{self.extra}")


def redact(v: str, keep: int = 4) -> str:
    """对敏感值做脱敏显示（完整值仍在报告文件里）。"""
    if len(v) <= keep:
        return "*" * len(v)
    return v[:keep] + "*" * (len(v) - keep)
