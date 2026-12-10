# -*- coding: utf-8 -*-
"""格式识别：magic 扫描、容器头解析（TRX / uImage）、压缩体检证"""

import struct
import zlib

from .utils import entropy, human_size, hexdump

# ---------------------------------------------------------------- 签名表
# (magic_bytes, 名称, 类别, 说明)
# 类别: compress / fs / container / archive / exec / crypto
SIGNATURES = [
    (b"\x1f\x8b\x08",              "gzip",        "compress",  "gzip 压缩流"),
    (b"\xfd7zXZ\x00",              "xz",          "compress",  "xz/LZMA2 容器"),
    (b"BZh",                       "bzip2",       "compress",  "bzip2 压缩流"),
    (b"\x5d\x00\x00",              "lzma-alone",  "compress",  "LZMA 裸流（.lzma）"),
    (b"\x28\xb5\x2f\xfd",          "zstd",        "compress",  "zstd 压缩帧"),
    (b"\x04\x22\x4d\x18",          "lz4",         "compress",  "lz4 帧"),
    (b"\x1f\x9d",                  "compress-Z",  "compress",  "Unix compress (.Z)"),
    (b"hsqs",                      "squashfs-le", "fs",        "SquashFS 4.0（小端）"),
    (b"sqsh",                      "squashfs-be", "fs",        "SquashFS 4.0（大端）"),
    (b"\x85\x19\x03\x20",          "jffs2",       "fs",        "JFFS2 文件系统"),
    (b"\x45\x3d\xcd\x28",          "cramfs",      "fs",        "CramFS 只读文件系统"),
    (b"UBI#",                      "ubi",         "fs",        "UBI 卷（其上是 UBIFS）"),
    (b"070701",                    "cpio-newc",   "archive",   "cpio newc（ASCII 头）"),
    (b"070702",                    "cpio-crc",    "archive",   "cpio crc 格式"),
    (b"070707",                    "cpio-odc",    "archive",   "cpio odc（旧格式）"),
    (b"ustar",                     "tar",         "archive",   "tar 归档"),
    (b"HDR0",                      "trx",         "container", "Broadcom/Netgear TRX 镜像"),
    (b"\x27\x05\x19\x56",          "uimage",      "container", "U-Boot uImage"),
    (b"CSYS",                      "csys",        "container", "Cisco/部分厂商 CSYS 头"),
    (b"SEAMA",                     "seama",       "container", "SEAMA 镜像（NVRAM 头 + 载荷）"),
    (b"DLOB",                      "dlob",        "container", "DLOB 镜像"),
    (b"ANDROID!",                  "android-boot", "container", "Android boot image"),
    (b"\x3a\xff\x26\xed",          "ubifs",       "fs",        "UBIFS 超级块（少见于裸镜像）"),
    (b"FISQ",                      "fisq",        "container", "FISQ 头"),
    (b"\x00\x00\x00\x00hsqs",      "squashfs-pad", "fs",       "4 字节对齐填充后的 squashfs"),
]

# 容易被误判的短 magic，需要额外校验
_NEEDS_VALIDATION = {"lzma-alone", "compress-Z", "tar", "cpio-newc", "cpio-crc", "cpio-odc",
                     "ubifs", "squashfs-pad", "umage"}

MAGIC = {name: (mg, kind, desc) for mg, name, kind, desc in SIGNATURES}


# ---------------------------------------------------------------- 压缩体验证

def try_decompress(data, name):
    """对可疑压缩流做真实解压验证，返回 (ok, 解压后bytes)。只解前 16MB，避免爆内存。"""
    try:
        if name == "gzip":
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            return True, d.decompress(data[:16 << 20], 64 << 20)
        if name == "zlib":
            d = zlib.decompressobj(zlib.MAX_WBITS)
            return True, d.decompress(data[:16 << 20], 64 << 20)
        if name == "xz":
            import lzma
            d = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
            return True, d.decompress(data[:16 << 20], 64 << 20)
        if name == "lzma-alone":
            import lzma
            d = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
            return True, d.decompress(data[:16 << 20], 64 << 20)
        if name == "bzip2":
            import bz2
            d = bz2.BZ2Decompressor()
            return True, d.decompress(data[:16 << 20], 64 << 20)
        if name == "zstd":
            try:
                import zstandard as zstd
                d = zstd.ZstdDecompressor().decompressobj()
                return True, d.decompress(data[:16 << 20])
            except ImportError:
                from .utils import which, run
                if which("zstd"):
                    import os
                    import tempfile
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".zst") as tf:
                        tf.write(data)
                        p = tf.name
                    rc, out = run(["zstd", "-d", "-c", "-q", p])
                    try:
                        os.unlink(p)
                    except OSError:
                        pass
                    if rc == 0:
                        return True, out.encode("latin-1")
                return False, b""
        if name == "lz4":
            try:
                import lz4.frame as lz4f
                return True, lz4f.decompress(data[:16 << 20])
            except ImportError:
                return False, b""
    except Exception:  # noqa: BLE001  压缩流损坏/截断，视为不可解
        return False, b""
    return False, b""


