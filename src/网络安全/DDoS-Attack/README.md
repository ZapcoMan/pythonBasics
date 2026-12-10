# DDoS-Attack 分布式拒绝服务攻击模拟工具

## 严格的法律与道德警告

- **本项目仅用于教育目的！** 它旨在帮助安全研究人员、网络管理员和学生理解 DDoS 攻击的原理，以便更好地设计防御策略。
- **未经授权对任何非你个人拥有的服务器、网络或设备发起攻击是严重的犯罪行为，将受到法律严惩。**
- **请确保你只在拥有完全控制权的隔离实验环境（例如本地虚拟机、自建测试网络）中运行此代码。** 作者对任何不当使用不承担任何责任。

---

## 项目简介

「 DDoS-Attack 」是一个跨平台的高性能 DDoS 模拟工具，支持 **Python**、**Java** 和 **C 语言** 三种实现版本，能够向指定 IP 和端口发送 UDP 洪水数据包。所有版本均采用高性能优化设计，支持多线程 / 多进程、批量发送、随机端口等特性。

项目还附带一个交互式 shell —— **Sucodesuddos**，可以在**任意目录**下一条命令进入命令行交互环境，支持**中文 / 英文双语交互模式**，快速定位、编译并运行任意目标文件，无需手动 `cd` 或记路径。

---

## 主要特性

### 通用特性

- 简洁的命令行交互界面 + 完整的命令行参数支持
- 可自定义目标 IP、端口、总流量（GB）、线程数、突发大小等参数
- 攻击前自动检测目标可达性（避免无效攻击）
- 实时进度显示（发送进度、速率、剩余时间、丢包统计）
- 增量统计更新（减少锁竞争，提升高并发性能）
- 重试机制（仅针对 EAGAIN / EWOULDBLOCK 重试）
- 立即停止（Ctrl+C 信号处理）
- 日志记录支持
- 艺术字启动界面（需要 figlet 支持）
- **Sucodesuddos 交互式 shell**（任意目录一条命令启动，无需 `cd`）
- **Sucodesuddos 双语交互模式**（`-c` / `--chinese` 切换中文）

### Python 版特性

- 跨平台支持（Windows / Linux / macOS / Android Termux）
- 多线程发送
- 跨平台清屏函数

### Java 版特性

- 阻塞式 DatagramChannel（可靠、简单）
- 预分配 SocketAddress 数组用于随机端口
- ThreadLocalRandom 快速随机
- LongAdder 低竞争统计
- BindException 降级处理

### C 语言版特性（Linux）

- Linux `sendmmsg()` 批量发送支持（单次系统调用发送多个包，大幅提升吞吐量）
- POSIX sockets + pthread 多线程
- 预分配 sockaddr_in 数组
- 原子操作统计（atomic）
- 高精度单调时钟计时
- 仅支持 Linux（Windows 版单独提供）

### C 语言版特性（Windows）

- Winsock2 + `_beginthreadex` 多线程
- 内置参数解析（不依赖 getopt）
- Interlocked 原子操作
- 预分配地址数组
- 支持 `--no-prealloc` 禁用预分配

---

## 项目结构

