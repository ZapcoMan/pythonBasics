#!/usr/bin/env bash
# spi_dump.sh —— SPI Flash 读取 + 双读校验 + 哈希固化
#
# 为什么读两遍：在线读（SOP8 夹子）最常见的失败是"读成功但内容部分错误"，
# 单次读取无法发现。两次 SHA256 一致才认为 dump 可信。
#
# 用法:
#   ./spi_dump.sh -n W25Q64.V -o 05-evidence/fw
#   ./spi_dump.sh -n GD25Q64 -s 500k -o ~/dump/lock
#   ./spi_dump.sh -n W25Q64.V --size 8388608 -o out     # 强制读满 8MB（型号库不识别时）
#
# 依赖: flashrom, sha256sum

set -uo pipefail

MODEL=""
OUT="05-evidence/fw"
SPEED="1M"
SIZE=""
PROGRAMMER="ch341a_spi"
TRIES=3

while [[ $# -gt 0 ]]; do
  case "$1" in
    -n|--model)      MODEL="$2"; shift 2 ;;
    -o|--out)        OUT="$2"; shift 2 ;;
    -s|--speed)      SPEED="$2"; shift 2 ;;
    --size)          SIZE="$2"; shift 2 ;;
    -p|--programmer) PROGRAMMER="$2"; shift 2 ;;
    --tries)         TRIES="$2"; shift 2 ;;
    -h|--help)       sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
done

command -v flashrom >/dev/null || { echo "[-] 需要 flashrom: apt install flashrom / brew install flashrom" >&2; exit 1; }

mkdir -p "$(dirname "$OUT")"
A="${OUT}.a.bin"
B="${OUT}.b.bin"
FINAL="${OUT}.bin"

echo "=== 1. 探测芯片 ==="
flashrom -p "$PROGRAMMER" 2>&1 | tee /tmp/flashrom-probe.log
if grep -qiE 'No EEPROM/flash device found|not found' /tmp/flashrom-probe.log; then
  echo
  echo "[-] 未检测到芯片。排查顺序："
  echo "    1) SOP8 夹子 1 脚方向（芯片圆点对齐夹子红点）"
  echo "    2) 量芯片 8 脚对地电压应为 3.3V"
  echo "    3) 主控在争用总线 → 把主控 nRST 拉低到 GND，或断开主控 VCC"
  echo "    4) 芯片是 WSON8/无引脚封装 → 必须吹下来"
  exit 2
fi

read_once() {   # $1=目标文件 $2=第几次
  local dest="$1" n="$2" args=(-p "$PROGRAMMER" --spispeed "$SPEED" -r "$dest")
  [[ -n "$MODEL" ]] && args+=(-c "$MODEL")
  [[ -n "$SIZE"  ]] && args+=(--force)
  echo "--- 第 $n 次读取 → $dest"
  flashrom "${args[@]}" 2>&1 | tail -20
  local rc=${PIPESTATUS[0]}

  if [[ -n "$SIZE" && -f "$dest" ]]; then
    local actual; actual=$(stat -c%s "$dest" 2>/dev/null || stat -f%z "$dest" 2>/dev/null)
    if [[ "$actual" != "$SIZE" ]]; then
      echo "    [!] 大小 $actual != 期望 $SIZE，用 dd 补齐/截断"
      dd if=/dev/zero of="$dest.zero" bs=1 count=0 2>/dev/null
      truncate -s "$SIZE" "$dest" 2>/dev/null || true
    fi
  fi
  return "$rc"
}

echo
echo "=== 2. 双读校验 ==="
ok=0
for i in $(seq 1 "$TRIES"); do
  read_once "$A" "$i"
  if [[ -s "$A" ]]; then ok=1; break; fi
  echo "    [!] 第 $i 次失败，降速重试"
  SPEED="500k"
  sleep 1
done
[[ "$ok" == "1" ]] || { echo "[-] 读取失败 $TRIES 次，检查接线后重试"; exit 3; }

read_once "$B" "对照"

HA=$(sha256sum "$A" | awk '{print $1}')
HB=$(sha256sum "$B" | awk '{print $1}')

echo
echo "    读取1: $HA"
echo "    读取2: $HB"

if [[ "$HA" != "$HB" ]]; then
  echo
  echo "[!] 两次哈希不一致 —— 在线读取不可信（总线争用/供电不足）"
  echo "    下一步："
  echo "      a) 吹下芯片，用 SOP8 转 DIP 座读"
  echo "      b) 独立 3.3V 稳压供电，杜邦线缩短到 10cm 内"
  echo "      c) 降速到 --spispeed 500k 再试"
  # 逐块比对，定位出错区间，供判断是"整片不稳"还是"某段被保护"
  echo
  echo "=== 3. 差异定位（前 20 处）==="
  cmp -l "$A" "$B" 2>/dev/null | head -20 | awk '{printf "  offset 0x%06X  A=%s  B=%s\n", $1-1, $2, $3}'
  mv "$A" "${FINAL}.unverified-a.bin"
  mv "$B" "${FINAL}.unverified-b.bin"
  echo
  echo "[*] 已保留两份未校验 dump: ${FINAL}.unverified-{a,b}.bin"
  exit 4
fi

mv "$A" "$FINAL"
rm -f "$B"

echo
echo "=== 4. 结果 ==="
SZ=$(stat -c%s "$FINAL" 2>/dev/null || stat -f%z "$FINAL")
printf "    文件   : %s\n" "$FINAL"
printf "    大小   : %s bytes (%.1f MB)\n" "$SZ" "$(echo "$SZ/1048576" | bc -l 2>/dev/null || echo 0)"
printf "    SHA256 : %s\n" "$HA"
printf "    熵值   : " 
python - "$FINAL" <<'PY' 2>/dev/null || echo "(需要 python3)"
import sys, math, collections
d = open(sys.argv[1],'rb').read()
if not d: print("empty"); raise SystemExit
c = collections.Counter(d)
h = -sum(v/len(d)*math.log2(v/len(d)) for v in c.values())
print(f"{h:.3f} / 8.000  " + ("→ 加密或压缩" if h > 7.5 else "→ 明文可见结构" if h < 6.5 else "→ 混合"))
PY

echo "$HA  $FINAL" > "${OUT}.sha256"
echo
echo "=== 5. 下一步 ==="
echo "    python 02-keys/secret_scan.py $FINAL --out 05-evidence/key-candidates.txt"
echo "    binwalk -e $FINAL"
