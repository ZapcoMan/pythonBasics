# 取固件的四条路：完整命令与判错

## 一、SPI Flash 直读

### 1.1 识别

芯片丝印对照（容量 = 型号后缀数字 / 8 MB）：

| 丝印前缀 | 厂商 | 常见容量 | flashrom 型号 |
|---|---|---|---|
| `W25Q16/32/64/128` | Winbond | 2/4/8/16 MB | `W25Q64.V` 等 |
| `GD25Q16/32/64` | GigaDevice | 2/4/8 MB | `GD25Q64(B)` |
| `MX25L32/64/128` | Macronix | 4/8/16 MB | `MX25L6433F` |
| `XT25F32/64` | XTX | 4/8 MB | `XT25F32B` |
| `BY25Q32/64` | Boya | 4/8 MB | `BY25Q64AS` |
| `EN25Q64` | Eon | 8 MB | `EN25Q64` |

封装：SOP8/SOIC-8 208mil（最常见）、WSON8（无引脚，需热风枪 + 专用座）。

### 1.2 接线（SOIC-8，全部厂商统一）

```
         ┌──∪──┐
   /CS 1 │     │ 8 VCC 3.3V
    DO  2 │     │ 7 /HOLD  → 3V3
   /WP  3 │     │ 6 CLK
   GND  4 │     │ 5 DI
         └─────┘
```

CH341A 的 SOP8 夹子按丝印对齐 1 脚（芯片上的圆点/斜角）。**1 脚位置错了会烧芯片**。

### 1.3 命令

```bash
# 探 ID（先确认能通信）
flashrom -p ch341a_spi

# 读（默认 1MHz，长线降到 500kHz：--spispeed 500k）
flashrom -p ch341a_spi -c "W25Q64.V" --spispeed 1M -r lock-full.bin

# 读两遍比对（在线读必做）
flashrom -p ch341a_spi -c "W25Q64.V" -r lock-b.bin
sha256sum lock-full.bin lock-b.bin

# 校验（对空白片无意义，对已读文件有效）
flashrom -p ch341a_spi -v lock-full.bin

# 写回（改固件后）
flashrom -p ch341a_spi -c "W25Q64.V" -w patched.bin
```

### 1.4 判错表

| 症状 | 原因 | 处理 |
|---|---|---|
| `No EEPROM/flash device found` | 夹子没夹好 / 1 脚反 | 重夹，量 8 脚是否有 3.3V |
| 读到全 `FF` | 主控在驱动总线（CS 被拉低） | 拉低主控 nRST 到 GND，或断开主控 VCC |
| 读到全 `00` | 供电不足 | 外部 3.3V 稳压，别用 CH341A 的 5V/3.3V 跳线供电 |
| 前 4KB 正常后面乱码 | SPI 时钟太快 | `--spispeed 500k`，缩短杜邦线到 <10cm |
| `Found Generic flash chip` 容量错 | 型号库不识别 | 手动 `-c` 指定，或用 `--force` 读全片再裁 |
| 两遍哈希不一致 | 总线争用 | 必须拆下芯片读 |

---

## 二、SWD 直读

### 2.1 接线（Cortex 10-pin → 目标板 4 线）

最小可用组合是 **4 根线**：`SWDIO`、`SWCLK`、`GND`、`VTref(3.3V 参考)`。nRST 建议接上（能解决"连不上/需复位"的情况），SWO 仅用于 trace。

```
ST-Link V2         目标板
  SWDIO  ────────  SWDIO (PA13 / 34 脚)
  SWCLK  ────────  SWCLK (PA14 / 37 脚)
  GND    ────────  GND
  3.3V   ────────  VCC（仅作电平参考，不要给整板供电时可不接）
  RST    ────────  nRST（可选但推荐）
```

### 2.2 STM32

```bash
# 探测
openocd -f interface/stlink.cfg -f target/stm32f1x.cfg -c "adapter speed 1000" -c "init; targets; shutdown"

# 读保护状态
openocd -f interface/stlink.cfg -f target/stm32f1x.cfg \
  -c "init; reset halt; stm32f1x options_read 0; shutdown"

# dump（0x10000 = 64KB，按实际容量改：C8T6=64K, CBT6=128K）
openocd -f interface/stlink.cfg -f target/stm32f1x.cfg \
  -c "adapter speed 1000" -c "init; reset halt; dump_image fw.bin 0x08000000 0x10000; shutdown"
```

`st-flash` 更省事：`st-flash --reset read fw.bin 0x08000000 0x10000`

**RDP 等级判定**

| 读到的内容 | 等级 | 结论 |
|---|---|---|
| 正常数据 | L0 | 直接 dump |
| 全 `00`，但能连上 | L1 | 可 `st-flash --area option_bytes erase` 解除（会擦全片，原固件丢失） |
| 连不上 / 报 `unknown device` | L2 | 无解，转 SPI 或射频 |

### 2.3 nRF52

