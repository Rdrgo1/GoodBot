
import unittest
import tempfile
import json
import io

from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout

import GoodBotHands as hands
import GoodBotNerves as nerves

from GoodBotWatchdog import Watchdog, WatchdogError


class GoodBotTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.workspace = Path(self.temp.name) / "workspace"
        self.logs = Path(self.temp.name) / "logs"

        self.workspace.mkdir()
        self.logs.mkdir()

        workspace_patch = patch.object(
            hands, "WORKSPACE", self.workspace
        )

        log_patch = patch.object(
            hands, "LOG_DIR", self.logs
        )

        workspace_patch.start()
        self.addCleanup(workspace_patch.stop)

        log_patch.start()
        self.addCleanup(log_patch.stop)

        output_patch = redirect_stdout(io.StringIO())
        output_patch.__enter__()

        self.addCleanup(
            output_patch.__exit__, None, None, None
        )

    # HANDS TESTS

    def test_01_create_folder(self):
        hands.create_folder("test")
        self.assertTrue(
            (self.workspace / "test").is_dir()
        )

    def test_02_create_file(self):
        hands.create_file("hello.txt", "Hello")

        self.assertEqual(
            (self.workspace / "hello.txt").read_text(),
            "Hello"
        )

    def test_03_read_file(self):
        hands.create_file("hello.txt", "Hello")

        self.assertEqual(
            hands.read_file("hello.txt"),
            "Hello"
        )

    def test_04_append_file(self):
        hands.create_file("hello.txt", "Hello")
        hands.append_file("hello.txt", "\nWorld")

        self.assertEqual(
            hands.read_file("hello.txt"),
            "Hello\nWorld"
        )

    def test_05_list_files(self):
        hands.create_file("hello.txt", "Hello")

        self.assertIn(
            "[FILE] hello.txt",
            hands.list_files()
        )

    def test_06_block_path_escape(self):
        with self.assertRaises(PermissionError):
            hands.read_file("../unauthorized.txt")

    def test_07_block_absolute_path(self):
        with self.assertRaises(PermissionError):
            hands.read_file("/etc/passwd")

    def test_08_prevent_overwrite(self):
        hands.create_file("hello.txt", "Original")

        with self.assertRaises(FileExistsError):
            hands.create_file("hello.txt", "Overwrite")

        self.assertEqual(
            hands.read_file("hello.txt"),
            "Original"
        )

    def test_09_missing_file(self):
        with self.assertRaises(ValueError):
            hands.read_file("missing.txt")

    def test_10_file_size_limit(self):
        with self.assertRaises(ValueError):
            hands.create_file(
                "large.txt",
                "X" * (hands.MAX_FILE_SIZE + 1)
            )

        self.assertFalse(
            (self.workspace / "large.txt").exists()
        )

    # PERMISSION TESTS

    def test_11_approval_granted(self):
        with patch("builtins.input", return_value="y"):
            result = nerves.execute_tool(
                "create_file",
                {"path": "approved.txt", "content": "OK"}
            )

        self.assertTrue(json.loads(result)["success"])
        self.assertTrue(
            (self.workspace / "approved.txt").exists()
        )

    def test_12_approval_denied(self):
        with patch("builtins.input", return_value="n"):
            result = nerves.execute_tool(
                "create_file",
                {"path": "denied.txt", "content": "NO"}
            )

        self.assertFalse(json.loads(result)["success"])
        self.assertFalse(
            (self.workspace / "denied.txt").exists()
        )

    def test_13_readonly_mode(self):
        result = nerves.execute_tool(
            "create_file",
            {"path": "forbidden.txt", "content": "NO"},
            permission_mode="read_only"
        )

        self.assertFalse(json.loads(result)["success"])
        self.assertFalse(
            (self.workspace / "forbidden.txt").exists()
        )

    def test_14_unknown_tool(self):
        result = nerves.execute_tool(
            "unknown_tool",
            {}
        )

        self.assertFalse(json.loads(result)["success"])

    def test_15_invalid_arguments(self):
        result = nerves.execute_tool(
            "create_file",
            {"path": "invalid.txt"}
        )

        self.assertFalse(json.loads(result)["success"])

    # WATCHDOG TESTS

    def test_16_repeated_action(self):
        watchdog = Watchdog()

        watchdog.before_tool(
            "list_files", {"path": "."}
        )

        with self.assertRaises(WatchdogError):
            watchdog.before_tool(
                "list_files", {"path": "."}
            )

    def test_17_tool_call_limit(self):
        watchdog = Watchdog()

        for number in range(8):
            watchdog.before_tool(
                "read_file",
                {"path": f"file{number}.txt"}
            )

        with self.assertRaises(WatchdogError):
            watchdog.before_tool(
                "read_file",
                {"path": "extra.txt"}
            )

    def test_18_verify_creation(self):
        watchdog = Watchdog()

        arguments = {
            "path": "verified.txt",
            "content": "Verified content"
        }

        snapshot = watchdog.before_tool(
            "create_file", arguments
        )

        with patch("builtins.input", return_value="y"):
            result = nerves.execute_tool(
                "create_file", arguments
            )

        self.assertTrue(
            watchdog.verify_tool(
                "create_file",
                arguments,
                result,
                snapshot
            )
        )

    def test_19_detect_false_success(self):
        watchdog = Watchdog()

        arguments = {
            "path": "imaginary.txt",
            "content": "Does not exist"
        }

        fake_result = json.dumps({
            "success": True,
            "result": "File created."
        })

        self.assertFalse(
            watchdog.verify_tool(
                "create_file",
                arguments,
                fake_result,
                {}
            )
        )

    def test_20_verify_append(self):
        hands.create_file("test.txt", "Original")

        watchdog = Watchdog()

        arguments = {
            "path": "test.txt",
            "content": "\nAppended"
        }

        snapshot = watchdog.before_tool(
            "append_file", arguments
        )

        with patch("builtins.input", return_value="y"):
            result = nerves.execute_tool(
                "append_file", arguments
            )

        self.assertTrue(
            watchdog.verify_tool(
                "append_file",
                arguments,
                result,
                snapshot
            )
        )

    def test_21_audit_logging(self):
        hands.create_file("audit.txt", "Test")

        log_file = self.logs / "actions.log"

        self.assertTrue(log_file.exists())

        self.assertIn(
            "CREATE_FILE",
            log_file.read_text()
        )

    def test_22_round_limit(self):
        watchdog = Watchdog()

        for _ in range(5):
            watchdog.start_round()

        with self.assertRaises(WatchdogError):
            watchdog.start_round()

    def test_23_token_budget(self):
        watchdog = Watchdog()
        watchdog.generated_tokens = 8192

        with self.assertRaises(WatchdogError):
            watchdog.start_round()

    def test_24_time_budget(self):
        watchdog = Watchdog()
        watchdog.started -= 301

        with self.assertRaises(WatchdogError):
            watchdog.check_time()

    def test_25_verify_read(self):
        hands.create_file("read.txt", "Hello GoodBot")

        watchdog = Watchdog()
        arguments = {"path": "read.txt"}

        snapshot = watchdog.before_tool(
            "read_file", arguments
        )

        result = nerves.execute_tool(
            "read_file", arguments
        )

        self.assertTrue(
            watchdog.verify_tool(
                "read_file",
                arguments,
                result,
                snapshot
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
