# -*- coding: utf-8 -*-
"""抓取阶段：从厂商下载页/支持页找固件链接并下载

只依赖标准库即可工作；装了 requests / beautifulsoup4 会自动使用（更好的编码与解析）。
"""

import gzip
import io
import os
import re
import ssl
import time
import zlib
from urllib.parse import unquote, urljoin, urlparse

from .utils import (ensure_dir, err, human_size, info, ok, run, sha256_file,
                    warn, which)

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False

DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")

FIRMWARE_EXTS = (
    ".bin", ".img", ".trx", ".chk", ".fw", ".rom", ".rrom", ".w", ".upgrade",
    ".pkg", ".web", ".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2",
    ".xz", ".ipk", ".ubi", ".itb", ".squashfs", ".rootfs", ".tz", ".lzma",
    ".ubi", ".nb0", ".dlf", ".hex", ".elf", ".oem",
)

# 页面里值得继续爬的链接（找"支持/下载/固件"入口）
FOLLOW_HINTS = (
    "download", "firmware", "support", "driver", "software", "resource",
    "固件", "下载", "支持", "服务支持", "资料", "升级",
)

MAX_PAGE_BYTES = 8 << 20


class Fetcher:
    def __init__(self, outdir="downloads", timeout=30, insecure=False,
                 verbose=False, delay=0.6, ua=DEFAULT_UA):
        self.outdir = os.path.abspath(outdir)
        ensure_dir(self.outdir)
        self.timeout = timeout
        self.insecure = insecure
        self.verbose = verbose
        self.delay = delay
        self.ua = ua
        self.session = None
        if HAS_REQUESTS:
            self.session = requests.Session()
            self.session.headers.update({"User-Agent": ua, "Accept": "*/*"})
            if insecure:
                self.session.verify = False
                import urllib3
                urllib3.disable_warnings()

    # ---------- 底层抓取

    def fetch_bytes(self, url):
        """返回 (bytes, final_url, status)。失败抛 RuntimeError。"""
        if self.verbose:
            info(f"GET {url}")

        # 本地文件（离线复现/演示：file:///... 或直接 Windows 路径）
        if url.startswith("file://"):
            from urllib.request import url2pathname
            path = url2pathname(urlparse(url).path)
            with open(path, "rb") as f:
                return f.read(), url, 200

        if self.session:
            r = self.session.get(url, timeout=self.timeout, allow_redirects=True, stream=False)
            if r.status_code >= 400:
                raise RuntimeError(f"HTTP {r.status_code} {url}")
            return r.content, r.url, r.status_code

        import urllib.request
        ctx = ssl.create_default_context()
        if self.insecure:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=self.timeout, context=ctx) as resp:
            raw = resp.read(MAX_PAGE_BYTES)
            enc = (resp.headers.get("Content-Encoding") or "").lower()
            if enc == "gzip":
                raw = gzip.decompress(raw)
            elif enc == "deflate":
                raw = zlib.decompress(raw)
            return raw, resp.geturl(), resp.status

    def fetch_text(self, url):
        raw, final, _ = self.fetch_bytes(url)
        for enc in ("utf-8", "gb18030", "gbk", "big5", "latin-1"):
            try:
                return raw.decode(enc), final
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", "replace"), final

    # ---------- 解析

    def extract_links(self, html, base):
        """返回 [(url, text)]，同时处理相对路径与页面内绝对 URL"""
        links = []
        if HAS_BS4:
            soup = BeautifulSoup(html, "html.parser")
            for a in soup.find_all("a", href=True):
                links.append((urljoin(base, a["href"]), (a.get_text() or "").strip()))
        for m in re.finditer(r"""href\s*=\s*["']([^"']+)["']""", html, re.I):
            links.append((urljoin(base, m.group(1)), ""))
        for m in re.finditer(r"""action\s*=\s*["']([^"']+)["']""", html, re.I):
            links.append((urljoin(base, m.group(1)), ""))
        # JS 里拼出来的直链（很多厂商下载页是动态渲染）
        for m in re.finditer(
                r"""["'](https?://[^"'\s]+?\.(?:bin|img|trx|chk|fw|zip|rar|7z|gz|tar|pkg))["']""",
                html, re.I):
            links.append((m.group(1), ""))
        # data-* 属性里的直链
        for m in re.finditer(r"""data-[a-z-]*(?:url|href|src)\s*=\s*["']([^"']+)["']""", html, re.I):
            links.append((urljoin(base, m.group(1)), ""))

        seen, out = set(), []
        for u, t in links:
            u = u.strip()
            if not u or u.startswith(("javascript:", "mailto:", "tel:", "#")):
                continue
            u = u.split("#")[0]
            if u in seen:
                continue
            seen.add(u)
            out.append((u, t))
        return out

    @staticmethod
    def looks_firmware(url, keyword=None):
        path = unquote(urlparse(url).path).lower()
        if not path.endswith(FIRMWARE_EXTS):
            # 有些直链带查询参数，检查 ? 前部分
            return False
        if keyword and not re.search(keyword, url, re.I):
            return False
        return True

    # ---------- 主流程

    def crawl(self, start_url=None, html_file=None, keyword=None,
              max_pages=12, max_files=8, same_host=True, dry_run=False):
        """从起始页出发，收集固件直链并下载。

        返回 {pages, candidates, downloaded, skipped, errors}
        """
        result = {"pages": [], "candidates": [], "downloaded": [], "skipped": [],
                  "errors": []}

        queue = []
        if html_file:
            with open(html_file, "r", encoding="utf-8", errors="replace") as f:
                html = f.read()
            base = "file:///" + os.path.abspath(html_file).replace("\\", "/")
            result["pages"].append(base)
            links = self.extract_links(html, base)
        elif start_url:
            try:
                html, final = self.fetch_text(start_url)
            except Exception as e:  # noqa: BLE001
                result["errors"].append(f"{start_url}: {e}")
                return result
            result["pages"].append(final)
            links = self.extract_links(html, final)
            queue = [u for u, t in links
                     if any(h in (u + t).lower() for h in FOLLOW_HINTS)
                     and not self.looks_firmware(u, keyword)][:max_pages * 2]
        else:
            raise ValueError("需要 start_url 或 html_file")

        candidates = [(u, t) for u, t in links if self.looks_firmware(u, keyword)]
        host = urlparse(result["pages"][0]).netloc

        # 同站跟随（下载页常常分页/分类）
        pages_done = 1
        while queue and pages_done < max_pages:
            u = queue.pop(0)
            if same_host and urlparse(u).netloc and urlparse(u).netloc != host:
                continue
            try:
                html, final = self.fetch_text(u)
            except Exception as e:  # noqa: BLE001
                result["errors"].append(f"{u}: {e}")
                continue
            pages_done += 1
            result["pages"].append(final)
            if self.verbose:
                info(f"页面 {pages_done}: {final}")
            for lu, lt in self.extract_links(html, final):
                if self.looks_firmware(lu, keyword):
                    candidates.append((lu, lt))
                elif any(h in (lu + lt).lower() for h in FOLLOW_HINTS) and len(queue) < 60:
                    queue.append(lu)
            time.sleep(self.delay)

        # 去重
        seen, uniq = set(), []
        for u, t in candidates:
            if u in seen:
                continue
            seen.add(u)
            uniq.append((u, t))
        result["candidates"] = [{"url": u, "text": t} for u, t in uniq]

        if not uniq:
            warn("未在页面中找到固件直链。可能原因：页面由 JS 渲染、需要登录、链接在 POST 表单里。")
            warn("建议：浏览器手动下载后，用 `fwkit all --file <镜像>` 继续流程。")
            return result

        info(f"找到 {len(uniq)} 个候选，下载前 {max_files} 个")
        for u, t in uniq[:max_files]:
            name = os.path.basename(unquote(urlparse(u).path)) or f"firmware-{len(result['downloaded'])}.bin"
            dest = os.path.join(self.outdir, name)
            if os.path.exists(dest) and os.path.getsize(dest) > 0:
                ok(f"已存在，跳过: {name}")
                result["skipped"].append({"url": u, "path": dest, "reason": "exists"})
                continue
            if dry_run:
                info(f"[dry-run] {u} → {name}")
                result["skipped"].append({"url": u, "path": dest, "reason": "dry-run"})
                continue
            try:
                rec = self.download(u, dest)
                result["downloaded"].append(rec)
            except Exception as e:  # noqa: BLE001
                err(f"下载失败 {name}: {e}")
                result["errors"].append(f"{u}: {e}")
            time.sleep(self.delay)

        return result

    def download(self, url, dest=None, retries=3):
        name = os.path.basename(unquote(urlparse(url).path)) or "firmware.bin"
        dest = dest or os.path.join(self.outdir, name)
        ensure_dir(os.path.dirname(dest))
        part = dest + ".part"

        last_err = None
        for attempt in range(1, retries + 1):
            try:
                data, final, status = self.fetch_bytes(url)
                with open(part, "wb") as f:
                    f.write(data)
                os.replace(part, dest)
                rec = {
                    "url": url,
                    "final_url": final,
                    "path": os.path.abspath(dest),
                    "size": os.path.getsize(dest),
                    "sha256": sha256_file(dest),
                    "attempt": attempt,
                }
                ok(f"{name}  {human_size(rec['size'])}  {rec['sha256'][:16]}…")
                return rec
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < retries:
                    warn(f"第 {attempt} 次失败（{e}），{attempt * 2}s 后重试")
                    time.sleep(attempt * 2)
        raise RuntimeError(f"下载失败 {url}: {last_err}")
