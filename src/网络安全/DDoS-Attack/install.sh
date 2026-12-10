#!/usr/bin/env bash

set -e

# ---------- 0. Language detection ----------
LANG_MODE="auto"
SYSTEM_INSTALL=0
BINARY_MODE=0
ROOT_OVERRIDE=""

for arg in "$@"; do
    case "$arg" in
        --system|-s)      SYSTEM_INSTALL=1 ;;
        --binary|-b)      BINARY_MODE=1 ;;
        --lang=zh|--zh)   LANG_MODE="zh" ;;
        --lang=en|--en)   LANG_MODE="en" ;;
        --root=*)         ROOT_OVERRIDE="${arg#--root=}" ;;
        -h|--help)        LANG_MODE="${LANG_MODE}" ; HELP=1 ;;
        *)
            echo "[!] Unknown argument: $arg"
            exit 1
            ;;
    esac
done

if [ "$LANG_MODE" = "auto" ]; then
    env_lang="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}"
    case "$env_lang" in
        zh*|*zh_CN*|*zh_TW*|*zh_HK*|*zh_SG*) LANG_MODE="zh" ;;
        *) LANG_MODE="en" ;;
    esac
fi

# msg <en> <zh>
msg() {
    if [ "$LANG_MODE" = "zh" ]; then
        printf '%s\n' "$2"
    else
        printf '%s\n' "$1"
    fi
}

# msg_err <en> <zh>  (to stderr)
msg_err() {
    if [ "$LANG_MODE" = "zh" ]; then
        printf '%s\n' "$2" >&2
    else
        printf '%s\n' "$1" >&2
    fi
}

# ---------- Help ----------
if [ "${HELP:-0}" -eq 1 ]; then
    if [ "$LANG_MODE" = "zh" ]; then
        cat <<'HELP_ZH'
Sucodesuddos 安装脚本（Linux / macOS）

用法:
  ./install.sh [选项]

选项:
  -s, --system       安装到 /usr/local（需要 sudo）
  -b, --binary       用 PyInstaller 打包成单文件二进制后安装
  --lang=zh|--zh     强制中文输出
  --lang=en|--en     强制英文输出
  --root=<dir>       手动指定项目根目录（默认: 本脚本所在目录）
  -h, --help         显示本帮助

默认安装位置:
  用户级: ~/.local/share/Sucodesuddos/ + ~/.local/bin/Sucodesuddos
  系统级: /usr/local/share/Sucodesuddos/ + /usr/local/bin/Sucodesuddos

项目根路径会写入 config 文件，之后可在任意目录直接运行 Sucodesuddos。
HELP_ZH
    else
        cat <<'HELP_EN'
Sucodesuddos installer (Linux / macOS)

Usage:
  ./install.sh [options]

