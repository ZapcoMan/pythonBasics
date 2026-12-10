# browserkit —— 浏览器凭据 / Cookie 批量导出工具包

从 Chromium 系（Chrome / Edge / Brave / Chromium / Opera 等）与 Firefox 中，
批量导出已保存的登录密码与 Cookie，处理加密数据、绕开运行中浏览器的文件锁，
输出为可直接使用的格式。

> **用途声明**：仅供授权场景使用——本机取证、自用迁移、企业凭据审计、红队演练。
> 解密依赖当前登录用户的 DPAPI/NSS 上下文，天然限定在"你自己的机器/你自己的账号"边界内。
> 对他人浏览器数据未经授权导出属违法。

---

## 功能

| 模块 | 文件 | 能力 |
|---|---|---|
| 浏览器定位 | `browserkit/paths.py` | 跨平台定位 Chromium/Firefox 的 User Data 与所有 Profile |
| 文件锁绕开 | `browserkit/sqlite_reader.py` | 复制被锁 SQLite + WAL 快照，只读打开 |
| Chromium 解密 | `browserkit/chromium_crypto.py` | DPAPI / v10 / v11 / v20 / v24 AES-GCM 全格式解密 |
| Firefox 解密 | `browserkit/firefox.py` | NSS key4.db 3DES 密钥派生 + logins.json 解密 |
| 提取器 | `browserkit/extractors.py` | Login Data / Cookies / logins.json / cookies.sqlite |
| 输出格式 | `browserkit/formatters.py` | CSV / JSON / Netscape cookies.txt / SQLite |

## 安装

```bash
pip install cryptography        # 必装（Windows 也可只用 ctypes，但 Linux/macOS 必需）
```

## 快速开始

```bash
cd src/网络安全/browser-creds

# 1. 枚举本机所有浏览器与 Profile（只读，不解密）
python run.py list

# 2. 导出所有浏览器所有 Profile（登录 + Cookie，CSV/JSON/SQLite/Netscape 全格式）
python run.py dump -o out/

# 3. 只导出 Chrome 的 Default Profile 的 Cookie
python run.py dump -b Chrome -p Default --cookies-only -o out/

# 4. 只导出某域名的 Cookie，输出 netscape 格式（供 curl 直接用）
python run.py dump -b Chrome --host .example.com --netscape -o out/
```

## 输出格式说明

| 格式 | 文件 | 用途 |
|---|---|---|
| CSV | `logins.csv` / `cookies.csv` | 表格查看、Excel 打开（UTF-8-BOM） |
| JSON | `logins.json` / `cookies.json` | 脚本二次处理 |
| Netscape | `cookies.txt` | `curl -b cookies.txt` / `wget --load-cookies` |
| SQLite | `cookies.db` | Chromium 兼容的 cookies 表，可替换回浏览器 |

## 三个核心问题的解法

### 1. 加密登录数据怎么解

**Chromium**（密码 v10/v20、Cookie v10/v24）统一走 AES-256-GCM，密钥在 `Local State` 的
`os_crypt.encrypted_key` 里，按平台分层取出：

```
Windows:  base64 解码 → 去掉 "DPAPI" 5 字节前缀 → CryptUnprotectData（ctypes，无需依赖）
Linux:    "v11" → PBKDF2(saltysalt, iter=1) 解出；"v10" → 口令 'peanuts' 派生
macOS:    Keychain "Chrome Safe Storage" → PBKDF2 1003 次
```

拿到 AES key 后：`v10/v20 + nonce(12) + ciphertext + tag(16)` → AES-256-GCM 解密。
无前缀的旧版密码 blob 直接用 DPAPI 解。

**Firefox**：密钥链是 `key4.db`（NSS）里的 3DES 加密条目。无主密码时流程：
`空口令 + global salt → PBKDF2 → 3DES key → 解 a11 → 得 entry salt → 再派生 → 解 a102 → 得 AES key`，
再用它解密 `logins.json` 里的 `encryptedUsername/encryptedPassword`。

### 2. 运行中的浏览器文件锁怎么绕

浏览器以独占句柄 + WAL 模式打开 SQLite，直接 `open()` 会因锁失败。解法是**复制快照**：

```
Login Data / Cookies  →  shutil.copy2 到临时目录（不要求独占锁）
   └── 尝试一起拷 -wal / -shm（拿到未 checkpoint 的最新写入）
   └── WAL 被独占则退化为只读主库（丢最新几条，通常够用）
打开副本：file:...?mode=ro&immutable=1
```

复制拿到的是一致性快照，既绕开锁，也不干扰浏览器正常运行。

### 3. 输出格式

四种格式一次生成（见上表），其中 Netscape `cookies.txt` 和 Chromium 兼容 `cookies.db`
是"可直接用"的关键——前者喂给 curl/wget/yt-dlp，后者可直接替换回浏览器恢复会话。

## 命令行完整参数

```
python run.py dump [选项]
  -b, --browser NAME        浏览器名（Chrome/Edge/Firefox/Brave/...）
  -p, --profile NAME        Profile 名（Default/Profile 1/...）
  --path DIR                额外的便携版 User Data 目录（可多次）
  -o, --output DIR          输出目录（默认 out）
  --host DOMAIN             只导出匹配域名的 Cookie
  --cookies-only            只导出 Cookie
  --logins-only             只导出登录凭据
  --format {all,csv,json,sqlite}
  --netscape                额外输出 netscape cookies.txt
  --master-password PWD     Firefox 主密码（如有）
  --dry-run                 只枚举不解密不落盘
  --no-output               只统计不落盘
```

## 运行测试

```bash
python tests/test_crypto.py
# 期望 8/8 通过（AES-GCM 往返、错误密钥拒绝、v10/v20 前缀、PBKDF2 向量、CBC、v10 密钥派生、Profile 定位）
```

## 安全边界（重要）

- **解密依赖用户上下文**：Windows DPAPI / macOS Keychain 只能用"当前登录用户"的凭据解，
  天然无法跨用户解密——这正是工具的授权边界。
- **不写回浏览器**：所有输出只落在 `-o` 指定目录，不修改浏览器任何文件。
- **默认只读**：`list` 与 `--dry-run` 不读取任何敏感明文。
- **主密码保护**：Firefox 设了主密码且未提供 `--master-password` 时，密钥派生会失败，
  凭据不会被错误导出（安全设计）。
