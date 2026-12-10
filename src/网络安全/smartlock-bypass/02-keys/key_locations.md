# 配对密钥存在哪：判定与提取

## 一、判定树（先定位，再提取）

```
拿到完整 Flash dump 后
├── 搜索已知常量命中？
│   ├── Zigbee 默认 TC Key 5A6967426565416C6C69616E63653039  → 网络密钥可被任何人获取
│   ├── 全 00 / 全 FF / 0123456789abcdef                      → 出厂默认密钥未改
│   └── 命中 → 结束，直接用于协议层重放
├── 有均衡的高熵分区（NVS / 配置区）？
│   └── 解析 NVS / LittleFS → 找 key/token/pair 字段
├── 固件里有安全元件驱动（I2C + ATECC/SE050/STSAFE 字符串）？
│   ├── 是 → 密钥在芯片内，转"总线嗅探 / 预言机"
│   └── 否 ↓
├── 固件里有读 UID/FICR 后接 AES/CMAC 的调用？
│   ├── 是 → 密钥 = KDF(master, device_uid)，需要第二台设备对比 master
│   └── 否 ↓
├── 高熵 16/32 字节块集中在一个地址？
│   └── 大概率是硬编码主密钥 → 用它对抓到的密文做解密验证
└── 都没有 → 密钥在云端，配网时下发 → 转 App 逆向 / 配网抓包
```

## 二、按位置逐项提取

### 2.1 MCU 内部 Flash（明文硬编码）

```bash
python 02-keys/secret_scan.py fw.bin --out key-candidates.txt
```

扫描器输出形如：

```
[0x0001A3C0] ENTROPY-16  3f 8a 91 22 ...  score=1.00   ← AES-128 候选
[0x0002F110] KNOWN      5a 69 67 42 ...  ZigBeeAlliance09（Zigbee 默认 TC Link Key）
[0x00008A40] KEYWORD    ...serial="LK2024A"... "pairKey" 附近 64B:
             00008a60  4b 45 59 3d 33 32 62 79 74 65 68 65 78 33 32 62 79  KEY=32bytehex32by
```

判定一个 16 字节块是否真是 AES 密钥，三个交叉验证：

1. **位置**：紧跟字符串 `"aes"`/`"key"`/`"pair"` 之后，或在一个结构体里与 IV 相邻（16+16）
2. **使用验证**：拿它去解抓到的 BLE/Zigbee 密文，能出结构化明文即命中
3. **多固件比对**：同一型号两个不同版本的固件里该地址内容不变 → 硬编码密钥

### 2.2 NVS / 文件系统

```bash
# ESP32 NVS 分区（从完整 dump 里按分区表切出来）
python $IDF_PATH/components/partition_table/gen_esp32part.py partitions.bin partitions.csv
# 按 csv 里的 offset/size 切分
dd if=esp32-full.bin of=nvs.bin bs=1 skip=$((0x9000)) count=$((0x6000))
python $IDF_PATH/components/nvs_flash/nvs_partition_tool/nvs_tool.py --dump nvs.bin
```

```
# 输出里找：
namespace,key,type,data
lock_cfg,pair_key,blob,3f8a9122...
lock_cfg,admin_pin,u8,123456
wifi,ssid,string,MyHome
```

LittleFS / SPIFFS：

```bash
pip install littlefs-python
python - <<'PY'
from littlefs import LittleFS
fs = LittleFS(block_size=4096, block_count=512)   # 参数按分区实际大小调整
fs.mount('spiffs.bin')
for name in fs.listdir('/'):
    print(name)
    if name.endswith(('.json','.conf','.key','.txt')):
        print(fs.open('/'+name,'r').read()[:400])
PY
```

### 2.3 安全元件（ATECC608A / SE050 / STSAFE-A110）

**特征**：固件里出现 `ATCA`、`atecc`、`cryptoauthlib`、`SE050`、`I2C address 0xC0 / 0x48 / 0x30`；PCB 上有一颗 6 脚小芯片紧邻主控。

**位置与接线**（SOT23-6 常见布局，四线有效）：

```
        ┌─────┐
   NC 1 │     │ 6 NC
  GND 2 │     │ 5 VCC 3.3V
  SDA 3 │     │ 4 SCL
        └─────┘
```

定位方法：万用表找 GND（通电池负极）与 VCC（3.3V），剩下两个有效脚就是 SDA/SCL；**SDA/SCL 各需 4.7kΩ 上拉到 3.3V**（板上通常已有）。

**总线嗅探**：

```bash
# 逻辑分析仪（8CH 24MHz）夹 SDA / SCL / GND，采样率 4MHz 起步
# 解码器：I2C，地址 7bit 0x60（ATECC608A 写） / 0x61（读）
# 速率：100kHz（标准模式）或 400kHz（快速模式），以实测为准
```

抓到的命令字对照（ATECC608A）：