# ---------------------------------------------------------------- 容器解析

def parse_trx(data, offset=0):
    """TRX: magic(4) len(4) crc32(4) flag_version(4) offsets[3](12) = 28 字节
    布局: [TRX头][loader][linux内核][rootfs]"""
    if data[offset:offset + 4] != b"HDR0":
        return None
    if len(data) < offset + 28:
        return {"error": "TRX 头不完整"}
    magic, total_len, crc, flag_ver = struct.unpack(">4sIII", data[offset:offset + 16])
    offs = struct.unpack(">III", data[offset + 16:offset + 28])
    version = flag_ver & 0xFFFF
    flags = flag_ver >> 16

    parts = []
    marks = [(o, n) for o, n in zip(offs, ("loader", "linux", "rootfs")) if o]
    for i, (o, name) in enumerate(marks):
        start = offset + o
        end = offset + (marks[i + 1][0] if i + 1 < len(marks) else total_len)
        if end > len(data):
            end = len(data)
        if start >= len(data):
            continue
        parts.append({
            "name": name,
            "offset": start,
            "size": max(0, end - start),
            "data_offset": 0,
        })
    actual_crc = zlib.crc32(data[offset + 12: offset + total_len]) & 0xFFFFFFFF
    return {
        "type": "trx",
        "version": version,
        "flags": flags,
        "declared_len": total_len,
        "actual_len": min(total_len, len(data) - offset),
        "crc_ok": actual_crc == crc,
        "partitions": parts,
    }


def parse_uimage(data, offset=0):
    """uImage: 64 字节头 + 载荷。magic 0x27051956（大端）"""
    if data[offset:offset + 4] != b"\x27\x05\x19\x56":
        return None
    if len(data) < offset + 64:
        return {"error": "uImage 头不完整"}
    (magic, hcrc, timestamp, size, load, ep, dcrc,
     os_, arch, typ, comp, name) = struct.unpack(">IIIIIIIBBBB32s", data[offset:offset + 64])
    OS = {5: "linux", 3: "freebsd", 9: "openbsd"}
    ARCH = {2: "arm", 3: "x86", 5: "mips", 22: "arm64", 26: "riscv"}
    COMP = {0: "none", 1: "gzip", 2: "bzip2", 3: "lzma", 4: "lzo", 5: "lz4", 6: "zstd"}
    return {
        "type": "uimage",
        "name": name.rstrip(b"\x00").decode("latin-1"),
        "os": OS.get(os_, str(os_)),
        "arch": ARCH.get(arch, str(arch)),
        "image_type": typ,
        "compression": COMP.get(comp, str(comp)),
        "payload_size": size,
        "load_addr": f"0x{load:08x}",
        "entry_point": f"0x{ep:08x}",
        "timestamp": timestamp,
        "header_crc_ok": None,
        "payload_offset": offset + 64,
    }


def parse_seama(data, offset=0):
    """SEAMA: magic(4) reserved(2) meta_size(2 BE) payload_size(4) ... meta 里含 NVRAM"""
    if data[offset:offset + 5] != b"SEAMA":
        return None
    if len(data) < offset + 12:
        return {"error": "SEAMA 头不完整"}
    meta_size = struct.unpack(">H", data[offset + 6:offset + 8])[0]
    payload_size = struct.unpack(">I", data[offset + 8:offset + 12])[0]
    return {
        "type": "seama",
        "meta_size": meta_size,
        "payload_size": payload_size,
        "payload_offset": offset + 12 + meta_size,
    }


# ---------------------------------------------------------------- 扫描

def scan_signatures(data, max_hits=40, deep=True):
    """扫描所有签名出现位置。deep=False 只看偏移 0。"""
    hits = []
    for mg, name, kind, desc in SIGNATURES:
        start = 0
        count = 0
        while count < max_hits:
            i = data.find(mg, start)
            if i < 0:
                break
            hit_offset = i
            # tar 的 'ustar' 位于归档头偏移 257 处，真实起点要回退
            if name == "tar":
                if i < 257:
                    start = i + 1
                    continue
                hit_offset = i - 257
            if name.startswith("squashfs") and not deep and i > 0:
                break
            hits.append({
                "offset": hit_offset,
                "name": name,
                "kind": kind,
                "desc": desc,
                "validated": None,
            })
            count += 1
            start = i + 1
            if not deep:
                break
    # 压缩流做真解压验证
    for h in hits:
        if h["kind"] == "compress":
            blob = data[h["offset"]:h["offset"] + (1 << 20)]
            okd, out = try_decompress(blob, h["name"])
            h["validated"] = bool(okd) and len(out) > 0
            if okd and out:
                h["decompressed_size"] = len(out)
                h["decompressed_magic"] = _peek_format(out)
    hits.sort(key=lambda x: x["offset"])
    return hits


