"""End-to-end tests of the agent loop against a scripted fake Ollama server."""

import threading
import time
import unittest

from goodbot import projects, sandbox
from goodbot.agent import Agent
from goodbot.ollama import Client, OllamaUnavailable
from tests.fake_ollama import FakeOllama
from tests.helpers import TempHome


class AgentTests(TempHome):
    def make_agent(self, url, project=True, approver=None):
        self.config.ollama_url = url
        path = projects.create(self.projects_dir, f"p{time.monotonic_ns()}") if project else None
        cid = self.store.create_conversation("New task", project=path)
        self.events = []
        agent = Agent(self.store, self.config, cid, lambda kind, data: self.events.append((kind, data)),
                      approver or (lambda *a: "yes"))
        return agent, cid, path

    def roles(self, cid):
        return [m["role"] for m in self.store.messages(cid)]

    def test_chat_streams_and_persists(self):
        with FakeOllama([{"content": "Hello from the fake model."}]) as fake:
            agent, cid, _ = self.make_agent(fake.url, project=False)
            self.assertEqual(agent.run("hi"), "finished")
        texts = "".join(d["text"] for k, d in self.events if k == "text")
        self.assertEqual(texts, "Hello from the fake model.")
        self.assertEqual(self.roles(cid), ["user", "assistant"])
        self.assertEqual(self.store.conversation(cid)["title"], "hi")
        self.assertEqual(fake.requests[0]["model"], "fake-model:latest")
        tool_names = [t["function"]["name"] for t in fake.requests[0]["tools"]]
        self.assertEqual(tool_names, ["save_memory"])

    def test_create_file_run_it_and_summarize(self):
        script = [
            {"tool_calls": [("write_file", {"path": "hello.py", "content": "print('hello world')\n"})]},
            {"tool_calls": [("run_command", {"command": "python3 hello.py"})]},
            {"content": "Created hello.py and ran it; it printed hello world."},
        ]
        with FakeOllama(script) as fake:
            agent, cid, path = self.make_agent(fake.url)
            self.assertEqual(agent.run("Create hello.py that prints hello world"), "finished")
        self.assertEqual((path / "hello.py").read_text(), "print('hello world')\n")
        results = [m["content"] for m in self.store.messages(cid) if m["role"] == "tool"]
        self.assertIn("hello world", results[1])
        self.assertIn("exit code 0", results[1])
        summary = [d for k, d in self.events if k == "summary"][0]
        self.assertEqual(summary["changed"], {"hello.py": "created"})
        # The tool result must reach the model in the next request.
        self.assertEqual(fake.requests[2]["messages"][-1]["role"], "tool")

    def test_text_tool_calls_from_small_models_are_executed(self):
        script = [{"content": '<tool_call>\n{"name": "write_file", "arguments": {"path": "n.txt", "content": "hi"}}\n</tool_call>'},
                  {"content": "Done."}]
        with FakeOllama(script) as fake:
            agent, cid, path = self.make_agent(fake.url)
            agent.run("make n.txt")
        self.assertEqual((path / "n.txt").read_text(), "hi")
        assistant = self.store.messages(cid)[1]
        self.assertEqual(assistant["content"], "")
        self.assertEqual(assistant["meta"]["tool_calls"][0]["name"], "write_file")

    def test_invalid_calls_are_reported_and_recovered(self):
        script = [
            {"tool_calls": [("write_file", {"path": "a.txt"})]},  # missing content
            {"tool_calls": [("format_disk", {})]},  # unknown tool
            {"content": "<tool_call>{broken json</tool_call>"},  # unparseable
            {"tool_calls": [("write_file", {"path": "a.txt", "content": "fixed"})]},
            {"content": "Fixed."},
        ]
        with FakeOllama(script) as fake:
            agent, cid, path = self.make_agent(fake.url)
            self.assertEqual(agent.run("write a.txt"), "finished")
        self.assertEqual((path / "a.txt").read_text(), "fixed")
        errors = [m["content"] for m in self.store.messages(cid) if m["role"] == "tool"][:2]
        self.assertIn("Missing argument 'content'", errors[0])
        self.assertIn("Unknown tool 'format_disk'", errors[1])
        auto = [m for m in self.store.messages(cid) if m["meta"].get("auto")]
        self.assertIn("could not be used", auto[0]["content"])
        # Every tool message sent to the model follows an assistant message with a call.
        sent = fake.requests[-1]["messages"]
        for index, message in enumerate(sent):
            if message["role"] == "tool":
                previous = next(m for m in reversed(sent[:index]) if m["role"] != "tool")
                self.assertTrue(previous.get("tool_calls"))

    def test_empty_reply_is_reported_and_retried(self):
        with FakeOllama([{"content": ""}, {"content": "Here it is."}]) as fake:
            agent, cid, _ = self.make_agent(fake.url)
            self.assertEqual(agent.run("x"), "finished")
        self.assertIn("arrived empty", " ".join(d["text"] for k, d in self.events if k == "note"))
        self.assertIn("could not be used", fake.requests[1]["messages"][-1]["content"])
        # Ollama can drop a tool call when thinking is off; the retry turns thinking on.
        self.assertFalse(fake.requests[0]["think"])
        self.assertTrue(fake.requests[1]["think"])

    def test_too_many_invalid_calls_stop_the_task(self):
        script = [{"tool_calls": [(f"nope{i}", {})]} for i in range(6)]
        with FakeOllama(script) as fake:
            agent, _, _ = self.make_agent(fake.url)
            self.assertEqual(agent.run("x"), "invalid")

    def test_repeated_identical_calls_stop_the_task(self):
        script = [{"tool_calls": [("list_dir", {"path": "."})]}] * 5
        with FakeOllama(script) as fake:
            agent, _, _ = self.make_agent(fake.url)
            self.assertEqual(agent.run("x"), "loop")

    def test_failed_program_is_reported_to_the_model(self):
        script = [
            {"tool_calls": [("write_file", {"path": "boom.py", "content": "raise ValueError('bad')\n"})]},
            {"tool_calls": [("run_command", {"command": "python3 boom.py"})]},
            {"tool_calls": [("write_file", {"path": "boom.py", "content": "print('fine')\n"})]},
            {"tool_calls": [("run_command", {"command": "python3 boom.py"})]},
            {"content": "Fixed the crash."},
        ]
        with FakeOllama(script) as fake:
            agent, cid, _ = self.make_agent(fake.url)
            self.assertEqual(agent.run("run boom"), "finished")
        tools = [m for m in self.store.messages(cid) if m["role"] == "tool"]
        self.assertFalse(tools[1]["meta"]["ok"])
        self.assertIn("ValueError: bad", tools[1]["content"])
        self.assertTrue(tools[3]["meta"]["ok"])

    def test_one_reminder_after_failed_command(self):
        script = [{"tool_calls": [("run_command", {"command": "false"})]},
                  {"content": "I will fix it."},
                  {"content": "I cannot fix it."}]
        with FakeOllama(script) as fake:
            agent, cid, _ = self.make_agent(fake.url)
            self.assertEqual(agent.run("x"), "finished")
        self.assertEqual(len(fake.requests), 3)
        self.assertIn("last action failed", fake.requests[2]["messages"][-1]["content"])

    def test_one_reminder_after_invalid_call_and_run_tests_command(self):
        script = [{"tool_calls": [("run_tests", {"command": "python3 -c 'print(42)'", "verbose": True})]},
                  {"content": "ERROR: Unexpected argument."},
                  {"tool_calls": [("run_tests", {"command": "python3 -c 'print(42)'"})]},
                  {"content": "Tests printed 42."}]
        with FakeOllama(script) as fake:
            agent, cid, _ = self.make_agent(fake.url)
            self.assertEqual(agent.run("x"), "finished")
        tools = [m for m in self.store.messages(cid) if m["role"] == "tool"]
        self.assertIn("Unexpected argument(s) ['verbose']", tools[0]["content"])
        self.assertIn("42", tools[1]["content"])

    def test_one_reminder_when_project_request_uses_no_tools(self):
        script = [{"content": "I will edit the file."},
                  {"tool_calls": [("write_file", {"path": "a.txt", "content": "x"})]},
                  {"content": "Done."}]
        with FakeOllama(script) as fake:
            agent, cid, path = self.make_agent(fake.url)
            self.assertEqual(agent.run("edit"), "finished")
        self.assertTrue((path / "a.txt").exists())
        self.assertIn("not used any tool", fake.requests[1]["messages"][-1]["content"])

    def test_denied_action_is_not_executed(self):
        self.config.approval = "ask"
        script = [{"tool_calls": [("write_file", {"path": "a.txt", "content": "x"})]},
                  {"content": "Understood, I will not write it."}]
        asked = []
        with FakeOllama(script) as fake:
            agent, cid, path = self.make_agent(fake.url, approver=lambda *a: asked.append(a) or "no")
            agent.run("write")
        self.assertFalse((path / "a.txt").exists())
        self.assertEqual(asked[0][0], "write")
        self.assertIn("DENIED", self.store.messages(cid)[2]["content"])

    def test_commands_need_approval_in_auto_edit_mode(self):
        self.config.approval = "auto-edit"
        script = [{"tool_calls": [("write_file", {"path": "a.txt", "content": "x"}),
                                  ("run_command", {"command": "cat a.txt"})]},
                  {"content": "ok"}]
        asked = []
        with FakeOllama(script) as fake:
            agent, _, path = self.make_agent(fake.url, approver=lambda kind, *a: asked.append(kind) or "yes")
            agent.run("go")
        self.assertEqual(asked, ["command"])
        self.assertTrue((path / "a.txt").exists())

    def test_stop_interrupts_streaming(self):
        long_reply = {"content": " ".join(["word"] * 400)}
        with FakeOllama([long_reply], delay=0.02) as fake:
            agent, cid, _ = self.make_agent(fake.url, project=False)
            threading.Timer(0.5, agent.cancel).start()
            started = time.monotonic()
            self.assertEqual(agent.run("talk a lot"), "cancelled")
            self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(self.roles(cid), ["user", "note"])

    def test_stop_interrupts_running_command(self):
        script = [{"tool_calls": [("run_command", {"command": "sleep 60"})]}]
        with FakeOllama(script) as fake:
            agent, _, _ = self.make_agent(fake.url)
            threading.Timer(1.0, agent.cancel).start()
            started = time.monotonic()
            self.assertEqual(agent.run("wait"), "cancelled")
            self.assertLess(time.monotonic() - started, 10)

    def test_ollama_unavailable_is_a_clean_error(self):
        agent, cid, _ = self.make_agent("http://127.0.0.1:9", project=False)
        self.assertEqual(agent.run("hello"), "error")
        errors = [d["text"] for k, d in self.events if k == "error"]
        self.assertIn("Cannot reach Ollama", errors[0])
        self.assertEqual(self.roles(cid), ["user", "note"])
        with self.assertRaises(OllamaUnavailable):
            Client("http://127.0.0.1:9").models()

    def test_model_without_tools_still_chats(self):
        script = [{"http_error": (400, "registry/model does not support tools")}, {"content": "Plain answer."}]
        with FakeOllama(script) as fake:
            agent, cid, _ = self.make_agent(fake.url, project=False)
            self.assertEqual(agent.run("hi"), "finished")
        self.assertNotIn("tools", fake.requests[1])
        self.assertEqual(self.store.messages(cid)[-1]["content"], "Plain answer.")

    def test_stream_cut_off_is_reported(self):
        with FakeOllama([{"content": "partial", "truncate": True}]) as fake:
            agent, _, _ = self.make_agent(fake.url, project=False)
            self.assertEqual(agent.run("hi"), "error")
        self.assertIn("closed the stream", [d["text"] for k, d in self.events if k == "error"][0])

    def test_memory_tool_and_memory_in_prompt(self):
        script = [{"tool_calls": [("save_memory", {"text": "The user's cat is named Pixel."})]},
                  {"content": "Saved."}, {"content": "Your cat is Pixel."}]
        with FakeOllama(script) as fake:
            agent, _, _ = self.make_agent(fake.url, project=False)
            agent.run("Remember that my cat is named Pixel.")
            agent2, _, _ = self.make_agent(fake.url, project=False)  # a new conversation
            agent2.run("What is my cat's name?")
        self.assertEqual(self.store.memories()[0]["content"], "The user's cat is named Pixel.")
        self.assertIn("Pixel", fake.requests[2]["messages"][0]["content"])

    def test_history_is_resent_after_restart(self):
        with FakeOllama([{"content": "First."}, {"content": "Second."}]) as fake:
            agent, cid, _ = self.make_agent(fake.url, project=False)
            agent.run("one")
            again = Agent(type(self.store)(self.store.path), self.config, cid, lambda *a: None, lambda *a: "yes")
            again.run("two")
        sent = [(m["role"], m["content"]) for m in fake.requests[1]["messages"][1:]]
        self.assertEqual(sent, [("user", "one"), ("assistant", "First."), ("user", "two")])

    def test_step_limit(self):
        self.config.max_steps = 2
        script = [{"tool_calls": [("list_dir", {})]}, {"tool_calls": [("search", {"pattern": "x"})]}]
        with FakeOllama(script) as fake:
            agent, _, _ = self.make_agent(fake.url)
            self.assertEqual(agent.run("x"), "limit")

    @unittest.skipUnless(sandbox.bwrap_works(), "Bubblewrap unavailable")
    def test_unsandboxed_commands_always_ask(self):
        self.config.approval = "auto"
        self.config.sandbox = "off"
        asked = []
        script = [{"tool_calls": [("run_command", {"command": "true"})]}, {"content": "ok"}]
        with FakeOllama(script) as fake:
            agent, _, _ = self.make_agent(fake.url, approver=lambda kind, *a: asked.append(kind) or "yes")
            agent.run("go")
        self.assertEqual(asked, ["command"])


if __name__ == "__main__":
    unittest.main()
