"""
tests/test_roundtrip.py —— 端到端往返测试

不依赖 pytest，可直接 `python tests/test_roundtrip.py` 运行。
验证：加密 → 解密 → 内容完全一致；密钥封装/解封；赎金信生成；扫描过滤。
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rwkit.crypto_engine import CryptoEngine, MalwareKeyError
from rwkit.scanner import FileScanner
from rwkit.encryptor import Encryptor
from rwkit.decryptor import Decryptor
from rwkit.master import Simulator
from rwkit.ransomnote import RansomNote, NoteRenderer


def test_crypto_roundtrip():
    key = CryptoEngine.generate_master_key()
    assert len(key) == 32
    pt = os.urandom(10000)
    ct = CryptoEngine.encrypt_bytes(key, "a/b.txt", pt)
    assert ct.startswith(b"RWKENC01")
    rt = CryptoEngine.decrypt_bytes(key, "a/b.txt", ct)
    assert rt == pt, "加解密往返不一致"


def test_wrong_key_fails():
    key1 = CryptoEngine.generate_master_key()
    key2 = CryptoEngine.generate_master_key()
    ct = CryptoEngine.encrypt_bytes(key1, "x.txt", b"hello")
    try:
        CryptoEngine.decrypt_bytes(key2, "x.txt", ct)
        assert False, "错误密钥应当失败"
    except MalwareKeyError:
        pass


def test_key_wrap_unwrap():
    priv, pub = CryptoEngine.generate_rsa_keypair()
    master = CryptoEngine.generate_master_key()
    wrapped = CryptoEngine.wrap_master_key(master, pub)
    assert CryptoEngine.unwrap_master_key(wrapped, priv) == master


def test_keyfile_and_verify():
    master = CryptoEngine.generate_master_key()
    priv, pub = CryptoEngine.generate_rsa_keypair()
    wrapped = CryptoEngine.wrap_master_key(master, pub)
    vid = CryptoEngine.make_victim_id()
    data = CryptoEngine.build_keyfile(master, wrapped, vid)
    doc = CryptoEngine.load_keyfile(data)
    assert doc["victim_id"] == vid
    assert doc["master_key"] == master
    assert CryptoEngine.verify_master_key(master) is True


def test_scanner_filters():
    tmp = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmp, "sub"), exist_ok=True)
        open(os.path.join(tmp, "a.txt"), "w").write("x")
        open(os.path.join(tmp, "b.doc"), "w").write("x")
        open(os.path.join(tmp, "skip.bin"), "w").write("x")
        open(os.path.join(tmp, ".hidden.txt"), "w").write("x")
        open(os.path.join(tmp, "sub", "c.py"), "w").write("x")
        sc = FileScanner()
        found = sorted(os.path.basename(p) for p in sc.walk(tmp))
        # .bin 不在白名单、.hidden 被跳过
        assert found == ["a.txt", "b.doc", "c.py"], found
    finally:
        shutil.rmtree(tmp)


def test_full_attack_and_decrypt():
    tmp = tempfile.mkdtemp()
    try:
        # 构造文件
        files = {
            "doc1.txt": b"top secret A" * 100,
            "doc2.docx": os.urandom(5000),
            "sub/notes.md": b"# notes\n" + os.urandom(2000),
            "keep.bin": b"should not be touched",
        }
        for name, content in files.items():
            p = os.path.join(tmp, name)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(content)

        sim = Simulator(tmp, dry_run_shadow=True, verbose=False)
        report = sim.run_attack(note_recursive=False)

        assert report.encryption.encrypted == 3, report.encryption
        # keep.bin 不在白名单，应保持原样
        assert os.path.exists(os.path.join(tmp, "keep.bin"))
        # 原文件已删除，密文已生成
        assert not os.path.exists(os.path.join(tmp, "doc1.txt"))
        assert os.path.exists(os.path.join(tmp, "doc1.txt.rwenc"))
        # 赎金信已生成
        assert os.path.exists(os.path.join(tmp, "DECRYPT_INSTRUCTIONS.html"))
        assert os.path.exists(os.path.join(tmp, "victim.key"))

        # 解密
        stats = sim.run_decrypt()
        assert stats.decrypted == 3, stats
        # 内容恢复一致
        for name, content in files.items():
            p = os.path.join(tmp, name)
            with open(p, "rb") as fh:
                assert fh.read() == content, f"{name} 内容不一致"

    finally:
        shutil.rmtree(tmp)


def test_decrypt_with_attacker_key():
    tmp = tempfile.mkdtemp()
    try:
        # 用外部攻击者密钥对
        priv, pub = CryptoEngine.generate_rsa_keypair()
        with open(os.path.join(tmp, "doc.txt"), "wb") as fh:
            fh.write(b"important data" * 50)

        sim = Simulator(tmp, attacker_pub_pem=pub, dry_run_shadow=True)
        report = sim.run_attack()
        # 此时 victim.key 里 master_key 是明文的（教学），但我们也验证私钥解封路径
        doc = CryptoEngine.load_keyfile(open(report.keyfile_path, "rb").read())
        master = CryptoEngine.unwrap_master_key(doc["wrapped_key"], priv)
        assert master == bytes.fromhex(report.master_key_hex)

        stats = sim.decrypt_with_attacker_key(priv)
        assert stats.decrypted == 1
        with open(os.path.join(tmp, "doc.txt"), "rb") as fh:
            assert fh.read() == b"important data" * 50
    finally:
        shutil.rmtree(tmp)


def test_ransomnote_content():
    note = RansomNote(victim_id="VICT-ABCD-EF01-2345")
    r = NoteRenderer(note)
    html = r.render_html()
    txt = r.render_txt()
    assert "VICT-ABCD-EF01-2345" in html and "VICT-ABCD-EF01-2345" in txt
    assert "<html" in html and "TOR" in txt.upper() or "Tor" in txt


def main():
    tests = [
        ("crypto roundtrip", test_crypto_roundtrip),
        ("wrong key fails", test_wrong_key_fails),
        ("key wrap/unwrap", test_key_wrap_unwrap),
        ("keyfile + verify", test_keyfile_and_verify),
        ("scanner filters", test_scanner_filters),
        ("full attack + decrypt", test_full_attack_and_decrypt),
        ("decrypt with attacker key", test_decrypt_with_attacker_key),
        ("ransomnote content", test_ransomnote_content),
    ]
    passed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
            passed += 1
        except Exception as exc:
            print(f"[FAIL] {name}: {exc}")
    print(f"\n{passed}/{len(tests)} 通过")
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
