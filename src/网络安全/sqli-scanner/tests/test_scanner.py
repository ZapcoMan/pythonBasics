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


class TestDetectorThreading(unittest.TestCase):
    """验证多线程检测逻辑（用 mock 替换网络检测，仅测并发框架）。"""

    def test_detect_many_threads_parallel(self):
        from unittest import mock
        from sqlinject import detector, crawler

        targets = [
            crawler.Target(f"http://127.0.0.1:1/x{i}", "GET", "id", "1", other_params={})
            for i in range(20)
        ]

        # mock 掉 detect_target，返回 None，验证多线程框架正确收集结果
        with mock.patch.object(detector, "detect_target", return_value=None):
            hits = detector.detect_many(targets, threads=5, timeout=1)
        self.assertEqual(hits, [])

    def test_detect_many_collects_hits(self):
        from unittest import mock
        from sqlinject import detector, crawler

        targets = [
            crawler.Target(f"http://x.com/a", "GET", "id", "1", other_params={}),
            crawler.Target(f"http://x.com/b", "GET", "id", "1", other_params={}),
        ]
        hit = {"url": "http://x.com/a", "method": "GET", "param": "id",
               "type": "boolean", "vulnerable": True}

        def fake_detect(url, method, param, other_params=None, headers=None,
                        timeout=15, run_bool=True, run_time=True):
            return hit if "a" in url else None

        with mock.patch.object(detector, "detect_target", side_effect=fake_detect):
            hits = detector.detect_many(targets, threads=4)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["url"], "http://x.com/a")


class TestCrawlerThreading(unittest.TestCase):
    """验证多线程爬取接口签名与基本行为。"""

    def test_crawl_threads_param(self):
        from sqlinject import crawler
        # 不存在的域名，应快速返回空列表（不抛异常）
        targets = crawler.crawl("http://127.0.0.1:1/", max_pages=3, threads=4, timeout=1)
        self.assertEqual(targets, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
