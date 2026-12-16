"""A plain terminal interface for machines without a display (e.g. over SSH).

It uses the same core as the graphical interface. Type /help for commands.
"""

import sys
import threading
from pathlib import Path

from . import __version__, git, projects
from .agent import Agent
from .ollama import Client, OllamaError

HELP = """Commands:
  /models                 list installed Ollama models
  /model NAME             use a model
  /projects               list projects
  /project NAME           work on a project (creates it if missing)
  /chat                   leave the project; plain conversation
  /new                    start a new conversation
  /history                list conversations here; /open ID to resume one
  /memory                 list memories; /remember TEXT; /forget ID
  /status /diff /log      Git information for the current project
  /commit MESSAGE         commit all project changes
  /quit                   exit (Ctrl+C stops a running answer)"""


class TerminalApp:
    """Read-eval-print loop over the GoodBot core."""

    def __init__(self, store, config, save_config):
        """Keep shared state; save_config persists settings changes."""
        self.store = store
        self.config = config
        self.save_config = save_config
        self.project = None
        self.conversation = None
        self.streaming = False

    def emit(self, kind, data):
        """Print agent events as they happen."""
        if kind == "text":
            sys.stdout.write(data["text"])
            sys.stdout.flush()
            self.streaming = True
            return
        if self.streaming and kind not in ("thinking", "stats"):
            print()
            self.streaming = False
        if kind == "tool_call":
            args = ", ".join(f"{k}={str(v)[:60]!r}" for k, v in data["args"].items())
            print(f"  -> {data['name']}({args})")
        elif kind == "tool_result":
            lines = data["result"].splitlines() or [""]
            print(f"  {'ok' if data['ok'] else 'FAILED'}: " + "\n      ".join(lines[:8]) +
                  ("\n      ..." if len(lines) > 8 else ""))
        elif kind in ("error", "note", "summary"):
            print(("ERROR: " if kind == "error" else "") + data["text"])

    def approve(self, kind, title, detail):
        """Ask on the terminal; returns yes / all / no."""
        print(f"\n[approval] {title}\n{detail}")
        answer = input("Approve? [y]es / [a]ll for this request / [N]o: ").strip().lower()
        return {"y": "yes", "yes": "yes", "a": "all", "all": "all"}.get(answer, "no")

    def ask(self, prompt):
        """Send one message, running the agent on a thread so Ctrl+C can stop it."""
        if self.conversation is None:
            self.conversation = self.store.create_conversation(
                "New task" if self.project else "New conversation", project=self.project)
        agent = Agent(self.store, self.config, self.conversation, self.emit, self.approve)
        # Approvals need input(), so the agent runs in the foreground; Ctrl+C cancels it.
        worker = threading.Thread(target=agent.run, args=(prompt,), daemon=True)
        worker.start()
        try:
            while worker.is_alive():
                worker.join(0.2)
        except KeyboardInterrupt:
            agent.cancel()
            worker.join(10)
        if self.streaming:
            print()
            self.streaming = False

    def command(self, line):
        """Handle a slash command. Returns False to quit."""
        name, _, arg = line.partition(" ")
        arg = arg.strip()
        try:
            if name in ("/quit", "/exit"):
                return False
            if name == "/help":
                print(HELP)
            elif name == "/models":
                for model in Client(self.config.ollama_url).models():
                    print(("* " if model == self.config.model else "  ") + model)
            elif name == "/model":
                self.config.model = arg
                self.save_config(self.config)
                print(f"Model: {arg or '(first available)'}")
            elif name == "/projects":
                for path in projects.list_projects(self.config.projects_dir, self.store.external_projects()):
                    print(f"  {path.name:24} {path}")
            elif name == "/project":
                path = Path(self.config.projects_dir).expanduser() / arg
                if not path.is_dir():
                    path = projects.create(self.config.projects_dir, arg)
                    print(f"Created {path}")
                self.project, self.conversation = path.resolve(), None
                print(f"Project: {self.project}")
            elif name == "/chat":
                self.project, self.conversation = None, None
            elif name == "/new":
                self.conversation = None
                print("New conversation.")
            elif name == "/history":
                for row in self.store.conversations(self.project):
                    print(f"  {row['id']:4}  {row['title']}")
            elif name == "/open":
                row = self.store.conversation(int(arg))
                if not row:
                    print("No such conversation.")
                else:
                    self.conversation = row["id"]
                    self.project = Path(row["project"]) if row["project"] else None
                    for message in self.store.messages(row["id"])[-10:]:
                        if message["role"] in ("user", "assistant") and message["content"]:
                            print(f"[{message['role']}] {message['content'][:500]}")
            elif name == "/memory":
                for memory in self.store.memories():
                    print(f"  {memory['id']:4}  {memory['content']}")
            elif name == "/remember":
                self.store.add_memory(arg)
                print("Saved.")
            elif name == "/forget":
                self.store.delete_memory(int(arg))
                print("Deleted.")
            elif name in ("/status", "/diff", "/log", "/commit"):
                if not self.project:
                    print("Open a project first.")
                elif name == "/commit":
                    print(git.commit(self.project, arg))
                else:
                    print({"/status": git.status, "/diff": git.diff, "/log": git.log}[name](self.project))
            else:
                print("Unknown command. /help lists commands.")
        except (OllamaError, git.GitError, projects.ProjectError, ValueError) as error:
            print(f"Error: {error}")
        return True

    def loop(self):
        """Run until /quit or end of input."""
        print(f"GoodBot {__version__} (terminal). /help for commands.")
        while True:
            where = self.project.name if self.project else "chat"
            try:
                line = input(f"[{where}] > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not line:
                continue
            if line.startswith("/"):
                if not self.command(line):
                    return
            else:
                self.ask(line)
