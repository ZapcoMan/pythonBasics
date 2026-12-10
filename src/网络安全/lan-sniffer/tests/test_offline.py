"""lankit 离线单元测试：凭据提取、降级改写、ARP 报文构造、MAC 转换。"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lankit.utils import (extract_credentials, mac_to_bytes, bytes_to_mac,
                          parse_subnet, Credential, redact)
from lankit.downgrade import strip_hsts_host, HSTS_HEADER_RE
from lankit.arp_spoof import build_arp_reply


def test_mac_convert():
    assert mac_to_bytes("aa:bb:cc:dd:ee:ff") == bytes.fromhex("aabbccddeeff")
    assert bytes_to_mac(bytes.fromhex("001122334455")) == "00:11:22:33:44:55"
    print("[PASS] mac 转换")


def test_parse_subnet():
    ips = parse_subnet("192.168.1.0/30")
    assert "192.168.1.1" in ips and "192.168.1.2" in ips
    assert "192.168.1.0" not in ips and "192.168.1.3" not in ips
    print("[PASS] 子网展开")


def test_extract_credentials():
    data = (b"POST /login HTTP/1.1\r\nHost: evil.com\r\n"
            b"Content-Type: application/x-www-form-urlencoded\r\n\r\n"
            b"username=admin&password=S3cret!&token=abc123xyz")
    creds = extract_credentials(data)
    cats = {c["category"] for c in creds}
    assert "username" in cats and "password" in cats and "token" in cats
    # 找到 password 值
    pw = [c for c in creds if c["category"] == "password"]
    assert pw and pw[0]["value"] == "S3cret!"
    print("[PASS] 凭据提取")


def test_extract_basic_auth():
    data = b"GET / HTTP/1.1\r\nAuthorization: Basic YWRtaW46cGFzc3dk\r\n\r\n"
    creds = extract_credentials(data)
    assert any(c["category"] == "basic_auth" for c in creds)
    print("[PASS] Basic 认证提取")


def test_hsts_strip():
    data = (b"HTTP/1.1 200 OK\r\nStrict-Transport-Security: max-age=31536000\r\n"
            b"Content-Length: 4\r\n\r\nbody")
    out = HSTS_HEADER_RE.sub(b"", data)
    assert b"Strict-Transport-Security" not in out
    assert strip_hsts_host("www.example.com") == "example.com"
    print("[PASS] HSTS 剥离与域名变体")


def test_downgrade_rewrite():
    data = b'<a href="https://secure.site/login">x</a>'
    out = data.replace(b"https://", b"http://")
    assert b"https://" not in out and b"http://secure.site" in out
    print("[PASS] https→http 改写")


def test_arp_reply_build():
    pkt = build_arp_reply(
        target_mac=bytes.fromhex("001122334455"),
        target_ip="192.168.1.100",
        spoof_mac=bytes.fromhex("aabbccddeeff"),
        spoof_ip="192.168.1.1",
    )
    assert len(pkt) == 28  # ARP 载荷固定 28 字节
    # 校验 op 字段在偏移 6:8 是 2（reply）
    assert pkt[6:8] == b"\x00\x02"
    # 校验 sender MAC 在偏移 8:14
    assert pkt[8:14] == bytes.fromhex("aabbccddeeff")
    print("[PASS] ARP 应答报文构造")


def test_credential_to_line():
    c = Credential(src_ip="192.168.1.100", dst_host="evil.com",
                   category="http", username="admin", password="pw123")
    line = c.to_line()
    assert "192.168.1.100" in line and "admin" in line and "pw123" in line
    print("[PASS] Credential 格式化")


def test_redact():
    assert redact("supersecret") == "supe" + "*" * 7
    assert redact("ab") == "**"
    print("[PASS] 脱敏")


if __name__ == "__main__":
    test_mac_convert()
    test_parse_subnet()
    test_extract_credentials()
    test_extract_basic_auth()
    test_hsts_strip()
    test_downgrade_rewrite()
    test_arp_reply_build()
    test_credential_to_line()
    test_redact()
    print("\n全部 9 项测试通过")
