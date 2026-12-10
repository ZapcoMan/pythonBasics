# fwkit —— 路由器固件自动提取工具链

一条命令跑完四段流水线：**抓镜像 → 识别格式 → 递归解包 → 列凭据与私钥**。

```
厂商下载页  ──fetch──▶  fw.bin  ──identify──▶  格式/分区/熵
                                    │
                                    └──extract──▶ rootfs ──scan──▶ 报告（MD + JSON）
```

核心功能**只依赖 Python 标准库**（3.9+），第三方库与外部工具都是可选增强。

---

## 快速开始

```bash
cd src/网络安全/firmware-harvester

# 0. 先生成一个测试镜像验证环境（不需要任何外部工具）
python examples/make_test_firmware.py -o examples/test-fw.bin

# 1. 一条龙：本地镜像 → 解包 → 扫描 → 报告
python run.py all --file examples/test-fw.bin -o work

# 2. 一条龙：从厂商页面抓（--filter 用正则筛型号）
python run.py all --url https://example.com/support/download --filter "RT-AX88U" -o work

# 3. 分步执行
python run.py fetch    --url https://example.com/download -o downloads --filter RT-AX
python run.py identify downloads/fw.bin
python run.py extract  downloads/fw.bin -o extracted
python run.py scan     extracted/ --raw
```

产出：

```
work/
├── report.md          # 人读报告（含 hashcat 模式、分区表、修复建议）
├── report.json        # 机器读（可直接喂给其他工具）
├── downloads/         # 原始镜像
└── extracted/<label>/ # 逐层解包结果，目录名带格式与偏移，可溯源
```

---

## 能力矩阵

| 阶段 | 能力 | 实现 |
|---|---|---|
| **fetch** | 解析 `<a href>` / `action` / `data-*url` / JS 变量里的直链；同站跟随"下载/支持/固件"入口页；按扩展名与正则过滤；断点重试；SHA256 落盘 | 标准库 urllib（有 requests 则用 requests），bs4 可选 |
| | 支持 `file://` 与本地 HTML（离线复现、JS 渲染页手动另存后用 `--html`） | |
| **identify** | 25+ 签名扫描（任意偏移）；TRX / uImage / SEAMA 头解析；分区表；分段熵；压缩流**真实解压验证**（避免 magic 误判） | 纯自研 |
| **extract** | 压缩：gzip / zlib / xz / lzma-alone / bzip2 / zstd / lz4 / .Z | 标准库 + 可选模块 |
| | 归档：cpio（newc/crc，自研解析器，支持目录/符号链接/硬链接/设备节点）/ tar | 自研 + 标准库 |
| | 文件系统：squashfs / jffs2 / cramfs / ubifs / ext2-4 | 调外部工具，缺失时明确报告 |
| | 容器：TRX 分区切分 / uImage 载荷 / SEAMA | 自研 |
| | UBI 卷手工重组（不装 ubireader 也能出 .ubifs） | 自研 |
| | 递归解包 + 内容去重（同一 blob 只解一次）+ 路径逃逸防护 | |
| **scan** | 私钥（RSA/EC/OpenSSH/PGP/PuTTY）、X.509 证书、`/etc/shadow` 哈希（识别 md5crypt/bcrypt/sha256crypt/sha512crypt 并给 hashcat 模式）、htpasswd、明文口令、API Token（AWS/GitHub/Slack/Google/JWT）、WiFi PSK、连接串、数据库口令、无口令账号 | 正则 + 结构校验 |
| | 二进制 `--raw` 模式：先抽 strings 再扫（带类别白名单降噪） | |

---

## 支持的格式一览

| 格式 | 识别 | 解包 | 依赖 |
|---|---|---|---|
| gzip / zlib | ✅ | ✅ | 标准库 |
| xz / lzma | ✅ | ✅ | 标准库 |
| bzip2 | ✅ | ✅ | 标准库 |
| zstd | ✅ | ✅ | `pip install zstandard` 或 `zstd` 命令 |
| lz4 | ✅ | ✅ | `pip install lz4` 或 `lz4` 命令 |
| Unix .Z | ✅ | ⚠️ | `uncompress` / `gzip -d` |
| tar | ✅ | ✅ | 标准库 |
| cpio (newc/crc) | ✅ | ✅ | 内置解析器 |
| squashfs (LE/BE) | ✅ | ✅ | `unsquashfs`（mksquashfs 包）或 `sasquatch` 或 `7z` |
| jffs2 | ✅ | ✅ | `jefferson`（pip） |
| cramfs | ✅ | ✅ | `cramfsck` |
| ubifs / ubi | ✅ | ⚠️ 卷重组 / ✅ 需 ubireader | `ubireader_extract_files`（pip） |
| ext2/3/4 | ⚠️ 仅魔数 | ✅ | `debugfs`（e2fsprogs）/ `7z` |
| TRX / uImage / SEAMA | ✅ | ✅ | 内置 |