Options:
  -s, --system       Install to /usr/local (requires sudo)
  -b, --binary       Build single-file binary with PyInstaller
  --lang=zh|--zh     Force Chinese output
  --lang=en|--en     Force English output
  --root=<dir>       Override project root (default: this script's directory)
  -h, --help         Show this help

Default install locations:
  User:   ~/.local/share/Sucodesuddos/ + ~/.local/bin/Sucodesuddos
  System: /usr/local/share/Sucodesuddos/ + /usr/local/bin/Sucodesuddos

The project root is recorded in a config file, so you can launch Sucodesuddos
from any directory afterwards.
HELP_EN
    fi
    exit 0
fi

# ---------- 1. Locate Sucodesuddos.py ----------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="$SCRIPT_DIR/Sucodesuddos.py"

if [ -n "$ROOT_OVERRIDE" ] && [ -d "$ROOT_OVERRIDE" ]; then
    PROJECT_ROOT="$ROOT_OVERRIDE"
    TARGET="$PROJECT_ROOT/Sucodesuddos.py"
else
    PROJECT_ROOT="$SCRIPT_DIR"
fi

if [ ! -f "$TARGET" ]; then
    msg_err "[!] Sucodesuddos.py not found in $PROJECT_ROOT" \
            "[!] 在 $PROJECT_ROOT 中未找到 Sucodesuddos.py"
    msg_err "    Place install.sh next to Sucodesuddos.py and retry." \
            "    请把 install.sh 放在 Sucodesuddos.py 同目录后重试。"
    exit 1
fi
msg "[+] Source: $TARGET" "[+] 源文件: $TARGET"
msg "[+] Project root: $PROJECT_ROOT" "[+] 项目根目录: $PROJECT_ROOT"

# ---------- 2. Find Python ----------
PY=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PY="$(command -v "$candidate")"
        break
    fi
done

if [ -z "$PY" ]; then
    msg_err "[!] Python not found. Install Python 3.8+ first." \
            "[!] 未找到 Python，请先安装 Python 3.8+。"
    if [ "$LANG_MODE" = "zh" ]; then
        echo "    Debian/Ubuntu: sudo apt install python3"
        echo "    Fedora/RHEL:   sudo dnf install python3"
        echo "    Arch:          sudo pacman -S python"
        echo "    macOS:         brew install python3"
    else
        echo "    Debian/Ubuntu: sudo apt install python3"
        echo "    Fedora/RHEL:   sudo dnf install python3"
        echo "    Arch:          sudo pacman -S python"
        echo "    macOS:         brew install python3"
    fi
    exit 1
fi
msg "[+] Python: $PY" "[+] Python: $PY"

# ---------- 3. Determine install directories ----------
if [ "$SYSTEM_INSTALL" -eq 1 ]; then
    if [ "$(id -u)" -ne 0 ]; then
        msg_err "[!] --system requires root. Re-run with: sudo $0 --system" \
                "[!] --system 需要 root，请用: sudo $0 --system"
        exit 1
    fi
    INSTALL_DIR="/usr/local/share/Sucodesuddos"
    BIN_DIR="/usr/local/bin"
    msg "[*] System install: $INSTALL_DIR" "[*] 系统级安装: $INSTALL_DIR"
else
    INSTALL_DIR="$HOME/.local/share/Sucodesuddos"
    BIN_DIR="$HOME/.local/bin"
    msg "[*] User install: $INSTALL_DIR" "[*] 用户级安装: $INSTALL_DIR"
fi

mkdir -p "$INSTALL_DIR"
mkdir -p "$BIN_DIR"

# ---------- 4. Binary mode (PyInstaller) ----------
if [ "$BINARY_MODE" -eq 1 ]; then
    msg "[*] Binary mode: checking PyInstaller..." \
        "[*] 二进制模式: 检查 PyInstaller..."
    if ! "$PY" -c "import PyInstaller" >/dev/null 2>&1; then
        msg "[*] Installing PyInstaller..." "[*] 正在安装 PyInstaller..."
        "$PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
        "$PY" -m pip install pyinstaller
        if [ $? -ne 0 ]; then
            msg_err "[!] Failed to install PyInstaller" "[!] PyInstaller 安装失败"
            exit 1
        fi
    fi
    msg "[+] PyInstaller ready" "[+] PyInstaller 就绪"

    msg "[*] Building single-file binary (this may take 30-60s)..." \
        "[*] 正在打包单文件二进制（约 30-60 秒）..."
    BUILD_TMP="$(mktemp -d)"
    cp "$TARGET" "$BUILD_TMP/Sucodesuddos.py"
    pushd "$BUILD_TMP" >/dev/null
    "$PY" -m PyInstaller --onefile --console --name Sucodesuddos \
        --clean --noconfirm Sucodesuddos.py >/dev/null 2>&1
    BUILD_RC=$?
    popd >/dev/null

    if [ $BUILD_RC -ne 0 ] || [ ! -f "$BUILD_TMP/dist/Sucodesuddos" ]; then
        msg_err "[!] Build failed" "[!] 打包失败"
        rm -rf "$BUILD_TMP"
        exit 1
    fi

    cp "$BUILD_TMP/dist/Sucodesuddos" "$INSTALL_DIR/Sucodesuddos"
    chmod +x "$INSTALL_DIR/Sucodesuddos"
    rm -rf "$BUILD_TMP"
    msg "[+] Binary installed: $INSTALL_DIR/Sucodesuddos" \
        "[+] 二进制已安装: $INSTALL_DIR/Sucodesuddos"

    # In binary mode, wrapper is a thin symlink to the binary
    ln -sf "$INSTALL_DIR/Sucodesuddos" "$BIN_DIR/Sucodesuddos"
else
    # ---------- 5. Copy Python source ----------
    cp "$TARGET" "$INSTALL_DIR/Sucodesuddos.py"
    chmod +x "$INSTALL_DIR/Sucodesuddos.py"
    msg "[+] Installed source: $INSTALL_DIR/Sucodesuddos.py" \
        "[+] 源码已安装: $INSTALL_DIR/Sucodesuddos.py"

    # ---------- 6. Create wrapper ----------
    WRAPPER="$BIN_DIR/Sucodesuddos"
    cat > "$WRAPPER" <<EOF
#!/usr/bin/env bash
# Auto-generated wrapper for Sucodesuddos
exec "$PY" "$INSTALL_DIR/Sucodesuddos.py" "\$@"
EOF
    chmod +x "$WRAPPER"
    msg "[+] Wrapper: $WRAPPER" "[+] 启动器: $WRAPPER"
fi

# ---------- 7. Write config (project root) ----------
CONFIG_FILE="$INSTALL_DIR/config"
cat > "$CONFIG_FILE" <<EOF
# Auto-generated by Sucodesuddos install.sh
# Change this path if you move the project, or re-run install.sh.
SUCODES_ROOT=$PROJECT_ROOT
EOF
chmod 644 "$CONFIG_FILE"
msg "[+] Config: $CONFIG_FILE" "[+] 配置文件: $CONFIG_FILE"
msg "    SUCODES_ROOT=$PROJECT_ROOT" "    SUCODES_ROOT=$PROJECT_ROOT"

# ---------- 8. Check PATH ----------
PATH_OK=0
case ":$PATH:" in
    *":$BIN_DIR:"*) PATH_OK=1 ;;
