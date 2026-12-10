#!/usr/bin/env python3
# -*- coding: utf-8 -*-


import os
import sys
import shlex
import shutil
import subprocess
import tempfile
import platform
import re

VERSION = "1.3.3"
PROMPT = "[Sucodesuddos]> "

IS_FROZEN = getattr(sys, 'frozen', False)


class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    CYAN = "\033[36m"
    GRAY = "\033[90m"


def _supports_color():
    if os.environ.get("NO_COLOR"):
        return False
    if not sys.stdout.isatty():
        return False
    if os.name == 'nt':
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            return False
    return True


def c(code, text):
    return f"{code}{text}{C.RESET}" if _supports_color() else text


# ==================== i18n messages ====================
MSG = {
    'en': {
        'arg_error': "ERROR: Invalid arguments, type <help> for help",
        'unknown_cmd': "[!] Unknown command: {cmd}",
        'try_help': "[*] Type 'help' for available commands.",
        'internal_err': "[!] Error: {e}",
        'bye': "Bye.",
        'project': "Project",
        'platform_lbl': "Platform",
        'mode_lbl': "Mode",
        'mode_frozen': "frozen (exe)",
        'proj_found': "[+] Project root: {root}",
        'proj_missing': "[!] Project root not detected.",
        'proj_missing_1': "    cd into the DDOS-Attack directory, or set SUCODES_ROOT.",
        'proj_missing_2': "    Example: set SUCODES_ROOT=D:\\path\\to\\DDOS-Attack",
        'proj_missing_3': "    Or run install.sh / build.bat once to record the root automatically.",
        'welcome_hint': "[*] Type 'help' for commands, 'ls' for project tree, 'exit' to quit.",
        'running': "[>] Running: {path}",
        'args': "[>] Args: {args}",
        'exit_ok': "[+] Process exited with code {rc}",
        'exit_err': "[!] Process exited with code {rc}",
        'interrupted': "[!] Interrupted by user.",
        'unsupported_ext': "[!] Unsupported file type: {ext}",
        'no_match': "[!] No matching file: {pattern}",
        'python_missing': "[!] Python not found on PATH.",
        'python_hint': "    Install Python 3.8+ and add it to PATH.",
        'java_missing': "[!] javac or java not found on PATH.",
        'gcc_missing': "[!] gcc not found on PATH.",
        'read_err': "[!] Cannot read file: {e}",
        'no_class': "[!] Cannot find class name in source.",
        'c_win_only': "[!] This C file is Windows-only, cannot run on this platform.",
        'c_linux_only': "[!] This C file is Linux-only, cannot run on Windows.",
        'compile': "[>] {cmd}",
        'execute': "[>] {cmd}",
        'selftest_title': "Environment self-test:",
        'version_mode_script': "Mode     : script",
        'version_mode_frozen': "Mode     : frozen (exe)",
        'version_exe': "Exe path : {path}",
        'cli_help_title': "Sucodesuddos Shell",
        'cli_help_usage': "Usage: Sucodesuddos [-c|--chinese] [--root <dir>] [--version]",
        'cli_help_c': "  -c, --chinese    Start interactive shell in Chinese",
        'cli_help_root': "  --root <dir>     Override project root",
        'cli_help_ver': "  --version        Show version",
        'cli_help_env': "Environment:",
        'cli_help_env_root': "  SUCODES_ROOT     Project root (folder containing DDOS/)",
        'cli_help_tip': "Tip: run install.sh (Linux/macOS) or build.bat (Windows) once",
        'cli_help_tip2': "     to record the project root automatically.",
        'cli_lang': "Language: English (default). Use -c/--chinese for Chinese.",
        'cli_lang_zh': "Language: Chinese (--chinese). Omit -c for English.",
    },
    'zh': {
        'arg_error': "ERROR: 无效参数，输入 <help> 查看帮助",
        'unknown_cmd': "[!] 未知命令: {cmd}",
        'try_help': "[*] 输入 'help' 查看可用命令。",
        'internal_err': "[!] 错误: {e}",
        'bye': "再见。",
        'project': "项目根",
        'platform_lbl': "平台",
        'mode_lbl': "模式",
        'mode_frozen': "已打包 (exe)",
        'proj_found': "[+] 项目根目录: {root}",
        'proj_missing': "[!] 未检测到项目根目录。",
        'proj_missing_1': "    请 cd 到 DDOS-Attack 目录，或设置环境变量 SUCODES_ROOT。",
        'proj_missing_2': "    示例: set SUCODES_ROOT=D:\\path\\to\\DDOS-Attack",
        'proj_missing_3': "    或运行一次 install.sh / build.bat 自动记录项目根。",
        'welcome_hint': "[*] 输入 'help' 查看命令，'ls' 查看项目树，'exit' 退出。",
        'running': "[>] 正在运行: {path}",
        'args': "[>] 参数: {args}",
        'exit_ok': "[+] 进程退出码 {rc}",
        'exit_err': "[!] 进程退出码 {rc}",
        'interrupted': "[!] 已被用户中断。",
        'unsupported_ext': "[!] 不支持的文件类型: {ext}",
        'no_match': "[!] 未找到匹配的文件: {pattern}",
        'python_missing': "[!] PATH 中未找到 Python。",
        'python_hint': "    请安装 Python 3.8+ 并加入 PATH。",
        'java_missing': "[!] PATH 中未找到 javac 或 java。",
        'gcc_missing': "[!] PATH 中未找到 gcc。",
        'read_err': "[!] 无法读取文件: {e}",
        'no_class': "[!] 无法在源码中找到类名。",
        'c_win_only': "[!] 此 C 文件仅支持 Windows，当前平台无法运行。",
        'c_linux_only': "[!] 此 C 文件仅支持 Linux，Windows 上无法运行。",
        'compile': "[>] 编译: {cmd}",
        'execute': "[>] 执行: {cmd}",
        'selftest_title': "环境自检:",
        'version_mode_script': "模式     : 脚本",
        'version_mode_frozen': "模式     : 已打包 (exe)",
        'version_exe': "Exe 路径 : {path}",
        'cli_help_title': "Sucodesuddos Shell",
        'cli_help_usage': "用法: Sucodesuddos [-c|--chinese] [--root <dir>] [--version]",
        'cli_help_c': "  -c, --chinese    进入中文交互模式",
        'cli_help_root': "  --root <dir>     指定项目根目录",
        'cli_help_ver': "  --version        显示版本",
        'cli_help_env': "环境变量:",
        'cli_help_env_root': "  SUCODES_ROOT     项目根目录（包含 DDOS/ 的目录）",
        'cli_help_tip': "提示: 运行一次 install.sh（Linux/macOS）或 build.bat（Windows）",
        'cli_help_tip2': "      即可自动记录项目根目录。",
        'cli_lang': "语言: 英文（默认）。用 -c/--chinese 切换中文。",
        'cli_lang_zh': "语言: 中文（--chinese）。省略 -c 则为英文。",
    }
}


