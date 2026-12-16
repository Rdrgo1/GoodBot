"""Drive the real Tk window against the fake Ollama server.

Needs Tkinter and a display (for example `xvfb-run`); skipped otherwise.
"""

import os
import time
import unittest

try:
    import tkinter as tk
    from goodbot import gui
except ImportError:  # python3-tk not installed
    tk = None

from goodbot import projects
from tests.fake_ollama import FakeOllama
from tests.helpers import TempHome


def display_available():
    if tk is None or not os.environ.get("DISPLAY"):
        return False
    try:
        tk.Tk().destroy()
        return True
    except tk.TclError:
        return False


@unittest.skipUnless(display_available(), "needs Tkinter and a display")
class GuiTests(TempHome):
    def start(self, script=(), delay=0.0, url=None):
        if url is None:
            self.fake = FakeOllama(script, delay=delay).__enter__()
            self.addCleanup(self.fake.__exit__, None, None, None)
            url = self.fake.url
        self.config.ollama_url = url
        self.config.approval = "auto-edit"
        self.root = tk.Tk()
        self.addCleanup(self.destroy)
        self.app = gui.App(self.root, self.store, self.config)
        self.pump(0.5)
        return self.app

    def destroy(self):
        try:
            self.app.shutdown()
        except tk.TclError:
            pass

    def pump(self, seconds=0.2, until=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            if until and until():
                return True
            time.sleep(0.01)
        return False

    def transcript(self):
        return self.app.text.get("1.0", "end")

    def send(self, text):
        self.app.input.insert("1.0", text)
        self.app.input.focus_force()
        self.root.update()
        self.app.input.event_generate("<Return>")
        self.pump(0.1)

    def wait_idle(self, seconds=15):
        self.assertTrue(self.pump(seconds, until=lambda: self.app.agent is None), "request did not finish")
        self.pump(0.2)

    def test_chat_streams_persists_and_survives_restart(self):
        app = self.start([{"content": "Here is code:\n```python\nprint('hi')\n```\nDone."}])
        self.assertIn("connected", app.status_ollama.cget("text"))
        self.assertEqual(app.model_var.get(), "fake-model:latest")
        self.send("Show me code")
        self.wait_idle()
        text = self.transcript()
        self.assertIn("Show me code", text)
        self.assertIn("print('hi')", text)
        self.assertNotIn("```", text)  # fences are rendered, not shown
        self.assertTrue(app.text.tag_ranges("code"))
        self.assertEqual(str(app.send_button.cget("state")), "normal")
        cid = app.current_cid
        # Restart: a brand-new window over the same database shows the history.
        self.app.shutdown()
        self.root = tk.Tk()
        self.app = gui.App(self.root, self.store, self.config)
        self.pump(0.3)
        self.assertTrue(self.app.tree.exists(f"c:{cid}"))
        self.app.tree.selection_set(f"c:{cid}")
        self.pump(0.3)
        self.assertIn("print('hi')", self.transcript())

    def test_long_messages_and_scroll_follow(self):
        long_text = "\n".join(f"Line {i} " + "word " * 30 for i in range(600))
        app = self.start([{"content": long_text}])
        self.send("long please")
        self.wait_idle()
        self.assertIn("Line 599", self.transcript())
        self.assertGreater(app.text.yview()[1], 0.999)  # followed the stream
        app.text.yview_moveto(0.0)  # the user scrolls up to read
        self.pump(0.1)
        app._write("more text\n")
        self.assertLess(app.text.yview()[1], 0.5)  # GoodBot does not yank the view down

    def test_text_can_be_selected_and_copied(self):
        app = self.start([{"content": "Copy this sentence."}])
        self.send("hi")
        self.wait_idle()
        start = app.text.search("Copy this", "1.0")
        app.text.tag_add("sel", start, f"{start}+19c")
        app.text.focus_set()
        app.copy_selection()
        self.assertEqual(self.root.clipboard_get(), "Copy this sentence.")

    def test_stop_interrupts_streaming(self):
        app = self.start([{"content": " ".join(["token"] * 500)}], delay=0.02)
        self.send("talk")
        self.pump(0.6)
        self.assertEqual(str(app.stop_button.cget("state")), "normal")
        self.root.event_generate("<Escape>")
        app.stop()
        self.wait_idle(5)
        self.assertIn("Stopped", app.status_op.cget("text"))
        self.assertIn("Stopped by the user", self.transcript())

    def test_project_task_with_approval_activity_and_git(self):
        script = [{"tool_calls": [("write_file", {"path": "app.py", "content": "print('ok')\n"})]},
                  {"tool_calls": [("run_command", {"command": "python3 app.py"})]},
                  {"content": "Created and ran app.py."}]
        app = self.start(script)
        path = projects.create(self.projects_dir, "gui-proj")
        app.refresh_tree(select=f"p:{path}")
        self.pump(0.2)
        self.assertEqual(app.current_project, path)
        self.send("make app.py")
        self.assertTrue(self.pump(10, until=lambda: app.approval_dialog is not None), "no approval asked")
        app.approval_dialog.answer("yes")
        self.wait_idle()
        self.assertEqual((path / "app.py").read_text(), "print('ok')\n")
        text = self.transcript()
        self.assertIn("> run_command python3 app.py", text)
        self.assertIn("Task summary", text)
        self.assertEqual([r[0] for r in app.activity], ["write_file", "run_command"])
        app.git_action("diff")
        self.pump(1.0, until=lambda: "print('ok')" in app.git_text.get("1.0", "end"))
        self.assertIn("+print('ok')", app.git_text.get("1.0", "end"))

    def test_ollama_unavailable(self):
        app = self.start(url="http://127.0.0.1:9")
        self.pump(1.0, until=lambda: app.ollama_ok is False)
        self.assertIn("unavailable", app.status_ollama.cget("text"))
        self.send("hello?")
        self.wait_idle()
        self.assertIn("Cannot reach Ollama", self.transcript())
        self.assertEqual(str(app.send_button.cget("state")), "normal")

    def test_memory_window(self):
        self.start()
        window = gui.MemoryWindow(self.root, self.store, self.app.font)
        window.editor.insert("1.0", "User likes tea.")
        window.add()
        self.assertEqual(self.store.memories()[0]["content"], "User likes tea.")
        window.listbox.selection_set(0)
        window.on_select()
        window.editor.delete("1.0", "end")
        window.editor.insert("1.0", "User likes coffee.")
        window.save()
        self.assertEqual(self.store.memories()[0]["content"], "User likes coffee.")
        self.store.delete_memory(self.store.memories()[0]["id"])
        window.load()
        self.assertEqual(window.listbox.size(), 0)
        window.window.destroy()

    def test_shortcuts_do_not_edit_the_input(self):
        app = self.start()
        app.input.insert("1.0", "keep this text")
        app.input.mark_set("insert", "1.0")
        app.input.focus_force()
        self.root.update()
        for key in ("<Control-d>", "<Control-t>", "<Control-b>"):
            app.input.event_generate(key)
            self.pump(0.3)
        self.assertEqual(app.input.get("1.0", "end-1c"), "keep this text")

    def test_escape_in_memory_window_does_not_stop_a_task(self):
        app = self.start([{"content": " ".join(["token"] * 300)}], delay=0.03)
        self.send("talk")
        self.pump(0.5)
        window = gui.MemoryWindow(self.root, self.store, app.font)
        window.listbox.focus_force()
        self.root.update()
        window.listbox.event_generate("<Escape>")
        self.pump(0.3)
        self.assertIsNotNone(app.agent, "Esc in the Memory window stopped the task")
        app.stop()
        self.wait_idle(5)

    def test_resize_keeps_layout_usable(self):
        app = self.start()
        for geometry in ("800x500", "1920x1080", "760x480"):
            self.root.geometry(geometry)
            self.pump(0.2)
            self.assertGreater(app.input.winfo_height(), 20)
            self.assertGreater(app.text.winfo_width(), 200)


if __name__ == "__main__":
    unittest.main()
