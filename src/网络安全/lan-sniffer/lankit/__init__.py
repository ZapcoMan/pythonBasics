"""lankit —— 局域网流量劫持与凭据抓取工具包（教学/授权评估用途）。

四段流水线：
  1. arp_spoof  —— ARP 双向欺骗，把目标流量引到本机
  2. downgrade  —— SSLStrip 类 HTTPS→HTTP 降级（HSTS 绕过 + 相对链接改写）
  3. sniffer    —— 抓取 HTTP 明文流量，还原登录口令
  4. report     —— 结果汇总与凭据提取

所有模块均可独立使用，也提供 run.py 一站式入口。
"""

__version__ = "1.0.0"

__all__ = [
    "arp_spoof",
    "downgrade",
    "sniffer",
    "report",
    "utils",
]
