"""Tests for settings, storage, projects, tool-call parsing and Git helpers."""

import json
import subprocess
import unittest

from goodbot import config as config_module
from goodbot import git, projects, toolcalls
from goodbot.store import Store
from tests.helpers import TempHome


class ConfigTests(TempHome):
    def test_defaults_roundtrip_and_invalid_values(self):
        cfg = config_module.load()
        self.assertEqual(cfg.approval, "auto-edit")
        cfg.model = "qwen3:8b"
        config_module.save(cfg)
        self.assertEqual(config_module.load().model, "qwen3:8b")
        config_module.config_path().write_text(json.dumps(
            {"approval": "yolo", "max_steps": -4, "font_size": "big", "unknown": 1}))
        cfg = config_module.load()
        self.assertEqual((cfg.approval, cfg.max_steps, cfg.font_size), ("auto-edit", 1, 10))

    def test_corrupt_file_falls_back_to_defaults(self):
        config_module.config_path().parent.mkdir(parents=True, exist_ok=True)
        config_module.config_path().write_text("{not json")
        self.assertEqual(config_module.load().sandbox, "auto")


class StoreTests(TempHome):
    def test_conversations_messages_and_memories_persist(self):
        cid = self.store.create_conversation("Hello")
        self.store.add_message(cid, "user", "hi")
        self.store.add_message(cid, "assistant", "hello", {"tool_calls": []})
        mid = self.store.add_memory("The user prefers short answers.")
        reopened = Store(self.store.path)  # simulates an application restart
        self.assertEqual([m["content"] for m in reopened.messages(cid)], ["hi", "hello"])
        self.assertEqual(reopened.messages(cid)[1]["meta"], {"tool_calls": []})
        reopened.update_memory(mid, "The user prefers detailed answers.")
        self.assertEqual(reopened.memories()[0]["content"], "The user prefers detailed answers.")
        reopened.delete_memory(mid)
        self.assertEqual(reopened.memories(), [])
        reopened.delete_conversation(cid)
        self.assertIsNone(reopened.conversation(cid))
        self.assertEqual(reopened.messages(cid), [])

    def test_conversations_are_grouped_by_project(self):
        a = self.store.create_conversation("chat")
        b = self.store.create_conversation("task", project="/tmp/p")
        self.assertEqual([c["id"] for c in self.store.conversations()], [a])
        self.assertEqual([c["id"] for c in self.store.conversations("/tmp/p")], [b])

    def test_empty_memory_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add_memory("   ")


class ProjectTests(TempHome):
    def test_create_list_and_reject_bad_names(self):
        path = projects.create(self.projects_dir, "demo app")
        self.assertTrue(path.is_dir())
        if git.available():
            self.assertTrue(git.is_repo(path))
        self.assertEqual(projects.list_projects(self.projects_dir), [path])
        for bad in ("", "../x", "a/b", ".hidden"):
            with self.assertRaises(projects.ProjectError):
                projects.create(self.projects_dir, bad)
        with self.assertRaises(projects.ProjectError):
            projects.create(self.projects_dir, "demo app")

    def test_source_tree_and_home_are_refused(self):
        with self.assertRaises(projects.ProjectError):
            projects.check_location(projects.SOURCE_ROOT / "inside")
        with self.assertRaises(projects.ProjectError):
            projects.check_location("/")


class ToolCallParsingTests(unittest.TestCase):
    KNOWN = ["write_file", "read_file", "list_dir"]

    def test_native_calls_with_string_arguments(self):
        message = {"tool_calls": [{"function": {"name": "read_file", "arguments": '{"path": "a.py"}'}},
                                  {"function": {"name": "read_file", "arguments": "{broken"}}]}
        calls = toolcalls.native_calls(message)
        self.assertEqual(calls[0], ("read_file", {"path": "a.py"}))
        self.assertIsInstance(calls[1][1], toolcalls.ParseProblem)

    def test_text_formats_used_by_small_models(self):
        samples = [
            '<tool_call>\n{"name": "list_dir", "arguments": {"path": "."}}\n</tool_call>',
            '<tools>\n{"name": "list_dir", "arguments": {"path": "."}}\n</tools>',
            'Sure.\n```json\n{"name": "list_dir", "parameters": {"path": "."}}\n```',
            '{"name": "list_dir", "arguments": "{\\"path\\": \\".\\"}"}',
            '<think>hmm</think><tool_call>{"function": {"name": "list_dir", "arguments": {"path": "."}}}</tool_call>',
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                calls, rest = toolcalls.text_calls(sample, self.KNOWN)
                self.assertEqual(calls, [("list_dir", {"path": "."})])
                self.assertNotIn("list_dir", rest)

    def test_reasoning_is_separated_from_the_answer(self):
        self.assertEqual(toolcalls.split_thinking("<think>plan</think>Answer"), ("Answer", "plan"))
        self.assertEqual(toolcalls.split_thinking("Okay, let me think.\n</think>\n\nAnswer"),
                         ("Answer", "Okay, let me think."))
        self.assertEqual(toolcalls.split_thinking("No reasoning here."), ("No reasoning here.", ""))
        calls, rest = toolcalls.text_calls('reasoning</think><tool_call>{"name": "list_dir", "arguments": {}}</tool_call>',
                                           self.KNOWN)
        self.assertEqual(calls, [("list_dir", {})])

    def test_plain_text_and_unknown_names_are_not_calls(self):
        for text in ("Hello there", 'Example: {"name": "rm_rf", "arguments": {}}', "```python\nprint(1)\n```"):
            self.assertEqual(toolcalls.text_calls(text, self.KNOWN)[0], [])

    def test_malformed_tagged_call_is_a_problem(self):
        with self.assertRaises(toolcalls.ParseProblem):
            toolcalls.text_calls('<tool_call>{"name": "list_dir", "arguments": </tool_call>', self.KNOWN)


@unittest.skipUnless(git.available(), "git not installed")
class GitTests(TempHome):
    def test_status_diff_commit_log(self):
        path = projects.create(self.projects_dir, "repo")
        self.assertEqual(git.log(path), "No commits yet.")
        (path / "a.txt").write_text("one\n")
        self.assertIn("a.txt", git.status(path))
        self.assertIn("+one", git.diff(path))
        git.commit(path, "First")
        self.assertIn("First", git.log(path))
        (path / "a.txt").write_text("two\n")
        (path / "b.txt").write_text("new\n")
        diff = git.diff(path)
        self.assertIn("-one", diff)
        self.assertIn("+new", diff)
        self.assertIn("b.txt", git.diff_stat(path))
        with self.assertRaises(git.GitError):
            git.commit(path, "  ")
        subprocess.run(["git", "status"], cwd=path, check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()


class OllamaTimeoutTests(unittest.TestCase):
    """A slow server is reported as slow, not as unreachable."""

    def test_silent_server_is_reported_as_slow(self):
        import socket
        from unittest import mock
        from goodbot import ollama
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        client = ollama.Client(f"http://127.0.0.1:{listener.getsockname()[1]}")
        with mock.patch.object(ollama, "READ_TIMEOUT", 0.5):
            generation = client.chat("m", [{"role": "user", "content": "hi"}])
            with self.assertRaises(ollama.OllamaError) as caught:
                list(generation)
        self.assertNotIsInstance(caught.exception, ollama.OllamaUnavailable)
        self.assertIn("did not answer within", str(caught.exception))

    def test_closed_port_is_unavailable(self):
        import socket
        from goodbot import ollama
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        with self.assertRaises(ollama.OllamaUnavailable):
            ollama.Client(f"http://127.0.0.1:{port}").models()
