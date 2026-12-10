"""免杀工具链离线单测：XOR 往返、UUID 编码、加载器生成、Python 混淆。"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from evasion import (xor_encrypt, to_c_array, to_uuid_array,
                     build_loader, obfuscate_python)


def test_xor_roundtrip():
    key = bytes.fromhex("deadbeef")
    data = bytes(range(256))
    enc = xor_encrypt(data, key)
    dec = xor_encrypt(enc, key)
    assert dec == data
    # 加密后不同于原文
    assert enc != data
    print("[PASS] XOR 加密往返")


def test_c_array():
    data = b"\x90\x90\xfc\x48"
    out = to_c_array(data)
    assert "\\x90\\x90\\xfc\\x48" in out
    assert out.startswith("unsigned char buf[]")
    print("[PASS] C 数组生成")


def test_uuid_array():
    data = bytes(range(32))
    out = to_uuid_array(data)
    # 32 字节 = 2 个 UUID
    assert out.count("-") == 2 * 4  # 每个 UUID 4 个连字符
    assert "00010203-0405-0607-0809-0a0b0c0d0e0f" in out
    print("[PASS] UUID 编码")


def test_uuid_padding():
    data = b"\x41" * 20  # 20 字节 -> 补齐到 32 = 2 个 UUID
    out = to_uuid_array(data)
    assert "41414141-4141-4141-4141-414141414141" in out
    assert out.count('",') >= 1
    print("[PASS] UUID 补齐")


def test_build_loader_enum():
    sc = b"\x90" * 64
    src = build_loader(sc, "enum_desktops", bytes.fromhex("deadbeef"),
                       anti="sleep", garbage=2)
    assert "EnumDesktopsA" in src
    assert "VirtualAlloc" in src
    assert "void decrypt" in src
    assert "Sleep(5000)" in src
    print("[PASS] enum_desktops 加载器生成")


def test_build_loader_uuid():
    sc = b"\x90" * 64
    src = build_loader(sc, "uuid", bytes.fromhex("deadbeef"),
                       anti="memcheck", garbage=1)
    assert "UuidFromStringA" in src
    assert "GlobalMemoryStatusEx" in src
    assert "const char* uuids[]" in src
    print("[PASS] uuid 加载器生成")


def test_build_loader_child():
    sc = b"\xcc" * 32
    src = build_loader(sc, "enum_child_windows", bytes.fromhex("00ff"),
                       anti="proc_check", garbage=0)
    assert "EnumChildWindows" in src
    assert "GetModuleHandleA" in src
    print("[PASS] enum_child_windows 加载器生成")


def test_obfuscate_python():
    src = 'SERVER_HOST = "127.0.0.1"\nprint("hello")\n'
    out = obfuscate_python(src)
    assert "base64" in out
    assert "127.0.0.1" not in out  # 明文地址已隐藏
    print("[PASS] Python 字符串混淆")


if __name__ == "__main__":
    test_xor_roundtrip()
    test_c_array()
    test_uuid_array()
    test_uuid_padding()
    test_build_loader_enum()
    test_build_loader_uuid()
    test_build_loader_child()
    test_obfuscate_python()
    print("\n全部 8 项测试通过")