```
DDOS-Attack/
├── DDOS/
│   ├── Chinese/
│   │   ├── DDOS-Attack_01_c.py      → 攻击代码文件（完整版），中文
│   │   ├── DDOS-Attack_02_c.py      → 快捷版（纯命令行，无艺术字），中文
│   │   ├── DDOS-Attack_03_c.py      → 可伪造源 IP 版本（需 ROOT 权限），中文
│   │   ├── DDOS-Attack_04_c.py      → Minecraft Java 假人攻击，中文
│   │   ├── DDOS-Attack_05_c.c       → C 语言版本，仅适用于 Windows，中文
│   │   ├── DDOS-Attack_06_c.java    → Java 版本，中文
│   │   └── DDOS-Attack_07_c.c       → C 语言版本，仅适用于 Linux，中文
│   └── English/
│       ├── DDOS-Attack_01_e.py      → 攻击代码文件（完整版），英文
│       ├── DDOS-Attack_02_e.py      → 快捷版（纯命令行，无艺术字），英文
│       ├── DDOS-Attack_03_e.py      → 可伪造源 IP 版本（需 ROOT 权限），英文
│       ├── DDOS-Attack_04_e.py      → Minecraft Java 假人攻击，英文
│       ├── DDOS-Attack_05_e.c       → C 语言版本，仅适用于 Windows，英文
│       ├── DDOS-Attack_06_e.java    → Java 版本，英文
│       └── DDOS-Attack_07_e.c       → C 语言版本，仅适用于 Linux，英文
├── Launcher/
│   ├── LauncherWindows.bat          → Windows 运行文件（自动安装依赖，并选择文件运行）
│   └── LauncherLinux                → Linux 运行文件（自动安装依赖，并选择文件运行）
├── Art/
│   ├── Figlet_DDOS-Attack           → figlet 字体预览（DDOS-Attack）
│   ├── Figlet_AttackStarting        → figlet 字体预览（Attack Starting）
│   └── print-DDOS.py                → DDOS 字体预览（ALL）
├── Sucodesuddos.py                  → 交互式 shell（Python 源码）
├── build.bat                        → 打包 + 安装 Sucodesuddos.exe（Windows 一键）
├── install.sh                       → 安装 Sucodesuddos（Linux / macOS 一键）
├── README-Chinese.md                → 中文介绍
├── README.md                        → 英文介绍
└── LICENSE                          → 开源许可（GPLv3）
```

---

## Sucodesuddos 交互式 Shell

### 简介

`Sucodesuddos` 是一个交互式命令行工具，进入后提供统一提示符 `[Sucodesuddos]> `（**中英文模式提示符完全一样**），可以：

- 用 `ls` 查看项目结构
- 用 `help` 查看所有命令和各文件使用教程
- 用 `run` 一条命令编译并运行任意目标文件（自动识别 `.py` / `.c` / `.java`）
- 用 `cat` 快速查看源码
- 用 `selftest` 一键检查环境依赖
- 用 `-c` / `--chinese` 切换中文交互模式

---

### 安装（Windows）

**前置要求**：本机已安装 Python 3.8+，且 `python` 或 `py` 命令在 PATH 中可用。

**步骤**：

1. 把 `Sucodesuddos.py` 和 `build.bat` 放在项目根目录（和 `DDOS/` 同级）
2. **双击 `build.bat`**
3. 等待完成（会自动做三件事）：
   - 用 PyInstaller 打包成 `Sucodesuddos.exe`
   - 安装到 `%LOCALAPPDATA%\Sucodesuddos\`
   - 把该目录写入用户 `PATH`，把项目根写入用户环境变量 `SUCODES_ROOT`
4. **关闭当前窗口，新开一个 CMD 或 PowerShell 窗口**
5. 在**任意目录**输入：

```cmd
REM 英文模式（默认）
Sucodesuddos

REM 中文模式
Sucodesuddos -c
Sucodesuddos --chinese
```

即可进入交互式 shell，**不需要 `cd` 到项目目录**。

---

### 安装（Linux / macOS）

**前置要求**：本机已安装 Python 3.8+。

**步骤**：

1. 把 `Sucodesuddos.py` 和 `install.sh` 放在项目根目录（和 `DDOS/` 同级）
2. 执行：

```bash
chmod +x install.sh
./install.sh
```

3. 脚本会自动：
   - 检查 Python
   - 把源码安装到 `~/.local/share/Sucodesuddos/Sucodesuddos.py`
   - 创建启动器 `~/.local/bin/Sucodesuddos`
   - 把项目根写入 `~/.local/share/Sucodesuddos/config`
   - 检查 `~/.local/bin` 是否在 `PATH` 中，不在则提示添加

**install.sh 可选参数**：

| 参数 | 说明 |
|------|------|
| （无） | 用户级安装到 `~/.local`（推荐，无需 sudo） |
| `-s` / `--system` | 系统级安装到 `/usr/local`（需要 sudo） |
| `-b` / `--binary` | 用 PyInstaller 打包成单文件二进制后安装（不依赖系统 Python） |
| `--lang=zh` / `--zh` | 强制中文输出 |
| `--lang=en` / `--en` | 强制英文输出 |
| `--root=<dir>` | 手动指定项目根目录 |
| `-h` / `--help` | 显示帮助 |

**示例**：

```bash
# 用户级安装（推荐）
./install.sh

