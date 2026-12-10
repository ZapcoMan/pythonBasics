# rwkit —— 勒索软件模拟器

一个**完整、可运行**的勒索攻击链教学实现，用于安全教学、勒索软件防御验证与红队演练。
覆盖：批量加密 → 删除卷影副本 → 写入赎金说明 → 用密钥解密恢复。

> **用途声明**：本项目仅限授权环境内使用（你自己的测试目录 / 隔离靶场）。
> 对未授权系统运行勒索软件在任何司法辖区均属严重刑事犯罪。

---

## 功能

| 模块 | 文件 | 能力 |
|---|---|---|
| 密钥管理 | `rwkit/crypto_engine.py` | RSA-OAEP 封装 master key、AES-256-GCM 认证加密、HKDF 派生、密钥文件读写 |
| 目标扫描 | `rwkit/scanner.py` | 扩展名白名单、大小上限、隐藏文件/排除名过滤、递归遍历 |
| 批量加密 | `rwkit/encryptor.py` | 多线程加密、每文件试解密校验、可选覆写删除 |
| 解密恢复 | `rwkit/decryptor.py` | 反向解密、dry-run 验证、支持攻击者私钥解封 |
| 卷影删除 | `rwkit/shadow.py` | vssadmin / WMIC / PowerShell 三路兜底，默认 dry-run |
| 赎金说明 | `rwkit/ransomnote.py` | HTML + TXT 勒索信，含受害者 ID |
| 编排 | `rwkit/master.py` | 攻击链 / 恢复链一键编排 |

## 安装

纯 Python 标准库即可运行；安装 `cryptography` 可获得更快、更安全的密码实现：

```bash
pip install cryptography      # 可选，缺失时自动降级到 pycryptodome 或报错提示
```

## 快速开始

```bash
cd src/网络安全/ransomware-sim

# 1. 生成演示目标目录（文档/图片/数据库/私钥/配置等 12 个文件）
python run.py demo --out examples/victim

# 2. 执行攻击链（加密 + 删卷影(dry-run) + 写赎金信）
python run.py attack examples/victim -v

# 3. 解密恢复
python run.py decrypt examples/victim --key examples/victim/victim.key -v
```

攻击后目录结构：

```
examples/victim/
├── report.docx.rwenc          # 密文（AES-GCM，带 RWKENC01 魔数头）
├── notes.txt.rwenc
├── subdir/customer_list.csv.rwenc
├── DECRYPT_INSTRUCTIONS.html  # 赎金信
├── DECRYPT_INSTRUCTIONS.txt
├── victim.key                 # 封装后的密钥（含教学用 master key 明文）
├── attacker_private.pem       # 教学环境自动生成的攻击者私钥
└── attacker_public.pem
```

## 命令参考

```bash
# 攻击
python run.py attack <目录> [选项]
    --threads N          并发线程（默认 8）
    --shred              删除原文件前先覆写（模拟安全擦除）
    --apply-shadow       真正删除卷影副本（默认 dry-run，仅打印将执行的命令）
    --note-recursive     在每个子目录都写赎金信
    --max-size N         单文件大小上限（字节）

# 解密
python run.py decrypt <目录> [选项]
    --key PATH           victim.key 路径（默认取目录下）
    --attacker-key PATH  攻击者私钥（真实"付款后"解封路径）
    --dry-run            只验证可解密，不落盘

# 演示目录
python run.py demo --out <目录>
```

## 加密设计（教学要点）

真实勒索软件无法被受害者解密，是因为 **master key 被攻击者公钥封装**，只有攻击者私钥能解开。
本模拟完整保留这一机制，同时为教学在 `victim.key` 里额外存了 master key 明文，便于直接演示解密。

```
master key (AES-256, 随机)
    ├── RSA-OAEP 封装 → victim.key 里的 wrapped_key（只有私钥能解开）
    └── HKDF(master, 文件相对路径) → per-file key + nonce
             └── AES-256-GCM 加密每个文件（认证加密，防篡改）
```

- 加密文件头：`RWKENC01`(8B) + nonce(12B) + 密文(含 16B GCM tag)
- per-file key 由 master key + 相对路径派生 → 解密时无需额外元数据
- GCM 认证标签 → 密钥错误或文件被篡改会明确报 `MalwareKeyError`

## 运行测试

```bash
python tests/test_roundtrip.py
# 期望输出 8/8 通过
```

覆盖：加解密往返、错误密钥拒绝、RSA 封装/解封、密钥文件与探针校验、扫描过滤、
完整攻击+解密往返、攻击者私钥解封路径、赎金信内容。

## 与真实勒索软件的关键差异（用于防御对比）

| 维度 | 真实勒索 | 本模拟 |
|---|---|---|
| master key | 仅攻击者可解 | 同时留明文供教学 |
| 目标选择 | 全网盘/共享目录 | 仅显式传入目录 |
| 卷影删除 | 立即执行 | 默认 dry-run |
| 持久化/横向 | 注册表 Run、域控传播 | 无 |
| 通信 | C2 上报 victim_id | 无 |
| 加密校验 | 通常不校验 | 逐文件试解密校验 |

防御侧检测点（对照本模拟的实现）：
- **大量文件重命名 + 新增 `.rwenc`** → 文件系统审计 / 诱饵文件（canary）
- **`vssadmin delete shadows`** → Windows 事件 + EDR 高置信告警
- **可疑 RSA 公钥 + 密钥文件落盘** → 内存扫描 / 行为检测
- **高 CPU/IO 的批量加密** → 进程行为基线
- **赎金信落地** → 特征文件名 `DECRYPT_INSTRUCTIONS.*` 静态匹配
