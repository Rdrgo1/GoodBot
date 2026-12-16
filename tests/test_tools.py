"""Tests for tool contracts, path containment and sandboxed commands."""

import os
import threading
import time
import unittest

from goodbot import sandbox
from goodbot.tools import TOOL_SPECS, ToolError, Workspace, validate
from tests.helpers import TempHome


class ValidationTests(unittest.TestCase):
    ALL = list(TOOL_SPECS)

    def test_contract_errors_are_descriptive(self):
        cases = [("delete_everything", {}, "Unknown tool"),
                 ("read_file", {}, "Missing argument 'path'"),
                 ("read_file", {"path": "a", "mode": "x"}, "Unexpected argument"),
                 ("read_file", {"path": ["a"]}, "must be a string"),
                 ("read_file", "a.txt", "JSON object")]
        for name, args, message in cases:
            with self.subTest(name=name, args=args):
                with self.assertRaisesRegex(ToolError, message):
                    validate(name, args, self.ALL)

    def test_numbers_become_strings_and_optional_args(self):
        self.assertEqual(validate("write_file", {"path": "n.txt", "content": 5}, self.ALL),
                         {"path": "n.txt", "content": "5"})
        self.assertEqual(validate("list_dir", None, self.ALL), {})

    def test_chat_mode_only_allows_memory(self):
        with self.assertRaises(ToolError):
            validate("read_file", {"path": "a"}, ["save_memory"])


class WorkspaceTests(TempHome):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "proj"
        self.root.mkdir()
        self.ws = Workspace(self.root, timeout=20, isolate=sandbox.bwrap_works())

    def test_write_read_edit_list_search(self):
        self.assertIn("Created", self.ws.tool_write_file("src/app.py", "x = 1\nprint(x)\n"))
        self.assertEqual(self.ws.tool_read_file("src/app.py"), "x = 1\nprint(x)\n")
        self.ws.tool_edit_file("src/app.py", "x = 1", "x = 2")
        self.assertIn("x = 2", self.ws.tool_read_file("src/app.py"))
        self.assertIn("src/", self.ws.tool_list_dir("."))
        self.assertIn("src/app.py:1: x = 2", self.ws.tool_search("x = \\d"))
        self.assertEqual(self.ws.changed, {"src/app.py": "created"})

    def test_edit_requires_exact_unique_text(self):
        self.ws.tool_write_file("a.txt", "same\nsame\n")
        with self.assertRaisesRegex(ToolError, "occurs 2 times"):
            self.ws.tool_edit_file("a.txt", "same", "other")
        with self.assertRaisesRegex(ToolError, "not found"):
            self.ws.tool_edit_file("a.txt", "absent", "other")

    def test_python_syntax_errors_are_reported(self):
        self.assertIn("syntax error at line 1", self.ws.tool_write_file("bad.py", "def (:\n"))

    def test_paths_cannot_escape_project(self):
        outside = self.tmp / "secret.txt"
        outside.write_text("secret")
        os.symlink(outside, self.root / "link.txt")
        os.symlink(self.tmp, self.root / "linkdir")
        for path in ("../secret.txt", str(outside), "link.txt", "linkdir/secret.txt", ".git/config"):
            with self.subTest(path=path):
                with self.assertRaises(ToolError):
                    self.ws.tool_read_file(path)
        with self.assertRaises(ToolError):
            self.ws.tool_write_file("linkdir/new.txt", "x")
        self.assertFalse((self.tmp / "new.txt").exists())

    def test_absolute_path_inside_project_is_accepted(self):
        self.ws.tool_write_file("a.txt", "ok")
        self.assertEqual(self.ws.tool_read_file(str(self.root / "a.txt")), "ok")
        # The same path without its leading slash, as small models write it.
        self.ws.tool_write_file(str(self.root / "b.txt").lstrip("/"), "ok")
        self.assertTrue((self.root / "b.txt").is_file())

    def test_missing_files_and_directories(self):
        with self.assertRaisesRegex(ToolError, "does not exist"):
            self.ws.tool_read_file("nope.txt")
        with self.assertRaisesRegex(ToolError, "is a directory"):
            self.ws.tool_read_file(".")

    def test_command_result_and_failure(self):
        self.ws.tool_write_file("hello.py", "import sys\nprint('hello')\nsys.exit(3)\n")
        result = self.ws.tool_run_command("python3 hello.py")
        self.assertIn("exit code 3", result)
        self.assertIn("hello", result)
        self.assertEqual(self.ws.commands, [("python3 hello.py", 3)])

    def test_command_timeout_kills_process(self):
        self.ws.timeout = 1
        result = self.ws.tool_run_command("sleep 30")
        self.assertIn("TIMED OUT", result)

    def test_command_can_be_cancelled(self):
        cancel = threading.Event()
        self.ws.cancel = cancel
        threading.Timer(0.5, cancel.set).start()
        started = time.monotonic()
        self.assertIn("cancelled", self.ws.tool_run_command("sleep 30"))
        self.assertLess(time.monotonic() - started, 10)

    def test_files_created_by_commands_are_reported(self):
        self.ws.tool_run_command("echo hi > made.txt")
        self.assertEqual(self.ws.changed.get("made.txt"), "created")

    def test_run_tests_detects_unittest(self):
        self.ws.tool_write_file("calc.py", "def add(a, b):\n    return a + b\n")
        self.ws.tool_write_file("test_calc.py", "import unittest\nfrom calc import add\n\n"
                                "class T(unittest.TestCase):\n    def test_add(self):\n"
                                "        self.assertEqual(add(2, 2), 4)\n")
        result = self.ws.tool_run_tests()
        self.assertIn("exit code 0", result)
        self.assertIn("Ran 1 test", result)

    def test_run_tests_without_suite(self):
        with self.assertRaisesRegex(ToolError, "No test suite"):
            self.ws.tool_run_tests()


@unittest.skipUnless(sandbox.bwrap_works(), "Bubblewrap cannot create a sandbox on this host")
class SandboxTests(TempHome):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "proj"
        self.root.mkdir()

    def run_cmd(self, command):
        return sandbox.run(command, self.root, 20, isolate=True)

    def test_project_is_writable(self):
        report = self.run_cmd("echo ok > out.txt && cat out.txt")
        self.assertEqual(report["exit_code"], 0)
        self.assertEqual((self.root / "out.txt").read_text(), "ok\n")

    def test_outside_files_are_hidden_or_read_only(self):
        secret = self.tmp / "secret.txt"
        secret.write_text("secret")
        report = self.run_cmd(f"cat {secret}; touch {self.tmp}/escape; touch /usr/escape; echo done")
        self.assertNotIn("secret\n", report["output"].replace("secret.txt", ""))
        self.assertFalse((self.tmp / "escape").exists())
        self.assertFalse(os.path.exists("/usr/escape"))

    def test_no_network_and_clean_environment(self):
        os.environ["GOODBOT_TEST_SECRET"] = "marker"
        try:
            report = self.run_cmd("env; python3 -c \"import socket; socket.create_connection(('1.1.1.1', 53), 2)\"")
        finally:
            del os.environ["GOODBOT_TEST_SECRET"]
        self.assertNotIn("marker", report["output"])
        self.assertNotEqual(report["exit_code"], 0)
        self.assertTrue(report["sandboxed"])


if __name__ == "__main__":
    unittest.main()