# 系统级安装
sudo ./install.sh --system

# 打包成单文件二进制
./install.sh --binary

# 中文输出
./install.sh --lang=zh

# 组合使用
sudo ./install.sh --system --binary --lang=zh
```

4. 如果 `~/.local/bin` 不在 `PATH`，按脚本提示加入 shell rc 文件：

```bash
# bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc

# zsh
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc

# fish
fish_add_path ~/.local/bin
```

5. 新开终端，在**任意目录**输入：

```bash
Sucodesuddos          # 英文模式
Sucodesuddos -c       # 中文模式
```

---

### 使用示例（英文模式）

```text
$ Sucodesuddos
==================================================================
  Sucodesuddos Shell v1.3.2
  Project : D:\path\to\DDOS-Attack
  Platform: Windows AMD64
  Mode    : frozen (exe)
==================================================================
[+] Project root: D:\path\to\DDOS-Attack
[*] Type 'help' for commands, 'ls' for project tree, 'exit' to quit.

[Sucodesuddos]> ls
DDOS-Attack/
├── DDOS/
...

[Sucodesuddos]> run 01c
[>] Running: D:\path\to\DDOS-Attack\DDOS\Chinese\DDOS-Attack_01_c.py
（进入 01 的交互界面）

[Sucodesuddos]> run 02e -t 127.0.0.1 -p 8080 -g 0.001 -y
[>] Running: ...\DDOS-Attack_02_e.py
[>] Args: -t 127.0.0.1 -p 8080 -g 0.001 -y

[Sucodesuddos]> help
（显示所有命令和 01-07 各文件使用教程）

[Sucodesuddos]> exit
Bye.
```

---

### 使用示例（中文模式 `-c`）

```text
$ Sucodesuddos -c
==================================================================
  Sucodesuddos Shell v1.3.2
  项目根  : D:\path\to\DDOS-Attack
  平台    : Windows AMD64
  模式    : 已打包 (exe)
==================================================================
[+] 项目根目录: D:\path\to\DDOS-Attack
[*] 输入 'help' 查看命令，'ls' 查看项目树，'exit' 退出。

[Sucodesuddos]> run 01
[>] 正在运行: ...\DDOS\Chinese\DDOS-Attack_01_c.py

[Sucodesuddos]> run 01n
[>] 正在运行: ...\DDOS\Chinese\DDOS-Attack_01_c.py
（非法后缀 → 当前模式语言）

[Sucodesuddos]> run 01e
[>] 正在运行: ...\DDOS\English\DDOS-Attack_01_e.py
（显式 e 永远英文）