# ==================== Config file reader ====================
def _load_config_root():
    # Read project root from install.sh / build.bat generated config
    candidates = [
        os.path.expanduser("~/.local/share/Sucodesuddos/config"),
        "/usr/local/share/Sucodesuddos/config",
        os.path.expanduser("~/.config/Sucodesuddos/config"),
    ]
    for cfg_path in candidates:
        try:
            if not os.path.isfile(cfg_path):
                continue
            with open(cfg_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("#") or not line:
                        continue
                    if line.startswith("SUCODES_ROOT="):
                        root = line[len("SUCODES_ROOT="):].strip()
                        if root and os.path.isdir(root):
                            return root
        except OSError:
            continue
    return None


class SucodesuddosShell:
    def __init__(self, start_dir=None, lang='en'):
        self.lang = lang
        self.start_dir = start_dir or os.getcwd()
        self.project_root = self._find_project_root()
        self.running = True
        self.history = []
        self._setup_readline()

    def t(self, key, **kw):
        table = MSG.get(self.lang, MSG['en'])
        text = table.get(key, MSG['en'].get(key, key))
        return text.format(**kw) if kw else text

    def arg_error(self):
        print(c(C.RED, self.t('arg_error')))

    def _find_project_root(self):
        d = self.start_dir
        for _ in range(10):
            if os.path.isdir(os.path.join(d, "DDOS")):
                return d
            parent = os.path.dirname(d)
            if parent == d:
                break
            d = parent

        if IS_FROZEN:
            d = os.path.dirname(os.path.abspath(sys.executable))
            for _ in range(10):
                if os.path.isdir(os.path.join(d, "DDOS")):
                    return d
                parent = os.path.dirname(d)
                if parent == d:
                    break
                d = parent
        return None

    def _setup_readline(self):
        try:
            import readline
        except ImportError:
            return
        commands = ['ls', 'list', 'help', 'run', 'cat', 'clear', 'cls',
                    'exit', 'quit', 'q', 'history', 'pwd', 'version',
                    'art', 'selftest']

        def completer(text, state):
            matches = [cmd for cmd in commands if cmd.startswith(text)]
            return matches[state] if state < len(matches) else None

        readline.set_completer(completer)
        try:
            readline.parse_and_bind("tab: complete")
        except Exception:
            pass

    # ---------- welcome / loop ----------
    def print_welcome(self):
        print(c(C.CYAN, "=" * 66))
        print(c(C.CYAN, f"  Sucodesuddos Shell v{VERSION}"))
        print(c(C.CYAN, f"  {self.t('project'):8s}: {self.project_root or '(not detected)'}"))
        print(c(C.CYAN, f"  {self.t('platform_lbl'):8s}: {platform.system()} {platform.machine()}"))
        if IS_FROZEN:
            print(c(C.CYAN, f"  {self.t('mode_lbl'):8s}: {self.t('mode_frozen')}"))
        print(c(C.CYAN, "=" * 66))
        if self.project_root:
            print(c(C.GREEN, self.t('proj_found', root=self.project_root)))
        else:
            print(c(C.YELLOW, self.t('proj_missing')))
            print(c(C.YELLOW, self.t('proj_missing_1')))
            print(c(C.YELLOW, self.t('proj_missing_2')))
            print(c(C.YELLOW, self.t('proj_missing_3')))
        print(c(C.GRAY, self.t('welcome_hint')))
        print()

    def run(self):
        self.print_welcome()
        while self.running:
            try:
                line = input(PROMPT)
            except KeyboardInterrupt:
                print()
                continue
            except EOFError:
                print()
                break
            line = line.strip()
            if not line:
                continue
            self.history.append(line)
            try:
                self.dispatch(line)
            except Exception as e:
                print(c(C.RED, self.t('internal_err', e=e)))
        print(c(C.GRAY, self.t('bye')))

    def dispatch(self, line):
        try:
            parts = shlex.split(line)
        except ValueError:
            parts = line.split()
        if not parts:
            return
        cmd = parts[0].lower()
        args = parts[1:]
        handlers = {
            'ls': self.cmd_ls, 'list': self.cmd_ls, 'll': self.cmd_ls,
            'help': self.cmd_help, '?': self.cmd_help,
            'run': self.cmd_run, 'exec': self.cmd_run,
            'cat': self.cmd_cat,
            'clear': self.cmd_clear, 'cls': self.cmd_clear,
            'exit': self.cmd_exit, 'quit': self.cmd_exit, 'q': self.cmd_exit,
            'history': self.cmd_history, 'hist': self.cmd_history,
            'pwd': self.cmd_pwd,
            'version': self.cmd_version, 'ver': self.cmd_version,
            'art': self.cmd_art,
            'selftest': self.cmd_selftest,
        }
        if cmd in handlers:
            handlers[cmd](args)
        else:
            print(c(C.RED, self.t('unknown_cmd', cmd=cmd)))
            print(c(C.GRAY, self.t('try_help')))

    # ---------- ls (bilingual) ----------
    def cmd_ls(self, args):
        if self.lang == 'zh':
            print("""DDOS-Attack/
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
└── LICENSE                          → 开源许可（GPLv3）""")
        else:
            print("""DDOS-Attack/
├── DDOS/
│   ├── Chinese/
│   │   ├── DDOS-Attack_01_c.py      → Attack code file (full version), Chinese
│   │   ├── DDOS-Attack_02_c.py      → Quick version (pure CLI, no ASCII art), Chinese
│   │   ├── DDOS-Attack_03_c.py      → Source-IP spoofing version (requires ROOT), Chinese
│   │   ├── DDOS-Attack_04_c.py      → Minecraft Java fake-player attack, Chinese
│   │   ├── DDOS-Attack_05_c.c       → C language version, Windows only, Chinese
│   │   ├── DDOS-Attack_06_c.java    → Java version, Chinese
│   │   └── DDOS-Attack_07_c.c       → C language version, Linux only, Chinese
│   └── English/
│       ├── DDOS-Attack_01_e.py      → Attack code file (full version), English
│       ├── DDOS-Attack_02_e.py      → Quick version (pure CLI, no ASCII art), English
│       ├── DDOS-Attack_03_e.py      → Source-IP spoofing version (requires ROOT), English
│       ├── DDOS-Attack_04_e.py      → Minecraft Java fake-player attack, English
│       ├── DDOS-Attack_05_e.c       → C language version, Windows only, English
│       ├── DDOS-Attack_06_e.java    → Java version, English
│       └── DDOS-Attack_07_e.c       → C language version, Linux only, English
├── Launcher/
│   ├── LauncherWindows.bat          → Windows run file (auto-installs deps and selects a file to run)
│   └── LauncherLinux                → Linux run file (auto-installs deps and selects a file to run)
├── Art/
│   ├── Figlet_DDOS-Attack           → figlet font preview (DDOS-Attack)
│   ├── Figlet_AttackStarting        → figlet font preview (Attack Starting)
│   └── print-DDOS.py                → DDOS font preview (ALL)
├── Sucodesuddos.py                  → Interactive shell (Python source)
├── build.bat                        → Package + install Sucodesuddos.exe (Windows one-click)
├── install.sh                       → Install Sucodesuddos (Linux / macOS one-click)
├── README-Chinese.md                → Chinese introduction
├── README.md                        → English introduction
└── LICENSE                          → Open source license (GPLv3)""")

    # ---------- help ----------
    def cmd_help(self, args):
        if args:
            topic = args[0].lower()
            if topic == 'run':
                return self._help_run()
            if topic == 'cat':
                return self._help_cat()
            self.arg_error()
            return
        if self.lang == 'zh':
            self._help_main_zh()
        else:
            self._help_main_en()

    def _help_run(self):
        if self.lang == 'zh':
            print(c(C.CYAN, "run - 运行目标文件"))
            print()
            print("  run <编号><语言>                例: run 01c  或  run 01e")
            print("  run <编号> <语言>               例: run 01 c  或  run 01 e")
            print("  run <编号><语言> <参数...>      例: run 02c -t 1.1.1.1 -p 53 -g 1 -y")
            print("  run <文件名>                    例: run DDOS-Attack_01_c.py")
            print()
            print("  <编号>   : 01 - 07（前导零可省略: '1c' == '01c'）")
            print("  <语言>   : c = 中文，e = 英文")
            print("             省略或非法后缀时，自动使用当前交互模式的语言")
            print("             （中文模式 → 中文；英文模式 → 英文）")
            print()
            print("  示例（中文模式）:")
            print("    run 01c                        -> 中文完整版 UDP 洪水")
            print("    run 01e                        -> 英文完整版 UDP 洪水")
            print("    run 01                         -> 中文（当前模式）")
            print("    run 01n                        -> 中文（非法后缀 → 当前模式）")
            print("    run 02 -t 1.1.1.1 -p 53 -g 1  -> 中文 + 参数")
            print()
            print("  .py   -> python3")
            print("  .java -> javac + java（临时目录，自动清理）")
            print("  .c    -> gcc + 运行（临时目录，自动清理）")
        else:
            print(c(C.CYAN, "run - launch a target file"))
            print()
            print("  run <id><lang>                  e.g. run 01c  or  run 01e")
            print("  run <id> <lang>                 e.g. run 01 c  or  run 01 e")
            print("  run <id><lang> <args...>        e.g. run 02c -t 1.1.1.1 -p 53 -g 1 -y")
            print("  run <filename>                  e.g. run DDOS-Attack_01_c.py")
            print()
            print("  <id>   : 01 - 07 (leading zero optional: '1c' == '01c')")
            print("  <lang> : c = Chinese, e = English")
            print("           when omitted or invalid, uses the current shell language")
            print("           (Chinese mode -> Chinese; English mode -> English)")
            print()
            print("  Examples (English mode):")
            print("    run 01c                        -> Chinese, full UDP flood")
            print("    run 01e                        -> English, full UDP flood")
            print("    run 01                         -> English (current mode)")
            print("    run 01n                        -> English (invalid suffix -> current mode)")
            print("    run 02 -t 1.1.1.1 -p 53 -g 1  -> English with args")
            print()
            print("  .py   -> python3")
            print("  .java -> javac + java (temp dir, auto cleaned)")
            print("  .c    -> gcc + run (temp dir, auto cleaned)")

    def _help_cat(self):
        if self.lang == 'zh':
            print(c(C.CYAN, "cat - 查看文件内容"))
            print("  cat 01c              例: DDOS-Attack_01_c.py")
            print("  cat 01 c             同上")
            print("  cat 01               当前模式的语言")
            print("  cat DDOS-Attack_01_c.py")
        else:
            print(c(C.CYAN, "cat - show file content"))
            print("  cat 01c              e.g. DDOS-Attack_01_c.py")
            print("  cat 01 c             same")
            print("  cat 01               current shell language")
            print("  cat DDOS-Attack_01_c.py")

    def _help_main_en(self):
        print(c(C.BOLD, "=" * 66))
        print(c(C.BOLD, "  Sucodesuddos Shell - Help"))
        print(c(C.BOLD, "=" * 66))
        print()
        print(c(C.CYAN, "Commands:"))
        print("  ls, list, ll      Show project tree")
        print("  help, ?           Show this help")
        print("  help run          Show 'run' help")
        print("  help cat          Show 'cat' help")
        print("  run <id><lang>    Run target by ID + language (c/e)")
        print("  run <file>        Run target by filename")
        print("  cat <file>        Show file content")
        print("  clear, cls        Clear screen")
        print("  history, hist     Show command history")
        print("  pwd               Show current directory and project root")
        print("  version, ver      Show version info")
        print("  art               Show DDOS ASCII art (Art/print-DDOS.py)")
        print("  selftest          Check environment and dependencies")
        print("  exit, quit, q     Exit shell")
        print()
        print(c(C.GRAY, "  All tools are for authorized isolated lab environments only."))

    def _help_main_zh(self):
        print(c(C.BOLD, "=" * 66))
        print(c(C.BOLD, "  Sucodesuddos Shell - 帮助"))
        print(c(C.BOLD, "=" * 66))
        print()
        print(c(C.CYAN, "命令:"))
        print("  ls, list, ll      显示项目树")
        print("  help, ?           显示本帮助")
        print("  help run          显示 'run' 帮助")
        print("  help cat          显示 'cat' 帮助")
        print("  run <编号><语言>  按编号+语言运行（c/e）")
        print("  run <文件名>      按文件名运行")
        print("  cat <文件>        查看文件内容")
        print("  clear, cls        清屏")
        print("  history, hist     显示命令历史")
        print("  pwd               显示当前目录和项目根")
        print("  version, ver      显示版本")
        print("  art               显示 DDOS 艺术字（Art/print-DDOS.py）")
        print("  selftest          环境自检")
        print("  exit, quit, q     退出 shell")
        print()
        print(c(C.GRAY, "  所有工具仅限授权的隔离实验环境使用。"))

    # ---------- run ----------
    def cmd_run(self, args):
        if not args:
            self.arg_error()
            return
        if self.project_root is None:
            print(c(C.RED, self.t('proj_missing')))
            print(c(C.GRAY, self.t('proj_missing_1')))
            return
        target, prog_args = self._resolve_target(args)
        if target is None:
            return
        ext = os.path.splitext(target)[1].lower()
        print(c(C.GRAY, self.t('running', path=target)))
        if prog_args:
            print(c(C.GRAY, self.t('args', args=' '.join(prog_args))))
        try:
            if ext == '.py':
                rc = self._run_python(target, prog_args)
            elif ext == '.java':
                rc = self._run_java(target, prog_args)
            elif ext == '.c':
                rc = self._run_c(target, prog_args)
            else:
                print(c(C.RED, self.t('unsupported_ext', ext=ext)))
                return
            if rc == 0:
                print(c(C.GREEN, self.t('exit_ok', rc=rc)))
            else:
                print(c(C.RED, self.t('exit_err', rc=rc)))
        except KeyboardInterrupt:
            print()
            print(c(C.YELLOW, self.t('interrupted')))

    def _default_lang(self):
        return 'c' if self.lang == 'zh' else 'e'

    def _resolve_target(self, args):
        # Form 1: digits + alphabetic suffix (01c / 01e / 01n / 01x)
        m = re.match(r'^(\d+)([a-zA-Z]+)$', args[0])
        if m:
            id_str = f"{int(m.group(1)):02d}"
            suffix = m.group(2).lower()
            if suffix == 'c':
                lang = 'c'
            elif suffix == 'e':
                lang = 'e'
            else:
                lang = self._default_lang()
            file_name = f"DDOS-Attack_{id_str}_{lang}"
            return self._find_target(file_name), args[1:]

        # Form 2: pure digits (01 / 1)
        if args[0].isdigit():
            id_str = f"{int(args[0]):02d}"
            if len(args) >= 2 and args[1].lower() in ('c', 'e'):
                lang = args[1].lower()
                file_name = f"DDOS-Attack_{id_str}_{lang}"
                return self._find_target(file_name), args[2:]
            file_name = f"DDOS-Attack_{id_str}_{self._default_lang()}"
            return self._find_target(file_name), args[1:]

        # Form 3: filename
        return self._find_target(args[0]), args[1:]

    def _find_target(self, pattern):
        if os.path.isfile(pattern):
            return pattern
        for lang in ('Chinese', 'English'):
            d = os.path.join(self.project_root, 'DDOS', lang)
            if not os.path.isdir(d):
                continue
            matches = sorted(f for f in os.listdir(d) if pattern in f)
            if matches:
                return os.path.join(d, matches[0])
        print(c(C.RED, self.t('no_match', pattern=pattern)))
        return None

    # ---------- runtime helpers ----------
    def _find_python(self):
        if not IS_FROZEN:
            for name in ('python3', 'python'):
                if shutil.which(name):
                    return name
            return None
        for name in ('python3', 'python', 'py'):
            path = shutil.which(name)
            if path:
                return path
        return None

    def _subprocess_env(self):
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'
        return env

    def _run_python(self, path, args):
        py = self._find_python()
        if py is None:
            print(c(C.RED, self.t('python_missing')))
            print(c(C.GRAY, self.t('python_hint')))
            return 1
        cmd = [py]
        if os.path.basename(py).lower() in ('py', 'py.exe'):
            cmd.append('-3')
        cmd += [path] + args
        return subprocess.call(cmd, env=self._subprocess_env())

    def _run_java(self, path, args):
        javac = shutil.which('javac')
        java = shutil.which('java')
        if not javac or not java:
            print(c(C.RED, self.t('java_missing')))
            return 1
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except OSError as e:
            print(c(C.RED, self.t('read_err', e=e)))
            return 1
        m = re.search(r'\bpublic\s+(?:final\s+)?class\s+(\w+)', content) or \
            re.search(r'\bclass\s+(\w+)', content)
        if not m:
            print(c(C.RED, self.t('no_class')))
            return 1
        class_name = m.group(1)
        tmpdir = tempfile.mkdtemp(prefix='sucodes_')
        try:
            tmp_src = os.path.join(tmpdir, class_name + '.java')
            shutil.copy2(path, tmp_src)
            print(c(C.GRAY, self.t('compile', cmd=f"javac {class_name}.java")))
            rc = subprocess.call([javac, tmp_src], env=self._subprocess_env())
            if rc != 0:
                return rc
            print(c(C.GRAY, self.t('execute',
                                   cmd=(f"java {class_name} {' '.join(args)}").rstrip())))
            return subprocess.call([java, '-cp', tmpdir, class_name] + args,
                                   env=self._subprocess_env())
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def _run_c(self, path, args):
        gcc = shutil.which('gcc')
        if not gcc:
            print(c(C.RED, self.t('gcc_missing')))
            return 1
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except OSError as e:
            print(c(C.RED, self.t('read_err', e=e)))
            return 1
        is_win = bool(re.search(r'#include\s*[<"](windows\.h|winsock2\.h)', content))
        is_linux = bool(re.search(r'#include\s*[<"](sys/socket\.h|pthread\.h|netinet/in\.h)', content))
        if is_win and not is_linux and platform.system() != 'Windows':
            print(c(C.RED, self.t('c_win_only')))
            return 1
        if is_linux and not is_win and platform.system() == 'Windows':
            print(c(C.RED, self.t('c_linux_only')))
            return 1
        tmpdir = tempfile.mkdtemp(prefix='sucodes_')
        try:
            exe_name = 'udp_flood' + ('.exe' if os.name == 'nt' else '')
            exe_path = os.path.join(tmpdir, exe_name)
            cmd = [gcc, '-O3']
            if is_linux:
                cmd.append('-pthread')
            cmd += ['-o', exe_path, path]
            if is_win:
                cmd.append('-lws2_32')
            print(c(C.GRAY, self.t('compile', cmd=' '.join(cmd))))
            rc = subprocess.call(cmd, env=self._subprocess_env())
            if rc != 0:
                return rc
            print(c(C.GRAY, self.t('execute',
                                   cmd=(f"{exe_path} {' '.join(args)}").rstrip())))
            return subprocess.call([exe_path] + args, env=self._subprocess_env())
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # ---------- misc commands ----------
    def cmd_cat(self, args):
        if not args:
            self.arg_error()
            return
        target, _ = self._resolve_target(args)
        if target is None:
            return
        try:
            with open(target, 'r', encoding='utf-8', errors='replace') as f:
                for line in f:
                    print(line.rstrip('\n'))
        except OSError as e:
            print(c(C.RED, self.t('read_err', e=e)))

    def cmd_clear(self, args):
        os.system('cls' if os.name == 'nt' else 'clear')

    def cmd_exit(self, args):
        self.running = False

    def cmd_history(self, args):
        for i, h in enumerate(self.history, 1):
            print(f"  {i:3d}  {h}")

    def cmd_pwd(self, args):
        print(os.getcwd())
        if self.project_root:
            print(c(C.GRAY, f"[root] {self.project_root}"))

    def cmd_version(self, args):
        print(f"Sucodesuddos Shell v{VERSION}")
        print(f"Python   : {sys.version.split()[0]}")
        print(f"Platform : {platform.platform()}")
        if IS_FROZEN:
            print(self.t('version_mode_frozen'))
            print(self.t('version_exe', path=sys.executable))
        else:
            print(self.t('version_mode_script'))

    def cmd_art(self, args):
        if self.project_root is None:
            print(c(C.RED, self.t('proj_missing')))
            return
        art = os.path.join(self.project_root, 'Art', 'print-DDOS.py')
        if not os.path.isfile(art):
            print(c(C.RED, self.t('read_err', e=art)))
            return
        py = self._find_python()
        if py is None:
            print(c(C.RED, self.t('python_missing')))
            return
        cmd = [py]
        if os.path.basename(py).lower() in ('py', 'py.exe'):
            cmd.append('-3')
        cmd.append(art)
        subprocess.call(cmd, env=self._subprocess_env())

    def cmd_selftest(self, args):
        print(c(C.BOLD, self.t('selftest_title')))
        checks = []
        py = self._find_python()
        checks.append(("Python", py, py is not None))
        checks.append(("javac", shutil.which('javac'), shutil.which('javac') is not None))
        checks.append(("java", shutil.which('java'), shutil.which('java') is not None))
        checks.append(("gcc", shutil.which('gcc'), shutil.which('gcc') is not None))
        proj_label = self.t('project')
        checks.append((proj_label, self.project_root, self.project_root is not None))
        if self.project_root:
            art = os.path.join(self.project_root, 'Art', 'print-DDOS.py')
            checks.append(("print-DDOS.py", art, os.path.isfile(art)))
            for f in ('DDOS-Attack_01_c.py', 'DDOS-Attack_02_c.py',
                      'DDOS-Attack_06_c.java', 'DDOS-Attack_07_c.c'):
                p = os.path.join(self.project_root, 'DDOS', 'Chinese', f)
                checks.append((f, p, os.path.isfile(p)))
        for name, val, ok in checks:
            mark = c(C.GREEN, "[OK]") if ok else c(C.RED, "[--]")
            print(f"  {mark} {name:24s} {val or ''}")


def _print_cli_help(lang):
    m = MSG[lang]
    print(m['cli_help_title'])
    print(m['cli_help_usage'])
    print()
    print(m['cli_help_c'])
    print(m['cli_help_root'])
    print(m['cli_help_ver'])
    print()
    print(m['cli_help_env'])
    print(m['cli_help_env_root'])
    print()
    print(m['cli_help_tip'])
    print(m['cli_help_tip2'])
    print()
    print(m['cli_lang_zh'] if lang == 'zh' else m['cli_lang'])


def main():
    # Start directory priority:
    #   1. --root <dir>
    #   2. SUCODES_ROOT env var
    #   3. install.sh / build.bat generated config file
    #   4. exe directory (frozen mode only)
    #   5. cwd
    args = sys.argv[1:]
    shell_lang = 'en'

    while args and args[0] in ('-c', '--chinese'):
        shell_lang = 'zh'
        args = args[1:]

    if args and args[0] in ('--help', '-h'):
        _print_cli_help(shell_lang)
        return 0

    if args and args[0] == '--version':
        print(VERSION)
        return 0

    if args and args[0] == '--root' and len(args) >= 2:
        start_dir = args[1]
    else:
        start_dir = os.getcwd()

        env_root = os.environ.get("SUCODES_ROOT")
        cfg_root = _load_config_root()

        if env_root and os.path.isdir(env_root):
            start_dir = env_root
        elif cfg_root:
            start_dir = cfg_root
        elif IS_FROZEN:
            exe_dir = os.path.dirname(os.path.abspath(sys.executable))
            if os.path.isdir(os.path.join(exe_dir, "DDOS")):
                start_dir = exe_dir

    shell = SucodesuddosShell(start_dir=start_dir, lang=shell_lang)
    try:
        shell.run()
    except KeyboardInterrupt:
        print()
        print(c(C.GRAY, MSG[shell_lang]['bye']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
