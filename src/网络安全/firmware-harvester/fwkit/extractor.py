# -*- coding: utf-8 -*-
"""递归解包器：压缩流 → 容器 → 文件系统

支持的格式与实现方式：

| 格式        | 实现                                        |
|-------------|---------------------------------------------|
| gzip/zlib   | 标准库 zlib                                 |
| xz/lzma     | 标准库 lzma（FORMAT_XZ / FORMAT_ALONE）      |
| bzip2       | 标准库 bz2                                  |
| zstd        | zstandard 模块 或 zstd 命令                  |
| lz4         | lz4.frame 模块 或 lz4 命令                   |
| Unix .Z     | uncompress/gzip -d 命令                      |
| tar         | 标准库 tarfile                              |
| cpio        | 自研解析器（newc/crc 格式，支持目录/链接/硬链接）|
| squashfs    | unsquashfs / sasquatch / 7z                  |
| jffs2       | jefferson / 7z                               |
| ubifs/ubi    | ubireader 或 自研 UBI 卷重组                 |
| ext2/3/4    | debugfs rdump / 7z                           |
| cramfs      | cramfsck -x / 7z                             |
| TRX         | 分区切分（自研）                              |
| uImage      | 头解析 + 载荷落盘（自研）                     |
| SEAMA       | meta/payload 切分（自研）                     |
"""

import os
import struct
import tarfile
import zlib

from .identifier import scan_signatures, parse_trx, parse_uimage, parse_seama, MAGIC, try_decompress
from .utils import (ensure_dir, hexdump, human_size, info, ok, run, safe_join,
                    safe_name, warn, err, which)

MAX_OUTPUT = 2 << 30      # 单次解包输出上限 2GB，防炸弹


# ---------------------------------------------------------------- cpio

def cpio_iter(data, offset=0):
    """迭代 cpio newc/crc 条目，yield (name, mode, filedata, inode, nlink)"""
    pos = offset
    total = 0
    while pos + 110 <= len(data):
        magic = data[pos:pos + 6]
        if magic not in (b"070701", b"070702"):
            break
        try:
            f = [int(data[pos + 6 + i * 8: pos + 14 + i * 8], 16) for i in range(13)]
        except ValueError:
            break
        (ino, mode, uid, gid, nlink, mtime, filesize, devmajor, devminor,
         rdevmajor, rdevminor, namesize, check) = f

        name_start = pos + 110
        if name_start + namesize > len(data) or namesize > 4096:
            break
        name = data[name_start:name_start + namesize - 1]
        p = (name_start + namesize + 3) & ~3
        filedata = data[p:p + filesize]
        pos = (p + filesize + 3) & ~3

        if name == b"TRAILER!!!":
            return
        total += filesize
        if total > MAX_OUTPUT:
            err("cpio 解包超过 2GB 上限，中止")
            return
        yield name, mode, filedata, ino, nlink


def cpio_extract(data, outdir, offset=0):
    """解压 cpio 到目录，返回文件数"""
    ensure_dir(outdir)
    count = 0
    hardlinks = {}
    for name_b, mode, filedata, ino, nlink in cpio_iter(data, offset):
        try:
            name = name_b.decode("utf-8", "replace").lstrip("/")
            if ".." in name.split("/"):
                continue
            target = safe_join(outdir, name)
        except (ValueError, UnicodeDecodeError):
            continue

        ftype = mode & 0o170000
        if ftype == 0o040000:                      # 目录
            ensure_dir(target)
            continue
        ensure_dir(os.path.dirname(target) or outdir)

        if ftype == 0o120000:                      # 符号链接
            link_to = filedata.decode("utf-8", "replace")
            try:
                if os.path.lexists(target):
                    os.unlink(target)
                os.symlink(link_to, target)
            except (OSError, NotImplementedError):
                with open(target + ".symlink.txt", "w", encoding="utf-8") as f:
                    f.write(link_to)
            count += 1
        elif ftype in (0o020000, 0o060000, 0o010000, 0o140000):
            try:                                   # 设备/管道/套接字：只记录
                with open(target + ".special.txt", "w", encoding="utf-8") as f:
                    f.write(f"mode={oct(mode)} rdev=({(mode >> 8) & 0xff}, {mode & 0xff}) "
                            f"size={len(filedata)}\nhex={filedata[:64].hex()}\n")
            except OSError:
                pass
            count += 1
        else:                                      # 普通文件
            if nlink > 1:
                if ino in hardlinks:
                    try:
                        if os.path.lexists(target):
                            os.unlink(target)
                        os.link(hardlinks[ino], target)
                    except OSError:
                        with open(target, "wb") as f:
                            f.write(filedata)
                    continue
                hardlinks[ino] = target
            try:
                with open(target, "wb") as f:
                    f.write(filedata)
                try:
                    os.chmod(target, (mode & 0o7777) | 0o600)
                except OSError:
                    pass
            except OSError as e:
                warn(f"写入失败 {target}: {e}")
                continue
            count += 1
    return count


