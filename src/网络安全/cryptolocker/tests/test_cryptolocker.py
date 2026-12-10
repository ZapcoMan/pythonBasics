"""cryptolocker 测试套件

验证：RSA 密钥生成、AES+RSA 加解密往返、文件魔数检测、扫描器过滤、勒索信生成。
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from clocker import crypto_engine, scanner, ransomnote, decryptor  # noqa: E402

try:
    import cryptography  # noqa: F401
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False


@unittest.skipUnless(HAS_CRYPTO, "缺少 cryptography")
class TestCryptoRoundtrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pub, cls.priv = crypto_engine.generate_rsa_keypair()

    def test_roundtrip_bytes(self):
        plain = os.urandom(4096)
        blob = crypto_engine.encrypt_file_data(plain, self.pub)
        self.assertTrue(blob.startswith(crypto_engine.MAGIC))
        out = crypto_engine.decrypt_file_data(blob, self.priv)
        self.assertEqual(plain, out)

    def test_roundtrip_file(self):
        with tempfile.TemporaryDirectory() as d:
            fp = os.path.join(d, "secret.docx")
            data = b"hello ransomware " * 1000
            with open(fp, "wb") as f:
                f.write(data)
            crypto_engine.encrypt_file(fp, self.pub)
            self.assertTrue(crypto_engine.is_encrypted(fp))
            crypto_engine.decrypt_file(fp, self.priv)
            with open(fp, "rb") as f:
                self.assertEqual(f.read(), data)

    def test_tamper_detection(self):
        plain = b"data"
        blob = crypto_engine.encrypt_file_data(plain, self.pub)
        bad = blob[:-1] + bytes([blob[-1] ^ 0xFF])
        with self.assertRaises(Exception):
            crypto_engine.decrypt_file_data(bad, self.priv)

    def test_wrong_key(self):
        _, other_priv = crypto_engine.generate_rsa_keypair()
        plain = b"secret"
        blob = crypto_engine.encrypt_file_data(plain, self.pub)
        # 错误私钥无法解封（OAEP 校验失败）
        with self.assertRaises(Exception):
            crypto_engine.decrypt_file_data(blob, other_priv)
        # 正确私钥可解
        self.assertEqual(crypto_engine.decrypt_file_data(blob, self.priv), plain)


class TestScanner(unittest.TestCase):
    def test_should_encrypt_extension(self):
        with tempfile.TemporaryDirectory() as d:
            doc = os.path.join(d, "a.docx")
            with open(doc, "w") as f:
                f.write("x")
            self.assertTrue(scanner.should_encrypt(doc))
            txt = os.path.join(d, "noext")
            with open(txt, "w") as f:
                f.write("x")
            self.assertFalse(scanner.should_encrypt(txt))

    def test_skip_note_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            n = os.path.join(d, "HOW_TO_DECRYPT.txt")
            with open(n, "w") as f:
                f.write("note")
            self.assertFalse(scanner.should_encrypt(n))

    def test_skip_empty(self):
        with tempfile.TemporaryDirectory() as d:
            e = os.path.join(d, "empty.txt")
            open(e, "w").close()
            self.assertFalse(scanner.should_encrypt(e))


class TestRansomNote(unittest.TestCase):
    def test_note_content(self):
        body = ransomnote.build_note()
        self.assertIn("AES-256", body)
        self.assertIn("RSA-2048", body)

    def test_drop_note(self):
        with tempfile.TemporaryDirectory() as d:
            paths = ransomnote.drop_note(d, note_id="ABC123")
            self.assertTrue(len(paths) > 0)
            for p in paths:
                with open(p, encoding="utf-8") as f:
                    self.assertIn("ABC123", f.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
