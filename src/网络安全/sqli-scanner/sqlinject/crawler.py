"""crawler.py - 站点表单与参数爬取

从种子 URL 递归爬取页面，提取：
  - <form> 表单（action、method、input 字段名）
  - 链接中的 GET 参数（?a=1&b=2）
  - JavaScript 内嵌的 URL
"""
from __future__ import annotations

import re
import urllib.parse
from typing import List, Dict, Optional, Set
from html.parser import HTMLParser


class FormParser(HTMLParser):
    """提取表单与其 input 字段。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms: List[Dict] = []
        self._cur_form: Optional[Dict] = None
        self._cur_input: Optional[Dict] = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag.lower() == "form":
            self._cur_form = {
                "action": a.get("action", ""),
                "method": a.get("method", "GET").upper(),
                "inputs": [],
            }
            self.forms.append(self._cur_form)
        elif tag.lower() == "input" and self._cur_form is not None:
            self._cur_input = {
                "name": a.get("name"),
                "type": a.get("type", "text"),
                "value": a.get("value", ""),
            }
            self._cur_form["inputs"].append(self._cur_input)
        elif tag.lower() == "textarea" and self._cur_form is not None:
            self._cur_input = {"name": a.get("name"), "type": "textarea", "value": ""}
            self._cur_form["inputs"].append(self._cur_input)
        elif tag.lower() == "select" and self._cur_form is not None:
            self._cur_input = {"name": a.get("name"), "type": "select", "value": ""}
            self._cur_form["inputs"].append(self._cur_input)

    def handle_data(self, data):
        # textarea 默认值
        if self._cur_input and self._cur_input.get("type") == "textarea":
            self._cur_input["value"] += data


LINK_RE = re.compile(r'href=["\']([^"\']+)["\']', re.IGNORECASE)
JS_URL_RE = re.compile(r'https?://[^\s"\'<>]+', re.IGNORECASE)
SCRIPT_SRC_RE = re.compile(r'src=["\']([^"\']+)["\']', re.IGNORECASE)


def extract_links(html: str, base_url: str) -> Set[str]:
    """从 HTML 提取绝对链接。"""
    links: Set[str] = set()
    for m in LINK_RE.finditer(html):
        links.add(urllib.parse.urljoin(base_url, m.group(1)))
    for m in SCRIPT_SRC_RE.finditer(html):
        links.add(urllib.parse.urljoin(base_url, m.group(1)))
    return links


def extract_get_params(url: str) -> List[Dict]:
    """从 URL 提取 GET 参数列表。"""
    parsed = urllib.parse.urlparse(url)
    params: List[Dict] = []
    for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
        params.append({"name": k, "value": v})
    return params


def parse_forms(html: str, base_url: str) -> List[Dict]:
    """解析 HTML 中的所有表单，返回带完整 action 的表单列表。"""
    p = FormParser()
    p.feed(html)
    for f in p.forms:
        f["action"] = urllib.parse.urljoin(base_url, f["action"]) or base_url
    return p.forms


class Target:
    """一个待检测的注入目标。"""

    def __init__(self, url: str, method: str, param: str, value: str = "",
                 form: Optional[Dict] = None, other_params: Optional[Dict] = None):
        self.url = url
        self.method = method
        self.param = param
        self.value = value
        self.form = form or {}
        self.other_params = other_params or {}

    def to_dict(self) -> Dict:
        return {
            "url": self.url,
            "method": self.method,
            "param": self.param,
            "value": self.value,
            "other_params": self.other_params,
        }

    def __repr__(self):
        return f"<Target {self.method} {self.url} param={self.param}>"


def _fetch(url: str, headers: Dict, timeout: int) -> Optional[str]:
    """抓取单个页面，返回 HTML 或 None。"""
    import urllib.request
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return None


def crawl(
    seed_url: str,
    max_pages: int = 50,
    same_domain: bool = True,
    timeout: int = 10,
    headers: Optional[Dict] = None,
    threads: int = 10,
) -> List[Target]:
    """多线程爬取站点，返回所有可注入目标（表单参数 + GET 参数）。

    采用工作队列模型：多个线程并发抓取页面，主线程维护访问集合与目标列表。
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor

    headers = headers or {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0 Safari/537.36",
    }

    seed_host = urllib.parse.urlparse(seed_url).netloc

    visited: Set[str] = set()
    queue: List[str] = [seed_url]
    targets: List[Target] = []
    lock = threading.Lock()

    def process(url: str) -> None:
        """抓取并解析单个页面，向队列追加新链接、向 targets 追加目标。"""
        html = _fetch(url, headers, timeout)
        if html is None:
            return

        new_links = []
        new_targets = []

        # 1. 提取链接
        for link in extract_links(html, url):
            new_links.append(link)

        # 2. GET 参数目标
        get_params = extract_get_params(url)
        for p in get_params:
            other = {q["name"]: q["value"] for q in get_params if q["name"] != p["name"]}
            new_targets.append(Target(url, "GET", p["name"], p["value"], other_params=other))

        # 3. 表单参数目标
        for f in parse_forms(html, url):
            for inp in f["inputs"]:
                if not inp.get("name"):
                    continue
                other = {i["name"]: i.get("value", "") for i in f["inputs"] if i["name"] != inp["name"]}
                new_targets.append(Target(f["action"], f["method"], inp["name"],
                                          inp.get("value", ""), form=f, other_params=other))

        with lock:
            for link in new_links:
                if link not in visited and len(visited) < max_pages and link not in queue:
                    queue.append(link)
            targets.extend(new_targets)

    while queue and len(visited) < max_pages:
        # 取一批 URL 交给线程池处理
        batch = []
        with lock:
            while queue and len(batch) < threads and len(visited) + len(batch) < max_pages:
                url = queue.pop(0)
                if url in visited:
                    continue
                if same_domain and urllib.parse.urlparse(url).netloc != seed_host:
                    continue
                visited.add(url)
                batch.append(url)

        if not batch:
            break

        with ThreadPoolExecutor(max_workers=len(batch)) as pool:
            list(pool.map(process, batch))

    return targets
