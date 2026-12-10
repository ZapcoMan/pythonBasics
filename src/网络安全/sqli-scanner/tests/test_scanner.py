"""sqli-scanner 测试套件"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlinject import payloads, crawler, reporter  # noqa: E402


class TestPayloads(unittest.TestCase):
    def test_build_payloads(self):
        pl = payloads.build_payloads()
        self.assertGreater(len(pl), 20)

    def test_urlencode_transform(self):
        out = payloads.apply_transform("' OR 1=1", "urlencode")
        self.assertIn("%27", out)

    def test_hex_transform(self):
        out = payloads.apply_transform("abc", "hex")
        self.assertEqual(out, "0x616263")

    def test_inline_comment(self):
        out = payloads.apply_transform("SELECT * FROM users", "inline_comment")
        self.assertIn("/**/", out)

    def test_case_mix(self):
        out = payloads.apply_transform("SELECT", "case_mix")
        self.assertEqual(out, "SeLeCt")

    def test_whitespace_alt(self):
        out = payloads.apply_transform("a b c", "whitespace_alt")
        self.assertNotIn(" ", out)

    def test_concat(self):
        out = payloads.apply_transform("'abc'", "concat")
        self.assertIn("CHAR", out)


class TestCrawler(unittest.TestCase):
    def test_extract_links(self):
        html = '<a href="/page1">x</a><a href="http://other.com/y">y</a>'
        links = crawler.extract_links(html, "http://target.com/")
        self.assertIn("http://target.com/page1", links)
        self.assertIn("http://other.com/y", links)

    def test_extract_get_params(self):
        params = crawler.extract_get_params("http://t.com/?a=1&b=2&c=")
        names = [p["name"] for p in params]
        self.assertEqual(names, ["a", "b", "c"])

    def test_parse_forms(self):
        html = """<form action="/login" method="POST">
            <input name="user" type="text"><input name="pass" type="password">
            </form>"""
        forms = crawler.parse_forms(html, "http://t.com/")
        self.assertEqual(len(forms), 1)
        self.assertEqual(forms[0]["method"], "POST")
        self.assertEqual(len(forms[0]["inputs"]), 2)


class TestReporter(unittest.TestCase):
    def test_export_json(self):
        results = [{"url": "http://t.com", "method": "GET", "param": "id",
                    "type": "boolean", "vulnerable": True,
                    "error_payload": None,
                    "bool_result": {"true_payload": "1 AND 1=1", "false_payload": "1 AND 1=2", "diff_ratio": 0.5},
                    "time_result": None}]
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.json")
            reporter.export_json(results, p)
            with open(p, encoding="utf-8") as f:
                data = f.read()
            self.assertIn("vulnerable", data)

    def test_export_csv(self):
        results = [{"url": "http://t.com", "method": "GET", "param": "id",
                    "type": "time", "vulnerable": True,
                    "error_payload": None, "bool_result": None,
                    "time_result": {"payload": "' AND SLEEP(5)", "dbms": "mysql", "elapsed": 5.1}}]
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.csv")
            reporter.export_csv(results, p)
            with open(p, encoding="utf-8") as f:
                self.assertIn("param", f.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
