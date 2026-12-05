
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

import GoodBotHands as hands
import GoodBotTerminal as terminal
import GoodBotNerves as nerves

from GoodBotWatchdog import Watchdog


class TerminalTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.logs = self.root / "logs"

        self.workspace.mkdir()
        self.logs.mkdir()

        for name, value in [
            ("WORKSPACE", self.workspace),
            ("LOG_DIR", self.logs)
        ]:
            patcher = patch.object(hands, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_source(self, source):
        hands.create_file("test.py", source)

        return json.loads(
            terminal.run_python("test.py")
        )

    def test_01_python_execution(self):
        report = self.run_source(
            "print('GOODBOT EXECUTION SUCCESS')"
        )

        self.assertEqual(
            report["exit_code"], 0, report
        )

        self.assertIn(
            "GOODBOT EXECUTION SUCCESS",
            report["stdout"]
        )

    def test_02_error_capture(self):
        report = self.run_source(
            "raise RuntimeError('Intentional test error')"
        )

        self.assertNotEqual(report["exit_code"], 0)

        self.assertIn(
            "Intentional test error",
            report["stderr"]
        )

    def test_03_timeout(self):
        with patch.object(terminal, "TIMEOUT_SECONDS", 2):
            report = self.run_source(
                "import time\n"
                "time.sleep(60)\n"
            )

        self.assertTrue(report["timed_out"], report)

    def test_04_path_escape(self):
        with self.assertRaises(PermissionError):
            terminal.run_python("../GoodBot.py")

    def test_05_absolute_path(self):
        with self.assertRaises(PermissionError):
            terminal.run_python("/usr/bin/python3")

    def test_06_non_python_file(self):
        hands.create_file("test.txt", "Hello")

        with self.assertRaises(PermissionError):
            terminal.run_python("test.txt")

    def test_07_readonly_workspace(self):
        report = self.run_source(
            "from pathlib import Path\n"
            "try:\n"
            "    Path('/work/unauthorized.txt').write_text('NO')\n"
            "except OSError:\n"
            "    print('WRITE BLOCKED')\n"
        )

        self.assertEqual(report["exit_code"], 0, report)
        self.assertIn("WRITE BLOCKED", report["stdout"])

        self.assertFalse(
            (self.workspace / "unauthorized.txt").exists()
        )

    def test_08_host_file_isolation(self):
        private = self.root / "private.txt"
        private.write_text("PRIVATE TEST DATA")

        report = self.run_source(
            "from pathlib import Path\n"
            f"print(Path({str(private)!r}).exists())\n"
        )

        self.assertEqual(report["exit_code"], 0, report)
        self.assertEqual(report["stdout"].strip(), "False")

    def test_09_network_isolation(self):
        report = self.run_source(
            "import socket\n"
            "try:\n"
            "    s = socket.create_connection("
            "('1.1.1.1', 443), timeout=1)\n"
            "    s.close()\n"
            "    print('NETWORK AVAILABLE')\n"
            "except OSError:\n"
            "    print('NETWORK BLOCKED')\n"
        )

        self.assertEqual(report["exit_code"], 0, report)
        self.assertIn("NETWORK BLOCKED", report["stdout"])

    def test_10_pygame_headless(self):
        report = self.run_source(
            "import pygame\n"
            "pygame.init()\n"
            "screen = pygame.display.set_mode((640, 480))\n"
            "screen.fill((0, 0, 0))\n"
            "pygame.draw.rect(screen, "
            "(255, 255, 255), (10, 10, 20, 80))\n"
            "pygame.display.flip()\n"
            "pygame.quit()\n"
            "print('PYGAME HEADLESS OK')\n"
        )

        self.assertEqual(report["exit_code"], 0, report)

        self.assertIn(
            "PYGAME HEADLESS OK",
            report["stdout"]
        )

    def test_11_execution_denied(self):
        hands.create_file("test.py", "print('TEST')")

        with patch("builtins.input", return_value="n"):
            result = nerves.execute_tool(
                "run_python", {"path": "test.py"}
            )

        self.assertFalse(json.loads(result)["success"])

    def test_12_readonly_permission(self):
        hands.create_file("test.py", "print('TEST')")

        result = nerves.execute_tool(
            "run_python",
            {"path": "test.py"},
            permission_mode="read_only"
        )

        self.assertFalse(json.loads(result)["success"])

    def test_13_watchdog_integration(self):
        hands.create_file(
            "test.py", "print('INTEGRATION OK')"
        )

        watchdog = Watchdog()
        arguments = {"path": "test.py"}

        snapshot = watchdog.before_tool(
            "run_python", arguments
        )

        with patch("builtins.input", return_value="y"):
            result = nerves.execute_tool(
                "run_python", arguments
            )

        self.assertTrue(
            watchdog.verify_tool(
                "run_python",
                arguments,
                result,
                snapshot
            )
        )

        self.assertEqual(
            watchdog.evidence[-1]["status"],
            "PROGRAM_EXIT_OK"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
