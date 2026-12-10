"""waf-bypass-payloads 测试套件"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from encoding_bypass import (  # noqa: E402
    url_encode, double_url_encode, hex_encode, octal_encode,
    char_encode, comment_inline, case_mix, whitespace_alt,
    build_encoding_payloads,
)
from chunked_bypass import chunked_body, build_chunked_payloads  # noqa: E402
from param_pollution import build_hpp_payloads, hpp_duplicate  # noqa: E402


class TestEncoding(unittest.TestCase):
    def test_url_encode(self):
        out = url_encode("' OR '1'='1")
        self.assertIn("%27", out)

    def test_double_url_encode(self):
        out = double_url_encode("' OR 1")
        self.assertIn("%25", out)

    def test_hex_encode(self):
        self.assertEqual(hex_encode("ab"), "0x6162")

    def test_octal_encode(self):
        out = octal_encode("'a'")
        self.assertIn("\\141", out)

    def test_char_encode(self):
        out = char_encode("'a'")
        self.assertIn("CHAR(97)", out)

    def test_comment_inline(self):
        out = comment_inline("SELECT 1")
        self.assertIn("/**/", out)

    def test_case_mix(self):
        self.assertEqual(case_mix("SELECT"), "SeLeCt")

    def test_whitespace_alt(self):
        out = whitespace_alt("a b c")
        self.assertNotIn(" ", out)

    def test_build_count(self):
        pl = build_encoding_payloads()
        self.assertGreater(len(pl), 30)


class TestChunked(unittest.TestCase):
    def test_chunked_body(self):
        body = chunked_body(b"abc", 1)
        # 3 个 chunk + 结束块
        self.assertIn(b"1\r\na\r\n", body)
        self.assertTrue(body.endswith(b"0\r\n\r\n"))

    def test_build(self):
        pl = build_chunked_payloads()
        self.assertGreater(len(pl), 0)
        self.assertIn("raw_body", pl[0])


class TestHPP(unittest.TestCase):
    def test_hpp_duplicate(self):
        url = hpp_duplicate("http://t.com/search", "id", "' OR '1'='1")
        self.assertEqual(url.count("id="), 2)
        self.assertIn("%27", url)

    def test_build(self):
        pl = build_hpp_payloads()
        self.assertGreater(len(pl), 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
