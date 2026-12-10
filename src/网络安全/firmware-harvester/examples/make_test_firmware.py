#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成一个与真实路由器固件结构相同的测试镜像（无需任何外部工具）

结构：
    TRX 容器
      ├── loader   随机字节（模拟 bootloader）
      ├── linux    gzip(cpio newc)  —— 模拟内核 + initramfs
      └── rootfs   gzip(cpio newc)  —— 模拟根文件系统（含凭据、私钥、配置）

用途：验证 fwkit 的识别 / 解包 / 扫描三段链路是否真的能跑通。

    python examples/make_test_firmware.py -o examples/test-fw.bin
"""

import argparse
import gzip
import os
import struct
import time
import zlib


# ---------------------------------------------------------------- cpio 写入

def cpio_entry(name, data=b"", mode=0o100644, ino=0, nlink=1):
    name_b = name.encode() + b"\x00"
    fields = [
        ino, mode, 0, 0, nlink, int(time.time()),
        len(data), 0, 0, 0, 0, len(name_b), 0,
    ]
    hdr = b"070701" + b"".join(f"{f:08x}".encode() for f in fields)
    out = hdr + name_b
    out += b"\x00" * ((4 - len(out) % 4) % 4)
    out += data
    out += b"\x00" * ((4 - len(data) % 4) % 4)
    return out


def build_cpio(files):
    """files: [(path, bytes, mode)]"""
    out = b""
    ino = 100
    for path, data, mode in files:
        # 自动补齐父目录条目
        parts = path.split("/")[:-1]
        for i in range(len(parts)):
            d = "/".join(parts[:i + 1]) + "/"
            if not any(f[0] == d for f in files):
                pass  # 简化：不写目录条目，解包器会自动建目录
        out += cpio_entry(path, data, mode, ino)
        ino += 1
    out += cpio_entry("TRAILER!!!", b"", 0, ino)
    return out


# ---------------------------------------------------------------- 测试内容

FAKE_RSA_KEY = b"""-----BEGIN RSA PRIVATE KEY-----
MIIBOgIBAAJBAKj34GkxFhD90vcNLYLInFEX6Ppy1tPf9Cnzj4p4WGeKLs1Pt8Qu
KUpRKfFLfRYC9AIKjbJTWit+CqvjWYzvQwECAwEAAQJAIJLixBy2qpFoS4DSmoEm
o3qGy0t6z09AIJtH+5OeRV1be+N4cDYJKffGzDa88vQENZiRm0GRq6a+HPGQMd2k
-----END RSA PRIVATE KEY-----
"""

FAKE_EC_KEY = b"""-----BEGIN EC PRIVATE KEY-----
MHcCAQEEIK7z1oMYvCk8q1xJ0dQ0m3l7hKvWJ8oQfVY3pXrN2sLhoAoGCCqGSM49
AwEHoUQDQgAE4pQ0m2yQ3rXjKpLmN8vCwZ1sT7bFhYdR6uEoA9iJkL0mNoPqRsTu
-----END EC PRIVATE KEY-----
"""


def build_rootfs():
    files = [
        ("etc/passwd", b"""root:x:0:0:root:/root:/bin/ash
admin:$1$Xy7kLm9p$0aB3cD5eF7gH9iJ1kL3mN.:1000:1000:Admin:/home/admin:/bin/sh
support:x:1001:1001:Support:/home/support:/bin/sh
nobody:x:65534:65534:nobody:/var:/bin/false
""", 0o100644),
        ("etc/shadow", b"""root:$1$ab12Cd34$kQ8vN1xY2zA3bC4dE5fG6.:19000:0:99999:7:::