| 命令 | 码 | 含义 |
|---|---|---|
| `Info` | 0x30 | 读版本/状态 |
| `Random` | 0x1B | 取随机数（多半用于 nonce） |
| `GenKey` | 0x40 | 生成/派生密钥（**出现即说明是设备内派生**） |
| `Sign` | 0x41 | ECDSA 签名（挑战-应答的核心） |
| `Verify` | 0x45 | 验签 |
| `ECDH` | 0x43 | 密钥协商 |
| `Read` | 0x02 | 读槽位（数据槽可读，密钥槽被配置位禁止） |

看到 `Sign`/`ECDH`/`GenKey` → 密钥不可导出，改走下面两条。

**路线 A：预言机**
不提取密钥，在 I2C 总线中间插一个 MCU（如 RP2040）做转发，把"验证通过"的应答缓存下来重复使用，或把待签数据替换掉。本质是把安全元件当成可编程的签名机。

**路线 B：配对过程重放**
密钥不可导出，但**配对时设备会把密钥/凭据明文发给对端**（或用一个可重放的会话密钥）。抓一次完整配对，重放给第二台锁——如果它接受，等于克隆了凭据。

### 2.4 由芯片 UID 派生

**识别信号**：反汇编里出现下列地址读取，随后进 AES/CMAC/HKDF。

| 平台 | UID 地址/接口 |
|---|---|
| STM32 | `0x1FFFF7E8`（96-bit unique ID） |
| nRF52 | `FICR->DEVICEID` @ `0x10000060`（64-bit） |
| ESP32 | `esp_efuse_mac_get_default()` → 6 字节 MAC |
| GD32 | `0x1FFFF7E8`（同 ST） |

**验证方法**：
1. dump 第二台同型号设备
2. 比对 `master_secret` 候选块（除 UID 外应完全一致）
3. 若一致 → 用第一台的 UID + master 复现 KDF，即可预言任意设备的密钥
4. 若不一致 → master 是每台单独下发的（云端），转 2.6

### 2.5 OTP / eFuse

```bash
espefuse.py --port COM3 summary
espefuse.py --port COM3 dump
# 关注：FLASH_CRYPT_CNT、SECURE_BOOT_EN、RD_DIS、CUSTOM_MAC、USER_DATA
```

eFuse 里的 `USER_DATA` 块常被厂商用来放密钥（可读则直接拿）。`RD_DIS` 已烧则该块读为 0。

### 2.6 云端下发

密钥在配网时通过 TLS 换取，设备本地只存短期 token。攻击点转移：

| 子路径 | 方法 |
|---|---|
| App 逆向 | `strings`/jadx 找 API，看返回体是否直接带 key |
| 配网抓包 | 首次配网常走 SoftAP 明文或 BLE 明文广播，此时 key 在下发报文里 |
| 时间回拨 | 断网 + 回拨 RTC → 触发离线模式，很多固件用硬编码 fallback key |
| 降级 | 用旧版 App/固件协议（无 TLS 或弱校验）重新配网 |

```bash
# 配网阶段 BLE 抓包（此时通常未加密）
# 打开官方 App 配网的同时用 nRF Sniffer 抓，过滤 ATT Write 到配网特征值
tshark -r pairing.pcap -Y "btatt.opcode==0x52" -T fields -e btatt.value
```

## 三、密钥用途映射（拿到之后干什么）

| 密钥类型 | 长度 | 用途 | 后续动作 |
|---|---|---|---|
| BLE LTK | 16B | 链路加密 | `ble_replay.py --ltk` 建立加密链路后写开锁特征 |
| BLE IRK | 16B | 身份解析（MAC 随机化） | 跟踪设备真实身份 |
| 配对/绑定 Key（应用层） | 16/32B | 开锁指令加密或 HMAC | 解密抓包 → 构造任意开锁帧 |
| Zigbee Network Key | 16B | 网络层加密 | 入网 + 直接下发 On/Off |
| Zigbee TC Link Key | 16B | 入网认证 | 默认值可直接入网 |
| Sub-GHz 固定码 | 24–40bit | 遥控码字 | 直接重放 |
| 管理员 PIN | 4–8 位 | 键盘认证 | 物理输入；注意锁定次数限制 |

## 四、提取结果的验证闭环

拿到密钥不能算完，必须验证"它真的能开锁"：

```bash
# 1. 用密钥解一条真实抓包，看明文是否结构化
python - <<'PY'
from Crypto.Cipher import AES
key = bytes.fromhex("3f8a9122...")     # 来自 secret_scan
ct  = bytes.fromhex("a1b2c3...")        # 来自 Wireshark 抓包
print(AES.new(key, AES.MODE_ECB).decrypt(ct).hex())   # 出现 01/02 之类指令码即命中
PY

# 2. 用密钥构造一条新指令，看锁是否响应
# 3. 换一台同型号锁（未配对）测试是否也能开 → 判定是"设备密钥"还是"网络密钥"
```

第 3 步决定了影响面：能开所有同型号 = 设计缺陷（批量风险）；只能开自己那台 = 单机泄露。