```bash
# 连接与信息
nrfjprog --ids
nrfjprog --family NRF52 --memrd 0x10000000 --n 4      # FICR 起始，能读=APPROTECT 未锁
nrfjprog --family NRF52 --readcode fw.hex
nrfjprog --family NRF52 --recover                     # 解除保护（全片擦除）

# 读 UICR 判断是否硬锁 APPROTECT
nrfjprog --family NRF52 --memrd 0x10001200 --n 16
# 0x1000120C 的 APPROTECT 位：0xFFFFFFFF = 未启用；0x00000000 = 启用
```

### 2.4 ESP32

```bash
# 进下载模式：IO0(GPIO0) 接 GND → 按一下 EN → 松开 EN → 松开 IO0
esptool.py --chip esp32 --port COM3 --baud 460800 chip_id
esptool.py --chip esp32 --port COM3 --baud 460800 flash_id
esptool.py --chip esp32 --port COM3 --baud 460800 read_flash 0 0x400000 esp32-full.bin

# 判断是否开了 Flash 加密（eFuse）
espefuse.py --port COM3 summary | grep -iE 'FLASH_CRYPT|SECURE_BOOT|RD_DIS'
```

`FLASH_CRYPT_CNT` 为奇数 = 已开启加密，此时 dump 出来是密文，转 UART / OTA 路线。

### 2.5 连不上的排查顺序

1. 降低 `adapter speed` 到 **100kHz**
2. 接上 nRST，用 `reset halt` 而不是 `reset init`
3. 目标板独立供电，调试器只接 GND + SWDIO + SWCLK + VTref
4. 检查是否被固件把 SWD 脚复用成 GPIO（看固件或试 `connect_assert_srst`）
5. 芯片确实锁了 → 转 SPI / 毛刺

---

## 三、UART 控制台

### 3.1 参数

| 项 | 值 |
|---|---|
| 电平 | 3.3V TTL |
| 帧格式 | 8N1，无流控 |
| 波特率 | 115200（首选）→ 921600 → 57600 → 9600 |
| 接线 | 交叉 + 共地；**只接 TX 也能看日志**，最安全 |

```bash
python -m serial.tools.miniterm COM3 115200
picocom -b 115200 /dev/ttyUSB0
```

不确定波特率时用 `04-physical/uart_autobaud.py`。

### 3.2 启动日志里找什么

```
U-Boot 2016.05 (Jan 12 2023 - 10:22:31 +0800)          → 有 U-Boot，可中断
DRAM: 64 MiB
SF: Detected w25q64 with size 8 MiB                    → Flash 型号
Loading Kernel from SF: offset 0x10000                 → 分区布局
[key] derived pair key: 3f a1 ...                      → 直接泄漏密钥
shell>                                                  → 调试命令
```

U-Boot 里能做的：

```
sf probe 0
sf read 0x80000000 0 0x800000
md.b 0x80000000 0x100
printenv                      # 常有 bootargs、升级地址、密钥
```

### 3.3 拿 shell 后的常见提权点

```bash
cat /proc/mtd                     # 分区表
cat /etc/passwd                   # 有无 root 密码
find / -name "*key*" -o -name "*.pem" 2>/dev/null
cat /proc/cmdline                 # 内核参数，可能有 debug
mount                             # 看是否 rootfs 可写
```

---

## 四、OTA / App 侧

### 4.1 从 APK 找固件

```bash
apktool d lock-app.apk -o app
grep -rInE 'https?://[^"'"'"']*(ota|firmware|update|upgrade)' app/ | sort -u | head -40
grep -rInE '"(ota|fw|firmware)[A-Za-z_]*"\s*:' app/smali*/ | head -40
# native 库里的字符串
strings app/lib/arm64-v8a/*.so | grep -iE 'ota|firmware|aes|key' | head -40
```

### 4.2 抓升级流量

```bash
mitmproxy -p 8080
# 手机 Wi-Fi 代理指向 192.168.x.x:8080，装 mitmproxy CA
# 有证书绑定时：
frida -U -f com.vendor.lock -l ssl_bypass.js --no-pause
```

### 4.3 固件包分析

```bash
binwalk -E firmware.bin        # 熵图：接近 8.0 → 加密/压缩
binwalk firmware.bin           # 找 squashfs / LZMA / gzip / JFFS2
binwalk -e firmware.bin        # 自动提取
file firmware.bin
```

若头部有 `UBI#`、`hsqs`、`2705 1958`（gzip）→ 明文可直接解；若熵满且无 magic → 加密，密钥去 APK 里找（`AES`/`SecretKeySpec`/`IvParameterSpec`）。

### 4.4 OTA 回推（验证是否签名校验）

把原包改一个无害字节（比如版本字符串），重算 CRC 后推送：

```bash
# 从抓包或 APK 里找到升级接口，直接用 curl 重放
curl -k -X POST "https://ota.vendor.com/api/upgrade" \
  -H "Authorization: Bearer $TOKEN" \
  -F "device_id=$DEVID" -F "firmware=@patched.bin"
```

设备接受并升级 = **无签名校验**，这是最高危发现（可远程植入固件）。

---

## 五、固件到手后的第一件事

```bash
sha256sum fw.bin | tee 05-evidence/firmware-hash.txt     # 证据固化，后面所有结论都关联这个哈希
python 02-keys/secret_scan.py fw.bin --out 05-evidence/key-candidates.txt
binwalk -e fw.bin
```