[Sucodesuddos]> help
（显示中文帮助和 01-07 各文件使用教程）
```

---

### 命令速查

| 命令 | 说明 |
|------|------|
| `ls` / `list` / `ll` | 显示项目树 |
| `help` | 显示所有命令 + 各文件使用教程（随 shell 语言） |
| `help run` | `run` 子命令帮助 |
| `help cat` | `cat` 子命令帮助 |
| `run <id><lang>` | 按编号运行，如 `run 01c` / `run 01e` |
| `run <id> <lang>` | 空格分隔写法，如 `run 01 c` |
| `run <id><lang> <args...>` | 带参数传参，如 `run 02c -t 1.1.1.1 -p 53 -g 1 -y` |
| `run <filename>` | 按文件名运行 |
| `cat <file>` | 查看源码 |
| `clear` / `cls` | 清屏 |
| `history` / `hist` | 命令历史 |
| `pwd` | 当前目录 + 项目根 |
| `version` / `ver` | 版本信息 |
| `art` | 调用 `Art/print-DDOS.py` 显示 DDOS 艺术字 |
| `selftest` | 环境体检（Python / Java / gcc / 项目文件） |
| `exit` / `quit` / `q` | 退出 |

---

### `run` 的语言参数规则

> **核心规则**：显式 `c` → 中文；显式 `e` → 英文；**省略或非法后缀 → 当前 shell 语言**。

| 写法 | 英文模式 `Sucodesuddos` | 中文模式 `Sucodesuddos -c` | 说明 |
|------|----------------------|---------------------------|------|
| `run 01c` | 中文 | 中文 | 显式 `c` |
| `run 01C` | 中文 | 中文 | 大小写不敏感 |
| `run 01e` | 英文 | 英文 | 显式 `e` |
| `run 01E` | 英文 | 英文 | 大小写不敏感 |
| `run 01` | **英文** | **中文** | 无后缀 → 当前模式 |
| `run 01n` | **英文** | **中文** | 非法后缀 → 当前模式 |
| `run 01x` | **英文** | **中文** | 非法后缀 → 当前模式 |
| `run 01nt` | **英文** | **中文** | 非法后缀 → 当前模式 |
| `run 1c` | 中文 | 中文 | 前导零可省略 |
| `run 01 c` | 中文 | 中文 | 空格分隔写法 |
| `run 01 -t 1.1.1.1 -p 53 -g 1` | **英文** + 参数 | **中文** + 参数 | `-t` 是参数，不是语言 |
| `cat 01` | 英文 | 中文 | 同 `run` 规则 |
| `cat 01n` | 英文 | 中文 | 同 `run` 规则 |

---

### 参数错误规则

| 输入 | 输出 |
|------|------|
| `run`（无参数） | `ERROR: Invalid arguments, type <help> for help` |
| `cat`（无参数） | `ERROR: Invalid arguments, type <help> for help` |
| `help foo`（未知子命令） | `ERROR: Invalid arguments, type <help> for help` |
| `run 99c`（合法格式，文件不存在） | `[!] No matching file: DDOS-Attack_99_c` |

**格式错误 → `ERROR`；格式正确但文件不存在 → `[!] No matching file`**，便于区分。

---

### 命令行启动参数

| 参数 | 说明 |
|------|------|
| `-c` / `--chinese` | 进入中文交互模式 |
| `--root <dir>` | 指定项目根目录（覆盖环境变量和配置文件） |
| `--version` | 显示版本号 |
| `-h` / `--help` | 显示用法帮助（随 `-c` 语言） |

---

### 项目根目录的查找优先级

`Sucodesuddos` 启动时按以下顺序确定项目根目录：

1. `--root <dir>`（命令行参数，最高优先级）
2. `SUCODES_ROOT` 环境变量
3. 配置文件（`install.sh` / `build.bat` 自动写入）
4. exe 所在目录（仅 Windows frozen 模式）
5. 当前工作目录（兜底）

只要前 3 项任一命中，就**无需 `cd` 到项目目录**。

---

### 环境变量与配置文件

| 名称 | 平台 | 说明 |
|------|------|------|
| `SUCODES_ROOT` | Windows / Linux / macOS | 项目根目录路径（可选，覆盖配置文件） |
| 配置文件（Windows） | 用户环境变量 | `build.bat` 自动写入 `SUCODES_ROOT` |
| 配置文件（Linux / macOS） | `~/.local/share/Sucodesuddos/config`（用户级）<br>`/usr/local/share/Sucodesuddos/config`（系统级） | `install.sh` 自动写入 `SUCODES_ROOT=<路径>` |

手动设置（Windows，永久）：

```cmd
setx SUCODES_ROOT "D:\path\to\DDOS-Attack"
```

手动设置（Linux / macOS）：

```bash
export SUCODES_ROOT=/path/to/DDOS-Attack
```

---

### 卸载

**Windows**：

```cmd
REM 1. 删除安装目录
rmdir /s /q "%LOCALAPPDATA%\Sucodesuddos"

REM 2. 从用户 PATH 中移除 %LOCALAPPDATA%\Sucodesuddos（通过系统环境变量 GUI 或 PowerShell）