admin:$6$rounds=5000$sAlTsAlTsAlT$3J9kLmNoPqRsTuVwXyZ0aB1cD2eF3gH4iJ5kL6mN7oP8qR9sT0uV1wX2yZ.3aB4cD5eF6gH7iJ8kL9mN0oP.:19000:0:99999:7:::
support:$5$saltsalt$1a2B3c4D5e6F7g8H9i0J1k2L3m4N5o6P7q8R9s0T.:19000:0:99999:7:::
guest:!:19100:0:99999:7:::
""", 0o100600),
        ("etc/group", b"root:x:0:\nadmin:x:1000:\n", 0o100644),
        ("etc/dropbear/dropbear_rsa_host_key", FAKE_RSA_KEY, 0o100600),
        ("etc/ssl/private/server.key", FAKE_EC_KEY, 0o100600),
        ("etc/config/wireless", b"""config wifi-iface 'default_radio0'
	option device 'radio0'
	option network 'lan'
	option mode 'ap'
	option ssid 'HomeNet-5G'
	option encryption 'psk2'
	option key 'MyS3cretWifiPassw0rd'
	option wpa_passphrase 'MyS3cretWifiPassw0rd'
""", 0o100644),
        ("etc/config/system", b"""config system
	option hostname 'OpenWrt'
	option timezone 'CST-8'

config credentials
	option username 'root'
	option password 'admin123'
""", 0o100644),
        ("root/.ssh/authorized_keys", b"ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQC7 test@buildhost\n", 0o100600),
        ("www/cgi-bin/login.cgi", """#!/bin/sh
# hardcoded admin credential (test fixture)
ADMIN_USER="admin"
ADMIN_PASS="Sup3rS3cret!"
API_KEY="a1b2c3d4e5f60718293a4b5c6d7e8f90"
DB_PASSWORD="mysql_r00t_pw"
echo "Content-type: text/html"
""".encode(), 0o100755),
        ("etc/config/dropbear", b"""config dropbear
	option PasswordAuth 'on'
	option RootPasswordAuth 'on'
	option Port '22'
""", 0o100644),
        ("bin/busybox", os.urandom(20000), 0o100755),
        ("etc/banner", b"OpenWrt 21.02 / fwkit test image\n", 0o100644),
    ]
    return gzip.compress(build_cpio(files), 9)


def build_kernel():
    files = [
        ("init", b"#!/bin/sh\nexec /sbin/init\n", 0o100755),
        ("lib/firmware/note.txt", b"kernel initramfs placeholder\n", 0o100644),
    ]
    return gzip.compress(build_cpio(files), 9)


def build_trx(loader, kernel, rootfs):
    """TRX: HDR0 len crc32 flag_version offsets[3]"""
    header_len = 28
    off_loader = header_len
    off_kernel = off_loader + len(loader)
    off_rootfs = off_kernel + len(kernel)
    total = off_rootfs + len(rootfs)

    body_wo_crc = struct.pack(">4sII", b"HDR0", total, 0) + struct.pack(">I", 1)
    body_wo_crc += struct.pack(">III", off_loader, off_kernel, off_rootfs)
    body_wo_crc += loader + kernel + rootfs
    crc = zlib.crc32(body_wo_crc[12:]) & 0xFFFFFFFF
    header = struct.pack(">4sII", b"HDR0", total, crc) + struct.pack(">I", 1)
    header += struct.pack(">III", off_loader, off_kernel, off_rootfs)
    return header + loader + kernel + rootfs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default="examples/test-fw.bin")
    ap.add_argument("--bare", action="store_true", help="只输出 gzip(cpio)，不带 TRX")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    rootfs = build_rootfs()
    kernel = build_kernel()

    if args.bare:
        blob = rootfs
    else:
        loader = os.urandom(1024)
        blob = build_trx(loader, kernel, rootfs)

    with open(args.out, "wb") as f:
        f.write(blob)

    print(f"[+] 生成 {args.out}  {len(blob)} bytes")
    print(f"    rootfs gz: {len(rootfs)}B   kernel gz: {len(kernel)}B")
    print(f"    预期: TRX 头 CRC 正确，两个 gzip 分区可解，cpio 内含 13 个条目")
    print(f"[*] 下一步: python run.py all --file {args.out} -o work")


if __name__ == "__main__":
    main()
