"""webshell-manager 测试套件"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shell import shell as shell_mod  # noqa: E402
from shell.connector import ShellConnector  # noqa: E402


class TestShellGeneration(unittest.TestCase):
    def test_eval(self):
        s = shell_mod.generate("eval")
        self.assertIn("eval", s)

    def test_system(self):
        s = shell_mod.generate("system")
        self.assertIn("system", s)

    def test_base64(self):
        s = shell_mod.generate("base64")
        self.assertIn("base64_decode", s)

    def test_filenames(self):
        self.assertGreater(len(shell_mod.FILENAMES), 5)


class TestConnector(unittest.TestCase):
    def test_encode_base64(self):
        c = ShellConnector("http://x.com/shell.php", shell_type="base64")
        out = c._encode_command("id")
        import base64
        decoded = base64.b64decode(out).decode()
        self.assertIn("id", decoded)

    def test_encode_eval(self):
        c = ShellConnector("http://x.com/shell.php", shell_type="eval")
        self.assertEqual(c._encode_command("id"), "id")


if __name__ == "__main__":
    unittest.main(verbosity=2)