# ---------------------------------------------------------------- UBI

def ubi_split(data, outdir):
    """不依赖 ubireader 的 UBI 卷重组。

    PEB 结构：EC头(64B, 'UBI#') → VID头(64B, 'UBI!') → 数据
    EC 头偏移 16 = vid_hdr_offset，偏移 20 = data_offset
    VID 头偏移 8 = vol_id，偏移 12 = lnum
    """
    starts = []
    i = data.find(b"UBI#")
    while i >= 0:
        starts.append(i)
        i = data.find(b"UBI#", i + 1)
    if len(starts) < 2:
        return []

    peb_size = starts[1] - starts[0]
    if peb_size < 512 or peb_size > (256 << 20):
        peb_size = 0x20000                     # 常见 128KB PEB
    ensure_dir(outdir)

    volumes = {}
    for s in starts:
        if s + 64 > len(data) or data[s:s + 4] != b"UBI#":
            continue
        try:
            vid_off, data_off = struct.unpack(">II", data[s + 16:s + 24])
        except struct.error:
            continue
        vid = s + vid_off
        if vid + 16 > len(data) or data[vid:vid + 4] != b"UBI!":
            continue
        vol_id, lnum = struct.unpack(">II", data[vid + 8:vid + 16])
        fstart = s + data_off
        fend = min(s + peb_size, len(data))
        if fstart >= fend:
            continue
        payload = data[fstart:fend]
        volumes.setdefault(vol_id, []).append((lnum, payload))

    out = []
    for vol_id, chunks in sorted(volumes.items()):
        chunks.sort(key=lambda x: x[0])
        blob = b"".join(c[1] for c in chunks).rstrip(b"\xff")
        p = safe_join(outdir, f"volume-{vol_id:03d}.ubifs")
        with open(p, "wb") as f:
            f.write(blob)
        out.append({"volume": vol_id, "blocks": len(chunks), "path": p, "size": len(blob)})
    return out


# ---------------------------------------------------------------- 主类

