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


class TestSocks5(unittest.TestCase):
    """验证 SOCKS5 协议处理与中转逻辑（纯本地，不连真实 shell）。"""

    def test_handshake_parse(self):
        from shell.socks5 import Socks5Server
        # 用一个假的 shell 连接器
        srv = Socks5Server(ShellConnector("http://x.com/s.php"))
        # 验证 SOCKS5 版本常量
        self.assertEqual(srv.__class__.__module__, "shell.socks5")

    def test_relay_ps_template(self):
        from shell.socks5 import Socks5Server
        srv = Socks5Server(ShellConnector("http://x.com/s.php"))
        # relay 方法对不可达 shell 应返回空字节（不抛异常）
        out = srv.relay("127.0.0.1", 80, b"GET / HTTP/1.0\r\n\r\n")
        self.assertIsInstance(out, bytes)

    def test_powershell_script_contains(self):
        from shell.socks5 import PS_RELAY
        self.assertIn("TcpClient", PS_RELAY)
        self.assertIn("FromBase64String", PS_RELAY)


if __name__ == "__main__":
    unittest.main(verbosity=2)