esac

if [ "$PATH_OK" -eq 1 ]; then
    msg "[+] $BIN_DIR is already in PATH." "[+] $BIN_DIR 已在 PATH 中。"
else
    echo ""
    msg_err "[!] $BIN_DIR is NOT in your PATH." \
            "[!] $BIN_DIR 不在 PATH 中。"
    if [ "$LANG_MODE" = "zh" ]; then
        echo "    请把以下内容加入你的 shell rc 文件:"
        echo "      export PATH=\"$BIN_DIR:\$PATH\""
        echo ""
        echo "    常见 rc 文件:"
        echo "      bash  : ~/.bashrc"
        echo "      zsh   : ~/.zshrc"
        echo "      fish  : ~/.config/fish/config.fish  (使用: fish_add_path $BIN_DIR)"
    else
        echo "    Add this line to your shell rc file:"
        echo "      export PATH=\"$BIN_DIR:\$PATH\""
        echo ""
        echo "    Common rc files:"
        echo "      bash  : ~/.bashrc"
        echo "      zsh   : ~/.zshrc"
        echo "      fish  : ~/.config/fish/config.fish  (use: fish_add_path $BIN_DIR)"
    fi
    echo ""
fi

# ---------- 9. Done ----------
echo ""
msg "================================================================" \
    "================================================================"
if [ "$LANG_MODE" = "zh" ]; then
    echo " 安装完成！"
    echo ""
    echo " 下一步:"
    if [ "$PATH_OK" -eq 0 ]; then
        echo "   1. 把 $BIN_DIR 加入 PATH（见上方提示）"
        echo "   2. 打开新终端"
        echo "   3. 输入: Sucodesuddos"
    else
        echo "   1. 打开新终端"
        echo "   2. 输入: Sucodesuddos"
    fi
    echo ""
    echo " 项目根目录已记录为:"
    echo "   $PROJECT_ROOT"
    echo " 之后无需 cd，任意目录直接输入 Sucodesuddos 即可。"
    echo ""
    echo " 常用命令:"
    echo "   Sucodesuddos                英文模式"
    echo "   Sucodesuddos -c             中文模式"
    echo "   Sucodesuddos --root <dir>   临时指定其他项目"
else
    echo " Done!"
    echo ""
    echo " Next steps:"
    if [ "$PATH_OK" -eq 0 ]; then
        echo "   1. Add $BIN_DIR to PATH (see message above)"
        echo "   2. Open a new terminal"
        echo "   3. Type: Sucodesuddos"
    else
        echo "   1. Open a new terminal"
        echo "   2. Type: Sucodesuddos"
    fi
    echo ""
    echo " Project root recorded as:"
    echo "   $PROJECT_ROOT"
    echo " You do NOT need to cd anymore."
    echo ""
    echo " Common commands:"
    echo "   Sucodesuddos                English mode"
    echo "   Sucodesuddos -c             Chinese mode"
    echo "   Sucodesuddos --root <dir>   Temporarily use another project"
fi
msg "================================================================" \
    "================================================================"