class Extractor:
    def __init__(self, outdir, max_depth=4, verbose=False, carve=True):
        self.outdir = os.path.abspath(outdir)
        self.max_depth = max_depth
        self.verbose = verbose
        self.carve = carve
        ensure_dir(self.outdir)
        self.results = []          # 每一步解包记录
        self.produced = []         # 全部产出文件（给 credscan 用）
        self.missing_tools = set()
        self._seen_inputs = set()  # 内容去重：同一 blob 不重复解包（TRX 分区会与整镜像重复）
        self._seen_outputs = set()  # 解压结果去重：同一份内容只落盘/递归一次

    # ---------- 工具探测

    def _tool(self, *names):
        for n in names:
            p = which(n)
            if p:
                return p
        self.missing_tools.update(names)
        return None

    # ---------- 入口

    def extract(self, path, label=None):
        label = label or os.path.splitext(os.path.basename(path))[0]
        root = safe_join(self.outdir, safe_name(label))
        ensure_dir(root)
        self._process_file(path, root, 0, label)
        return {
            "root": root,
            "results": self.results,
            "produced": self.produced,
            "missing_tools": sorted(self.missing_tools),
        }

    # ---------- 单文件处理

    def _process_file(self, path, out_root, depth, label):
        if depth > self.max_depth:
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            warn(f"读取失败 {path}: {e}")
            return
        if not data:
            return
        self.produced.append(path)

        # 内容去重：TRX 分区切出来的块与整镜像里同一段内容只处理一次
        import hashlib
        digest = hashlib.sha1(data).hexdigest()
        if digest in self._seen_inputs:
            return
        self._seen_inputs.add(digest)

        sigs = scan_signatures(data, max_hits=6, deep=True)
        if not sigs:
            return

        handled = False

        # ---------- 1. 压缩流（优先偏移 0）
        for h in sigs:
            if h["kind"] != "compress":
                continue
            blob = data[h["offset"]:]
            okd, out = try_decompress(blob, h["name"])
            if not okd or not out:
                continue
            import hashlib as _h
            out_digest = _h.sha1(out).hexdigest()
            if out_digest in self._seen_outputs:
                handled = True
                if self.verbose:
                    info(f"跳过重复解压结果（{h['name']} @0x{h['offset']:x}）")
                continue
            self._seen_outputs.add(out_digest)
            dest = safe_join(out_root, f"{safe_name(h['name'])}-{h['offset']:08x}.bin")
            with open(dest, "wb") as f:
                f.write(out)
            self.results.append({"stage": "decompress", "input": path, "format": h["name"],
                                 "offset": h["offset"], "output": dest, "size": len(out),
                                 "tool": "builtin"})
            if self.verbose:
                info(f"解压 {h['name']} @0x{h['offset']:x} → {human_size(len(out))}")
            self._process_file(dest, self._sub_root(out_root, dest), depth + 1,
                               os.path.basename(dest))
            handled = True
            if h["offset"] == 0:
                break

        # ---------- 2. 容器
        for h in sigs:
            if h["kind"] != "container":
                continue
            if h["name"] == "trx":
                cont = parse_trx(data, h["offset"])
                if not cont or "partitions" not in cont:
                    continue
                for p in cont["partitions"]:
                    dest = safe_join(out_root, f"trx-{p['name']}.bin")
                    with open(dest, "wb") as f:
                        f.write(data[p["offset"]:p["offset"] + p["size"]])
                    self.results.append({"stage": "container-split", "input": path,
                                         "format": f"trx:{p['name']}", "offset": p["offset"],
                                         "output": dest, "size": p["size"], "tool": "builtin"})
                    self._process_file(dest, self._sub_root(out_root, dest), depth + 1,
                                       f"trx-{p['name']}")
                handled = True
            elif h["name"] == "uimage":
                cont = parse_uimage(data, h["offset"])
                if not cont:
                    continue
                off = cont["payload_offset"]
                size = cont["payload_size"] or (len(data) - off)
                dest = safe_join(out_root, f"uimage-{safe_name(cont['name'] or 'payload')}.bin")
                with open(dest, "wb") as f:
                    f.write(data[off:off + size])
                self.results.append({"stage": "container-split", "input": path,
                                     "format": f"uimage({cont['compression']})", "offset": off,
                                     "output": dest, "size": size, "tool": "builtin"})
                self._process_file(dest, self._sub_root(out_root, dest), depth + 1,
                               os.path.basename(dest))
                handled = True
            elif h["name"] == "seama":
                cont = parse_seama(data, h["offset"])
                if not cont:
                    continue
                off = cont["payload_offset"]
                dest = safe_join(out_root, "seama-payload.bin")
                with open(dest, "wb") as f:
                    f.write(data[off:off + cont["payload_size"]])
                self.results.append({"stage": "container-split", "input": path,
                                     "format": "seama", "offset": off, "output": dest,
                                     "size": cont["payload_size"], "tool": "builtin"})
                self._process_file(dest, self._sub_root(out_root, dest), depth + 1,
                                   "seama-payload")
                handled = True

        # ---------- 3. 文件系统
        fs_done = False
        for h in sigs:
            if fs_done:
                break
            if h["kind"] not in ("fs", "archive"):
                continue
            fsdir = safe_join(out_root, f"{safe_name(h['name'])}-{h['offset']:08x}_root")
            n, tool = self._extract_fs(data, h, fsdir)
            if n > 0:
                self.results.append({"stage": "fs-extract", "input": path, "format": h["name"],
                                     "offset": h["offset"], "output": fsdir, "entries": n,
                                     "tool": tool})
                handled = True
                fs_done = True
                for dirpath, _dirs, files in os.walk(fsdir):
                    for fn in files:
                        self.produced.append(os.path.join(dirpath, fn))
            elif tool is None:
                warn(f"{h['name']} @0x{h['offset']:x} 需要外部工具（未安装），已跳过")

        # ---------- 4. 兜底：偏移 > 0 的未知块，切出来再看
        if not handled and self.carve and depth < self.max_depth:
            for h in sigs:
                if h["offset"] == 0:
                    continue
                dest = safe_join(out_root, f"carved-{h['offset']:08x}-{safe_name(h['name'])}.bin")
                with open(dest, "wb") as f:
                    f.write(data[h["offset"]:])
                self.results.append({"stage": "carve", "input": path,
                                     "format": h["name"], "offset": h["offset"],
                                     "output": dest, "size": len(data) - h["offset"],
                                     "tool": "builtin"})
                self._process_file(dest, self._sub_root(out_root, dest), depth + 1,
                               os.path.basename(dest))
                break

    # ---------- 各文件系统

    def _extract_fs(self, data, hit, outdir, ):
        """返回 (提取到的条目数, 使用的工具)。条目数 0 表示失败。"""
        name, off = hit["name"], hit["offset"]
        blob = data[off:]

        if name in ("cpio-newc", "cpio-crc", "cpio-odc"):
            ensure_dir(outdir)
            try:
                n = cpio_extract(data, outdir, off)
                return n, "builtin"
            except Exception as e:  # noqa: BLE001
                warn(f"cpio 解析失败: {e}")
                return 0, "builtin"

        if name == "tar":
            ensure_dir(outdir)
            import io
            try:
                with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as tf:
                    n = 0
                    for m in tf.getmembers():
                        try:
                            tf.extract(m, outdir, filter="data")
                            n += 1
                        except TypeError:            # Python < 3.12 无 filter 参数
                            tf.extract(m, outdir)
                            n += 1
                        except (OSError, ValueError):
                            continue
                    return n, "builtin"
            except (tarfile.TarError, OSError) as e:
                warn(f"tar 解析失败: {e}")
                return 0, "builtin"

        if name.startswith("squashfs"):
            ensure_dir(outdir)
            u = self._tool("unsquashfs", "sasquatch")
            if u:
                base = os.path.basename(u)
                if base == "unsquashfs":
                    cmd = [u, "-d", outdir, "-f", "-no-progress", "-no-xattrs"]
                else:
                    cmd = [u, "-d", outdir, "-f"]
                rc, out = run(cmd + [self._write_tmp(blob)], timeout=1800)
                n = self._count(outdir)
                return (n, base) if n else (0, base)
            z = self._tool("7z", "7zz")
            if z:
                rc, out = run([z, "x", "-y", f"-o{outdir}", self._write_tmp(blob)], timeout=1800)
                n = self._count(outdir)
                return (n, "7z") if n else (0, "7z")
            return 0, None

        if name == "jffs2":
            ensure_dir(outdir)
            j = self._tool("jefferson")
            if j:
                rc, out = run([j, "-d", outdir, self._write_tmp(blob)])
                n = self._count(outdir)
                return (n, "jefferson") if n else (0, "jefferson")
            return 0, None

        if name == "cramfs":
            ensure_dir(outdir)
            t = self._tool("cramfsck")
            if t:
                rc, out = run([t, "-x", outdir, self._write_tmp(blob)])
                n = self._count(outdir)
                return (n, "cramfsck") if n else (0, "cramfsck")
            return 0, None

        if name in ("ubi", "ubifs"):
            ensure_dir(outdir)
            u = self._tool("ubireader_extract_files", "ubireader_extract_images")
            if u:
                rc, out = run([u, "-o", outdir, self._write_tmp(blob)], timeout=1800)
                n = self._count(outdir)
                return (n, os.path.basename(u)) if n else (0, os.path.basename(u))
            vols = ubi_split(blob, outdir)
            if vols:
                info(f"UBI 手工重组出 {len(vols)} 个卷（未装 ubireader，卷内 UBIFS 需再处理）")
                return len(vols), "builtin-ubi"
            return 0, None

        if name == "ubifs":
            ensure_dir(outdir)
            u = self._tool("ubireader_extract_files")
            if u:
                rc, out = run([u, "-o", outdir, self._write_tmp(blob)])
                n = self._count(outdir)
                return (n, "ubireader") if n else (0, "ubireader")
            return 0, None

        return 0, None

    # ---------- 辅助

    def _sub_root(self, parent, dest):
        """为下一层解包分配独立目录，避免不同分区的同名文件互相覆盖"""
        d = safe_join(parent, os.path.splitext(os.path.basename(dest))[0])
        ensure_dir(d)
        return d

    def _write_tmp(self, blob):
        """外部工具需要文件路径，落一个临时文件到输出目录下"""
        ensure_dir(os.path.join(self.outdir, "_tmp"))
        p = os.path.join(self.outdir, "_tmp", f"blob-{abs(hash(blob[:4096])) & 0xFFFFFFFF:08x}.bin")
        if not os.path.exists(p):
            with open(p, "wb") as f:
                f.write(blob)
        return p

    @staticmethod
    def _count(outdir):
        n = 0
        for _dp, _dn, files in os.walk(outdir):
            n += len(files)
        return n