> ⚠️ 的项会明确提示"需要外部工具"，不会静默失败。

一次性装齐外部工具：

```bash
pip install jefferson ubi_reader zstandard lz4 requests beautifulsoup4
# Linux: sudo apt install squashfs-tools mtd-utils e2fsprogs p7zip-full
# macOS: brew install squashfs mtd-utils e2fsprogs p7zip
```

---

## 真实固件的常见坑（工具已内置应对）

| 现象 | 原因 | 应对 |
|---|---|---|
| 熵接近 8.0，无任何签名 | 整镜像加密/签名（`ENC`、`DLOB`、厂商私有头） | identify 会标 `encrypted_suspect`；下一步抓 OTA 流程取解密后镜像，或从 bootloader 里定位解密例程 |
| 抓到的是 `.zip` 里的 `.bin`，但解出来还是压缩包 | 多层封装 | 递归解包会自动继续，深度 `-d` 默认 4 |
| squashfs 解不开 | 厂商用了非标准块大小/压缩器 | 换 `sasquatch`（binwalk 自带，兼容 LZMA 变体） |
| 页面抓不到链接 | 下载页由 JS 渲染 / 需要登录 / 链接在 POST 表单 | 浏览器手动下载，或"另存为 HTML"后 `--html`；或 F12 网络面板复制直链喂 `fetch` |
| 分区表里 rootfs 是 JFFS2 | 老式 SPI NOR 布局 | 需 `jefferson`；未安装时报告会提示 |
| 解出来一堆同名文件 | 不同分区/层级重名 | 每层解包落在独立子目录（`gzip-000004cc/` 这样），不会互相覆盖 |

---

## 模块结构与扩展点

```
firmware-harvester/
├── run.py                     入口
├── fwkit/
│   ├── cli.py                 argparse 子命令：fetch/identify/extract/scan/all
│   ├── fetcher.py             页面解析 + 下载（urllib/requests 双实现）
│   ├── identifier.py          签名表 + TRX/uImage/SEAMA 解析 + 解压验证
│   ├── extractor.py           递归解包（cpio 解析器、UBI 重组、外部工具桥接）
│   ├── credscan.py            凭据/私钥扫描规则表 + hashcat 模式映射
│   ├── report.py              Markdown / JSON 报告
│   └── utils.py               熵、hexdump、外部命令、路径安全
├── examples/
│   ├── make_test_firmware.py  生成 TRX+gzip+cpio 测试镜像
│   └── vendor_page.html       演示页面解析
└── requirements.txt
```

**加一种格式**：在 `identifier.py` 的 `SIGNATURES` 里加一行 `(magic, 名称, 类别, 说明)`；
若是文件系统，在 `extractor.py` 的 `_extract_fs()` 里加一个分支，返回 `(条目数, 工具名)` 即可。

**加一条凭据规则**：在 `credscan.py` 的 `CONTENT_RULES` 里加 `(类别, 级别, 编译好的正则, 说明)`。
正则里用 `(?P<val>...)` 命名组，报告会把它当"证据值"做打码显示。

**加一个哈希类型**：在 `HASHCAT_MODES` 里加 `(正则, hashcat_mode, 名称)`。

---

## 输出示例（节选）

```
[+] 报告 JSON : work/report.json
[+] 报告 MD   : work/report.md
[*] 凭据命中: 21 条  critical=7  high=6  medium=5  low=1
    critical private_key   .../etc/dropbear/dropbear_rsa_host_key:1  -----BEGIN RSA PRIVATE KEY-----
    critical shadow_hash   .../etc/shadow:0  root:$1$ab12Cd34$kQ8vN1xY2zA3…
    critical shadow_hash   .../etc/shadow:0  admin:$6$rounds=5000$sAlTsAlTs…
    high     wifi_psk      .../etc/config/wireless:7  MyS3cr…rd
    high     token         .../www/cgi-bin/login.cgi:5  a1b2c3…90
```

报告里每条都带 **hashcat 模式**与行号，可直接进入离线破解：

```bash
hashcat -m 1800 hashes.txt rockyou.txt      # sha512crypt
hashcat -m 500  hashes.txt rockyou.txt      # md5crypt
```

---

## 说明

工具用于自有设备研究、授权渗透测试与固件供应链审计。抓取阶段默认 0.6s 间隔、限制并发与页数，
避免给厂商站点造成压力；请遵守目标站点的 robots 与使用条款。测试产生的镜像与凭据仅用于评估，
评估结束后按项目规范清理。
