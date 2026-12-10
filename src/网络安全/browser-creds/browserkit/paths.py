"""
paths.py —— 浏览器用户数据目录定位

跨平台定位 Chromium 系与 Firefox 系的用户数据目录与 Profile。
支持自定义路径（便携版 / 绿色版 / 非默认安装位置）。
"""

from __future__ import annotations

import glob
import os
import sys
from dataclasses import dataclass, field
from typing import List, Optional


def _home() -> str:
    return os.path.expanduser("~")


def _appdata() -> Optional[str]:
    if sys.platform == "win32":
        return os.environ.get("LOCALAPPDATA") or os.path.join(_home(), "AppData", "Local")
    if sys.platform == "darwin":
        return os.path.join(_home(), "Library", "Application Support")
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(_home(), ".config")


def _roaming() -> Optional[str]:
    if sys.platform == "win32":
        return os.environ.get("APPDATA") or os.path.join(_home(), "AppData", "Roaming")
    return None


@dataclass
class Browser:
    """单个浏览器的定位信息。"""
    name: str
    family: str                 # "chromium" | "firefox"
    user_data_dir: str          # User Data 根目录（Chromium）或 profile 根（Firefox）
    default_profile: str = "Default"
    executable_hint: str = ""

    def __repr__(self):
        return f"<Browser {self.name} ({self.family}) @ {self.user_data_dir}>"


# ---------------------------------------------------------------------------
# Chromium 系：<root>/<Profile>/Login Data、Cookies、Local State
# Firefox 系：<root>/<profile>.default-release/logins.json、key4.db、cookies.sqlite
# ---------------------------------------------------------------------------

def _chromium_browsers() -> List[Browser]:
    appdata = _appdata()
    out: List[Browser] = []

    win_specs = [
        ("Chrome", "Google\\Chrome"),
        ("Edge", "Microsoft\\Edge"),
        ("Brave", "BraveSoftware\\Brave-Browser"),
        ("Chromium", "Chromium"),
        ("Opera", "Opera Software\\Opera Stable"),
        ("Vivaldi", "Vivaldi"),
        ("360Chrome", "360Chrome\\Chrome"),
        ("QQBrowser", "Tencent\\QQBrowser"),
    ]
    linux_specs = [
        ("Chrome", "google-chrome"),
        ("Chromium", "chromium"),
        ("Brave", "BraveSoftware/Brave-Browser"),
        ("Edge", "microsoft-edge"),
        ("Vivaldi", "vivaldi"),
        ("Opera", "opera"),
    ]
    mac_specs = [
        ("Chrome", "Google/Chrome"),
        ("Edge", "Microsoft Edge"),
        ("Brave", "BraveSoftware/Brave-Browser"),
        ("Chromium", "Chromium"),
        ("Opera", "com.operasoftware.Opera"),
        ("Vivaldi", "Vivaldi"),
    ]

    if sys.platform == "win32":
        specs = win_specs
        base = os.environ.get("LOCALAPPDATA") or os.path.join(_home(), "AppData", "Local")
    elif sys.platform == "darwin":
        specs = mac_specs
        base = os.path.join(_home(), "Library", "Application Support")
    else:
        specs = linux_specs
        base = _appdata()

    for name, rel in specs:
        d = os.path.join(base, rel, "User Data")
        # 部分 Linux 发行版不带 User Data 后缀
        if not os.path.isdir(d):
            d2 = os.path.join(base, rel)
            if os.path.isdir(d2) and os.path.exists(os.path.join(d2, "Local State")):
                d = d2
        if os.path.isdir(d):
            out.append(Browser(name=name, family="chromium", user_data_dir=d))
    return out


def _firefox_browsers() -> List[Browser]:
    out: List[Browser] = []
    if sys.platform == "win32":
        base = _roaming() or ""
        roots = [os.path.join(base, "Mozilla", "Firefox")]
    elif sys.platform == "darwin":
        roots = [os.path.join(_home(), "Library", "Application Support", "Firefox")]
    else:
        roots = [os.path.join(_home(), ".mozilla", "firefox"),
                 os.path.join(_home(), "snap", "firefox", "common", ".mozilla", "firefox")]

    for root in roots:
        if not os.path.isdir(root):
            continue
        # profiles.ini 里列出 Profile 目录
        profiles_ini = os.path.join(root, "profiles.ini")
        if os.path.exists(profiles_ini):
            try:
                for line in open(profiles_ini, encoding="utf-8", errors="replace"):
                    line = line.strip()
                    if line.startswith("Path="):
                        rel = line.split("=", 1)[1]
                        prof_dir = os.path.join(root, rel)
                        if os.path.isdir(prof_dir):
                            out.append(Browser(name="Firefox", family="firefox",
                                              user_data_dir=prof_dir))
            except OSError:
                pass
        # 兜底：直接 glob *.default*
        for prof_dir in glob.glob(os.path.join(root, "*.default*")) + \
                        glob.glob(os.path.join(root, "*.default-release*")):
            if os.path.isdir(prof_dir) and prof_dir not in [b.user_data_dir for b in out]:
                out.append(Browser(name="Firefox", family="firefox", user_data_dir=prof_dir))
    return out


def locate_browsers(extra_paths: Optional[List[str]] = None,
                    include_firefox: bool = True) -> List[Browser]:
    """定位本机所有浏览器。extra_paths 可指定额外的 User Data 根目录。"""
    browsers: List[Browser] = _chromium_browsers()
    if include_firefox:
        browsers += _firefox_browsers()

    if extra_paths:
        for p in extra_paths:
            p = os.path.abspath(os.path.expanduser(p))
            if not os.path.isdir(p):
                continue
            # 若直接是 User Data（含 Local State）则视为 chromium
            if os.path.exists(os.path.join(p, "Local State")):
                browsers.append(Browser(name=os.path.basename(p), family="chromium",
                                        user_data_dir=p))
            elif os.path.exists(os.path.join(p, "logins.json")):
                browsers.append(Browser(name=os.path.basename(p), family="firefox",
                                        user_data_dir=p))
    return browsers


def locate_profiles(browser: Browser) -> List[str]:
    """返回该浏览器下所有 Profile 目录（Chromium 含 Default / Profile N；Firefox 即自身）。"""
    if browser.family == "firefox":
        return [browser.user_data_dir]

    profiles: List[str] = []
    # 默认 Profile
    default = os.path.join(browser.user_data_dir, browser.default_profile)
    if os.path.isdir(default):
        profiles.append(default)
    # Profile N
    for d in sorted(glob.glob(os.path.join(browser.user_data_dir, "Profile *"))):
        profiles.append(d)
    # 老版本 Chromium 直接把数据放 User Data 根（无子目录）
    root_login = os.path.join(browser.user_data_dir, "Login Data")
    if os.path.exists(root_login):
        profiles.append(browser.user_data_dir)
    return profiles
