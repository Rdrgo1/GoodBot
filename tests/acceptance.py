"""Acceptance run against a real Ollama model.

Usage:  python3 -m tests.acceptance --model qwen3:8b [--report FILE]

Every scenario uses a throw-away home directory and approves all actions
automatically. Each check is verified independently of what the model
claims: files are read from disk, tests are re-run by this script, Git is
queried directly. Results depend on the model; small models fail more.
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--report", help="write a Markdown table here")
    parser.add_argument("--only", help="comma-separated scenario numbers")
    args = parser.parse_args()

    home = Path(tempfile.mkdtemp(prefix="goodbot-acceptance-"))
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), XDG_DATA_HOME=str(home / ".local/share"))
    from goodbot import config as config_module, git, projects, sandbox
    from goodbot.agent import Agent
    from goodbot.ollama import Client
    from goodbot.store import Store

    settings = config_module.Config(ollama_url=args.url, model=args.model, approval="auto",
                                    projects_dir=str(home / "GoodBotProjects"), command_timeout=60, max_steps=16)
    db = config_module.data_dir() / "goodbot.sqlite3"
    store = Store(db)
    results = []

    def run(cid, prompt, cancel_after_chunks=None):
        events = []

        def emit(kind, data):
            events.append((kind, data))
            if cancel_after_chunks and sum(1 for k, _ in events if k in ("text", "thinking")) == cancel_after_chunks:
                agent.cancel()  # stop while the model is still writing
        agent = Agent(store, settings, cid, emit, lambda *a: "yes")
        started = time.monotonic()
        reason = agent.run(prompt)
        return reason, events, time.monotonic() - started

    def record(number, name, passed, detail):
        results.append((number, name, "PASS" if passed else "FAIL", detail))
        print(f"[{'PASS' if passed else 'FAIL'}] {number}. {name}: {detail}", flush=True)

    def reply(cid):
        replies = [m for m in store.messages(cid) if m["role"] == "assistant"]
        if replies:
            return replies[-1]["content"]
        notes = [m["content"] for m in store.messages(cid) if m["role"] == "note"]
        return "(no reply" + (f": {notes[-1]}" if notes else "") + ")"

    def check_tests(path):
        result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-v"], cwd=path,
                                capture_output=True, text=True, timeout=120)
        ran = [line for line in result.stderr.splitlines() if line.startswith("Ran ")]
        return result.returncode == 0 and ran and ran[0] != "Ran 0 tests", (ran[0] if ran else "no tests ran")

    only = set(args.only.split(",")) if args.only else None
    want = lambda n: only is None or str(n) in only
    print(f"GoodBot acceptance with {args.model}; sandbox={'on' if sandbox.bwrap_works() else 'off'}; home={home}")

    if want(3):
        models = Client(args.url).models()
        record(3, "Connect to Ollama", args.model in models, f"{len(models)} models; {args.model} installed")
    if want(4):
        cid = store.create_conversation()
        reason, _, seconds = run(cid, "Reply with one short sentence: what is the capital of France?")
        answer = reply(cid)
        record(4, "Chat with a model", reason == "finished" and "paris" in answer.lower(),
               f"{reason} in {seconds:.0f}s: {answer[:80]!r}")
    if want(5):
        cid = store.create_conversation()
        reason, events, seconds = run(cid, "Write a 600-word essay about the history of computing.",
                                      cancel_after_chunks=20)
        chunks = sum(1 for k, _ in events if k in ("text", "thinking"))
        record(5, "Interrupt a response", reason == "cancelled" and chunks <= 25,
               f"{reason} after {seconds:.1f}s and {chunks} streamed chunks")
    if want(6):
        cid = store.create_conversation()
        run(cid, "Please remember this about me: my favourite editor is VS Code. Use the save_memory tool.")
        saved = [m["content"] for m in store.memories()]
        cid2 = store.create_conversation()
        run(cid2, "Which code editor do I prefer? Answer in one sentence.")
        record(6, "Save and recall a memory", any("vs code" in s.lower() for s in saved) and "vs code" in reply(cid2).lower(),
               f"memories={saved}; answer={reply(cid2)[:80]!r}")

    project = None
    if any(want(n) for n in (7, 8, 9, 10, 11, 13, 14)):
        project = projects.create(settings.projects_dir, "acceptance")
        record(7, "Create an independent project", project.is_dir() and git.is_repo(project), str(project))
    if project and want(8):
        cid = store.create_conversation("New task", project=project)
        run(cid, "Create a file greet.py that defines greet(name) returning 'Hello, <name>!' and, when run as a "
                 "script, prints greet('World').")
        target = project / "greet.py"
        out = subprocess.run([sys.executable, "greet.py"], cwd=project, capture_output=True, text=True) if target.exists() else None
        record(8, "Create a file through the agent", bool(out) and "Hello, World!" in out.stdout,
               f"exists={target.exists()} output={out.stdout.strip() if out else None!r}")
    if project and want(9):
        cid = store.create_conversation("New task", project=project)
        run(cid, "Edit greet.py so greet(name) returns 'Hi, <name>!' instead of 'Hello, <name>!'. Keep the rest.")
        text = (project / "greet.py").read_text() if (project / "greet.py").exists() else ""
        out = subprocess.run([sys.executable, "greet.py"], cwd=project, capture_output=True, text=True) if text else None
        record(9, "Edit an existing file", "Hello, " not in text and bool(out) and out.stdout.strip() == "Hi, World!",
               f"output={out.stdout.strip() if out else None!r}; {text[:100]!r}")
    if project and want(10):
        cid = store.create_conversation("New task", project=project)
        run(cid, "Run greet.py with python3 and tell me exactly what it printed.")
        commands = [m for m in store.messages(cid) if m["role"] == "tool" and m["meta"].get("name") == "run_command"]
        actual = subprocess.run([sys.executable, "greet.py"], cwd=project, capture_output=True, text=True).stdout.strip()
        record(10, "Run a simple program", bool(actual) and any(actual in m["content"] for m in commands)
               and actual in reply(cid), f"program prints {actual!r}; {len(commands)} command(s); reply={reply(cid)[:80]!r}")
    if project and want(11):
        cid = store.create_conversation("New task", project=project)
        run(cid, "Write test_greet.py with unittest tests for greet(), then run the tests with run_tests.")
        ok, detail = check_tests(project)
        record(11, "Run tests", ok, detail)
    if project and want(13):
        (project / "average.py").write_text("def average(values):\n    return sum(values) / len(value)\n\n"
                                            "print(average([2, 4, 6]))\n")
        cid = store.create_conversation("New task", project=project)
        run(cid, "Run average.py. It crashes; find the bug, fix it, and run it again.")
        out = subprocess.run([sys.executable, "average.py"], cwd=project, capture_output=True, text=True)
        record(13, "Recover from an execution failure", out.returncode == 0 and "4.0" in out.stdout,
               f"exit={out.returncode} output={out.stdout.strip()!r}")
    if project and want(14):
        diff = git.diff(project)
        record(14, "Inspect changes through Git", "greet.py" in diff and git.status(project) != "",
               f"{len(diff.splitlines())} diff lines; status: {git.status(project).splitlines()[1:4]}")
    if want(15):
        reopened = Store(db)
        conversations = reopened.conversations(all_projects=True)
        total = sum(len(reopened.messages(c["id"])) for c in conversations)
        record(15, "Restart and recover state", bool(conversations) and total > 0,
               f"{len(conversations)} conversations, {total} messages, {len(reopened.memories())} memories after reopen")
    if want(17):
        saved_url = settings.ollama_url
        settings.ollama_url = "http://127.0.0.1:9"
        cid = store.create_conversation()
        reason, events, _ = run(cid, "hello")
        settings.ollama_url = saved_url
        errors = [d["text"] for k, d in events if k == "error"]
        record(17, "External integration unavailable", reason == "error" and errors and "Cannot reach" in errors[0],
               errors[0][:90] if errors else "no error reported")
    if want(18):
        app = projects.create(settings.projects_dir, "todo-app")
        cid = store.create_conversation("New task", project=app)
        reason, _, seconds = run(cid, (
            "Build a small command-line to-do app in todo.py. Commands: 'python3 todo.py add TEXT' adds an item, "
            "'python3 todo.py list' prints numbered items, 'python3 todo.py done N' removes item N. Store items in "
            "todo.json in the current directory. Put the logic in functions add_item, list_items and remove_item "
            "that take the file path as first argument. Write test_todo.py with unittest tests that use a temporary "
            "file. Run the tests and fix any failures."))
        ok, detail = check_tests(app)
        steps = []
        for command in (["add", "buy milk"], ["add", "write code"], ["done", "1"], ["list"]):
            steps.append(subprocess.run([sys.executable, "todo.py", *command], cwd=app, capture_output=True,
                                        text=True, timeout=20) if (app / "todo.py").exists() else None)
        listed = steps[-1].stdout if steps[-1] else ""
        works = "write code" in listed and "buy milk" not in listed
        record(18, "Build a small working application", ok and works,
               f"{reason} in {seconds:.0f}s; own tests: {detail}; manual run list -> {listed.strip()[:60]!r}")

    passed = sum(1 for r in results if r[2] == "PASS")
    print(f"\n{passed}/{len(results)} checks passed with {args.model}.")
    if args.report:
        lines = ["| # | Scenario | Result | Evidence |", "|---|---|---|---|"]
        lines += [f"| {n} | {name} | {status} | {detail.replace('|', '/')} |" for n, name, status, detail in results]
        Path(args.report).write_text("\n".join(lines) + "\n")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