REM 3. 删除 SUCODES_ROOT（可选）
REG delete HKCU\Environment /v SUCODES_ROOT /f
```

**Linux / macOS**：

```bash
# 用户级安装
rm -rf ~/.local/share/Sucodesuddos
rm -f  ~/.local/bin/Sucodesuddos

# 系统级安装
sudo rm -rf /usr/local/share/Sucodesuddos
sudo rm -f  /usr/local/bin/Sucodesuddos

# 不需要清理环境变量（install.sh 不写环境变量）
```

---

## 环境要求

### Python 版

- **Python 3.6+**（推荐 3.9+）
- 操作系统：Linux、Windows、macOS、Android（Termux）
- 依赖工具：`git` 用于克隆仓库，`figlet` 用于生成艺术字标题（可选）

### Java 版

- **JDK 8+**（推荐 JDK 11+）
- 操作系统：Linux、Windows、macOS
- 依赖工具：`figlet` 用于生成艺术字标题（可选）

### C 语言版（Linux）

- **GCC 4.9+** 或 Clang
- 操作系统：Linux（内核 3.0+ 以支持 `sendmmsg`）
- 依赖工具：`figlet` 用于生成艺术字标题（可选）

### C 语言版（Windows）

- **MinGW-w64** 或 **Microsoft Visual Studio**
- 操作系统：Windows 7+
- 依赖工具：`figlet` 用于生成艺术字标题（可选）

### Sucodesuddos Shell

- **Python 3.8+**（打包 exe 和 `run .py` 均需要）
- **PyInstaller**（`build.bat` / `install.sh --binary` 会自动安装）
- 可选：`javac` / `java` / `gcc`（用于 `run` 编译 `.java` / `.c`）

---

## 命令行参数

所有攻击文件均支持以下通用参数：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `-t, --target` | 目标 IP 地址 | 必填 |
| `-p, --port` | 目标 UDP 端口 | 必填 |
| `-g, --gb` | 总流量（GB） | 必填 |
| `-P, --processes` | 线程数 / 进程数 | 4 |
| `-T, --threads` | 同 `-P` | — |
| `-b, --burst` | 每突发包数 | 50 |
| `-r, --rate` | 速率限制（秒/突发） | 0（不限速） |
| `-d, --duration` | 攻击持续时间（秒） | 0（直到发完） |
| `-s, --src-port` | 源端口基数 | -1（随机） |
| `--size` | 包大小（字节） | 1490 |
| `--random-port` | 随机目标端口 | 关闭 |
| `--log` | 日志文件路径 | 无 |
| `--no-interactive` | 跳过确认 | 关闭 |
| `--max-retries` | 最大重试次数 | 3 |
| `--no-prealloc` | 禁用预分配（C / Java） | 关闭 |
| `-h, --help` | 显示帮助 | — |

---

## 性能对比

| 语言 | 平台 | 关键技术 | 预估 PPS（64 字节包） |
|------|------|----------|----------------------|
| Python | 跨平台 | 多线程 + asyncio | 5 万 ~ 8 万 |
| Java | 跨平台 | 多线程 + NIO | 5 万 ~ 10 万 |
| C (Linux) | Linux | sendmmsg + 多进程 | 30 万 ~ 50 万 |
| C (Windows) | Windows | 多线程 + sendto | 2 万 ~ 5 万 |

> 注：实际 PPS 受 CPU、网卡、内核参数、目标链路影响，以上数据为参考值。测试前建议先运行 `sysctl` 调整内核参数（见 `Sucodesuddos` 启动时的提示）。

---

## 免责声明

- 本工具仅供学习和研究使用。使用者应遵守当地法律法规，不得将本工具用于任何非法用途。作者不对任何滥用行为承担法律责任。

---

## 开源协议

- 本仓库使用 **GPLv3** 作为开源协议。详见 `LICENSE` 文件。

---

## 贡献与反馈

- 欢迎提交 Issue 和 Pull Request。如有建议或问题，请通过 GitHub Issues 联系。

---

## 作者

- **Su-StackTrace**
- GitHub: https://github.com/Su-StackTrace/Su-StackTrace.git
- 邮箱：3805908465@qq.com
