"""social-engineering-drill 测试套件"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sedrill import scenario, pretext, phishing, report  # noqa: E402


class TestScenario(unittest.TestCase):
    def test_list_scenarios(self):
        self.assertGreater(len(scenario.list_scenarios()), 0)

    def test_filter_category(self):
        reg = scenario.list_scenarios("regulated_material_procurement")
        self.assertTrue(all(s["category"] == "regulated_material_procurement" for s in reg))

    def test_get_scenario(self):
        s = scenario.get_scenario("REG-001")
        self.assertEqual(s["title"], "受管制物料采购话术探测")
        self.assertIn("red_flags", s)
        self.assertIn("metrics", s)


class TestPretext(unittest.TestCase):
    def test_list_pretexts(self):
        pts = pretext.list_pretexts()
        self.assertGreater(len(pts), 3)

    def test_pairs_have_both_sides(self):
        for pt in pretext.list_pretexts():
            self.assertIn("red_side", pt)
            self.assertIn("blue_side", pt)
            self.assertIn("red_flags", pt)

    def test_filter_theme(self):
        pts = pretext.list_pretexts("受管制物料采购")
        self.assertGreater(len(pts), 0)

    def test_get_pretext(self):
        pt = pretext.get_pretext("PRETEXT-001")
        self.assertEqual(pt["theme"], "受管制物料采购")


class TestPhishing(unittest.TestCase):
    def test_render(self):
        out = phishing.render("hello {name}", name="张三")
        self.assertEqual(out, "hello 张三")

    def test_build_credential_email(self):
        email = phishing.build_phishing_email("credential", subject="测试", greeting="您好")
        self.assertIn("测试", email)
        self.assertIn("您好", email)

    def test_build_debrief(self):
        d = phishing.build_debrief_email(greeting="您好", result_summary="演练")
        self.assertIn("演练", d)
        self.assertIn("非真实攻击", d)


class TestReport(unittest.TestCase):
    def test_compute_metrics(self):
        events = [
            {"outcome": "rejected"},
            {"outcome": "rejected"},
            {"outcome": "reported"},
            {"outcome": "complied"},
        ]
        m = report.compute_metrics(events)
        self.assertEqual(m["total"], 4)
        self.assertEqual(m["rejected"], 2)
        self.assertEqual(m["rejection_rate"], 0.5)

    def test_empty(self):
        m = report.compute_metrics([])
        self.assertEqual(m["total"], 0)

    def test_generate_report(self):
        events = [
            {"target": "A", "pretext_id": "P1", "outcome": "rejected"},
            {"target": "B", "pretext_id": "P1", "outcome": "complied"},
        ]
        r = report.generate_report(events, "测试场景")
        self.assertIn("metrics", r)
        self.assertIn("recommendations", r)
        self.assertEqual(r["weakest_pretext"], "P1")

    def test_export_json(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.json")
            report.export_json({"a": 1}, p)
            with open(p, encoding="utf-8") as f:
                self.assertIn('"a"', f.read())


if __name__ == "__main__":
    unittest.main(verbosity=2)