def _peek_format(blob):
    for mg, name, kind, _ in SIGNATURES:
        if blob[:len(mg)] == mg:
            return f"{name}({kind})"
    if blob[:4] in (b"\x7fELF",):
        return "elf"
    return "unknown"


def identify(path, deep=True, verbose=False):
    """识别一个文件：大小、熵、签名、容器分区。返回 dict。"""
    from .utils import sha256_file
    with open(path, "rb") as f:
        data = f.read()

    res = {
        "path": path,
        "size": len(data),
        "size_human": human_size(len(data)),
        "sha256": sha256_file(path),
        "entropy": round(entropy(data), 3),
        "head_hex": data[:64].hex(),
        "signatures": scan_signatures(data, deep=deep),
        "containers": [],
        "encrypted_suspect": entropy(data) > 7.5,
    }

    # 容器解析（对每个命中点都试）
    for h in list(res["signatures"]):
        if h["name"] == "trx":
            c = parse_trx(data, h["offset"])
            if c:
                if verbose:
                    print(hexdump(data[h["offset"]:h["offset"] + 32], h["offset"]))
                res["containers"].append(c)
        elif h["name"] == "uimage":
            c = parse_uimage(data, h["offset"])
            if c:
                res["containers"].append(c)
        elif h["name"] == "seama":
            c = parse_seama(data, h["offset"])
            if c:
                res["containers"].append(c)

    # 常见组合判定
    names = [h["name"] for h in res["signatures"]]
    if "trx" in names:
        res["layout_guess"] = "TRX（Broadcom 系）: loader + linux + rootfs"
    elif "uimage" in names and any(n.startswith("squashfs") for n in names):
        res["layout_guess"] = "uImage 内核 + squashfs 根文件系统"
    elif any(n.startswith("squashfs") for n in names):
        res["layout_guess"] = "裸 squashfs（可能是整片 Flash 镜像的一部分）"
    elif "ubi" in names:
        res["layout_guess"] = "UBI 卷（其内为 UBIFS）"
    elif "cpio-newc" in names:
        res["layout_guess"] = "cpio（常见于 initramfs，外层多为 gzip）"
    elif "jffs2" in names:
        res["layout_guess"] = "JFFS2（旧式 SPI NOR 布局）"
    else:
        res["layout_guess"] = "未识别，需人工/binwalk"

    return res


def format_identify(res):
    """把 identify 结果格式化成可读文本"""
    lines = [
        f"文件    : {res['path']}",
        f"大小    : {res['size_human']} ({res['size']} bytes)",
        f"SHA256  : {res['sha256']}",
        f"整体熵  : {res['entropy']:.3f} / 8.000"
        + ("   ← 疑似加密/强压缩" if res["encrypted_suspect"] else ""),
        f"布局猜测: {res['layout_guess']}",
    ]
    if res["signatures"]:
        lines.append("\n签名命中:")
        for h in res["signatures"][:30]:
            extra = ""
            if h.get("validated") is True:
                extra = f"  [解压验证通过 → {h.get('decompressed_magic')}, {human_size(h.get('decompressed_size'))}]"
            elif h.get("validated") is False:
                extra = "  [解压验证失败：可能是误判或截断]"
            lines.append(f"  0x{h['offset']:08x}  {h['name']:<14} {h['kind']:<9} {h['desc']}{extra}")
    else:
        lines.append("\n签名命中: 无（可能整体加密或非标准格式）")

    for cont in res["containers"]:
        if cont.get("type") == "trx":
            lines.append(f"\nTRX 容器 @分区: version={cont['version']} len={cont['declared_len']} "
                         f"crc_ok={cont['crc_ok']}")
            for p in cont["partitions"]:
                lines.append(f"  {p['name']:<8} offset=0x{p['offset']:08x} size={human_size(p['size'])}")
        elif cont.get("type") == "uimage":
            lines.append(f"\nuImage: name={cont['name']} arch={cont['arch']} os={cont['os']} "
                         f"压缩={cont['compression']} 载荷={human_size(cont['payload_size'])}")
        elif cont.get("type") == "seama":
            lines.append(f"\nSEAMA: meta={cont['meta_size']} 载荷={human_size(cont['payload_size'])}")
    return "\n".join(lines)
