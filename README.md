# GoodBot — The People's Workforce

**Built locally. Runs locally. Belongs to the user.**

GoodBot is a lightweight, local-first, open-source AI assistant for the Linux
desktop, built around user autonomy, privacy, accessibility and independence
from paid cloud services. It talks to local models through
[Ollama](https://ollama.com), remembers what you tell it to remember, and can
work on software projects: it reads and writes files, runs programs and tests
in a sandbox, and shows you every step it takes.

GoodBot does not try to compete with Claude, Codex or other commercial
assistants. It is a personal companion with persistent memory, local models,
project management and practical computer tools.

**Status:** version 1.0.0 completes the original development cycle. GoodBot is
maintained; future changes are made when there is a concrete reason for them.

![GoodBot working on a project](docs/screenshots/project.png)

*Real capture (Xvfb, qwen3:1.7b on CPU). The small model keeps breaking its own
test file; every tool call, failure and syntax warning is visible in the
transcript and the Activity panel. More: [chat](docs/screenshots/chat.png),
[Git diff panel](docs/screenshots/diff.png).*

## Philosophy

- **Local first.** Models, conversations, memories and projects stay on your
  computer. No account, subscription or cloud API is required.
- **Transparent.** Every tool call, file change and command (with its exit code
  and output) appears in the transcript and in the Activity panel. Progress in
  the status bar is the real round and elapsed time, not an animation.
- **You stay in control.** Esc stops any answer or command. GoodBot asks before
  running commands, never pushes to remote repositories, and commits only when
  you ask.
- **Small and dependable.** One Python package, standard library only. Ugly
  but reliable: a dense, classic desktop window that starts fast.

## Features

| Area | What works |
| --- | --- |
| Conversation | Streaming chat with any installed Ollama model, model selector, history in a sidebar, new/rename/delete conversations, Stop (Esc) |
| Memory | Short notes that GoodBot includes in every conversation. The model can save one when you ask it to remember something; you can view, edit and delete them in Tools > Memory |
| Projects | Folders in `~/GoodBotProjects` (created with Git), or any existing folder opened as a project |
| Tools | `list_dir`, `read_file`, `write_file`, `edit_file`, `search`, `run_command`, `run_tests`, `save_memory`, all with declared contracts and validation |
| Safety | Paths cannot leave the project folder; commands run in Bubblewrap (no network, only the project writable, personal files hidden); approvals before commands |
| Git | Status, diff (including new files), log and commit from the Git menu or panel |
| Recovery | Invalid or malformed tool calls are returned to the model as errors it can correct; crashes, timeouts and failed programs are reported, never hidden |

### Verified and experimental

**Verified** by the automated test suite and by live runs with qwen3 models
(see [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)): installation, the desktop
window and terminal mode, streaming chat and stopping it, memory, conversation
history across restarts, independent projects, creating files, running
programs and tests, recovering from invalid tool calls and failed programs,
Git inspection, and clear errors when Ollama is unavailable.

**Experimental:** autonomous application development. GoodBot gives the model
the tools and reports every step honestly, but whether a multi-file task
succeeds depends on the model. In the acceptance run neither qwen3:8b nor
qwen3:1.7b (on CPU) completed a small to-do application, and single-file edits
sometimes needed a retry. Review the diff before you commit anything.

## Requirements

- Linux (developed on Linux Mint 22 / Ubuntu 24.04). Python 3.10 or newer.
- `python3-tk` for the window (`goodbot --cli` works without it).
- `bubblewrap` for the command sandbox (recommended; without it every command
  needs your approval and runs unsandboxed).
- `git` for project history.
- [Ollama](https://ollama.com) with at least one model. Models with tool
  calling work best for projects; `qwen3:8b` is the reference model.

On Linux Mint / Ubuntu:

```sh
sudo apt install python3-tk bubblewrap git
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3:8b
```

## Install

```sh
git clone https://github.com/Rdrgo1/GoodBot.git
cd GoodBot
./install.sh
```

The installer copies GoodBot to `~/.local/share/goodbot/app`, creates the
`goodbot` command in `~/.local/bin` and adds GoodBot to the applications menu.
It installs no Python packages and needs no root. `./install.sh --uninstall`
removes the program and keeps your data.

To run without installing: `python3 -m goodbot` from the repository folder.

If `goodbot` is not found after installing, log out and back in (Linux Mint and
Ubuntu add `~/.local/bin` to `PATH` at login once the folder exists), or run
`~/.local/bin/goodbot`.

Other distributions: install Python 3.10+, Tk for Python (`python3-tkinter` on
Fedora, `tk` on Arch), `bubblewrap`, `git` and Ollama with your package
manager, then run `./install.sh` the same way.

## Run

```sh
goodbot          # desktop window
goodbot --cli    # terminal interface (SSH, no display)
```

Where GoodBot keeps things:

| Path | Contents |
| --- | --- |
| `~/.config/goodbot/config.json` | Settings |
| `~/.local/share/goodbot/goodbot.sqlite3` | Conversations, messages, memories |
| `~/.local/share/goodbot/goodbot.log` | Application log |
| `~/GoodBotProjects/` | Your projects (changeable in Settings) |

## Using GoodBot

**Chat.** Select *Chats* in the sidebar, type, press Enter (Shift+Enter for a
new line). Code blocks are shown in a monospace box; Edit > Copy Last Code
Block copies the latest one.

**Memory.** Say "remember that I prefer short answers" and the model stores it,
or add it yourself in Tools > Memory (Ctrl+M). Memories are plain text you can
edit or delete at any time.

**Work on a project.** File > New Project (Ctrl+Shift+N), then describe a
task, for example:

> Create calc.py with add, subtract, multiply and divide, and test_calc.py with
> unittest tests. Run the tests and fix any failures.

GoodBot inspects the folder, writes files, runs the tests and finishes with a
*Task summary* listing created and modified files and every command with its
exit code. Then you can:

- review: Git > Diff (Ctrl+D) shows all changes, including new files;
- accept: Git > Commit All;
- ask for corrections: reply in the same conversation.

**Terminal mode.** `goodbot --cli` uses the same conversations, memories and
projects as the window. Type a message to chat, or use commands: `/models`,
`/model NAME`, `/projects`, `/project NAME` (creates it if missing), `/chat`,
`/new`, `/history`, `/open ID`, `/memory`, `/remember TEXT`, `/forget ID`,
`/status`, `/diff`, `/log`, `/commit MESSAGE`, `/quit`. Ctrl+C stops a
running answer. Commands that need approval are confirmed at the prompt.

**Ollama.** GoodBot talks to Ollama over its local HTTP API
(`http://127.0.0.1:11434` by default; another machine can be set in Settings).
The model list comes from Ollama (F5 refreshes it). Models without tool support
still chat; project work needs a tool-capable model.

**Approvals.** Settings > Approval chooses what needs confirmation:

| Mode | File writes | Commands |
| --- | --- | --- |
| `ask` | ask | ask |
| `auto-edit` (default) | automatic | ask |
| `auto` | automatic | automatic in the sandbox; ask when there is no sandbox |

The approval dialog shows the exact command or file content.
*Approve All for This Request* stops asking until the current request ends.

**Keyboard.** Enter send · Esc stop · Ctrl+N new conversation · Ctrl+Shift+N
new project · Ctrl+O open folder · Ctrl+M memory · Ctrl+D diff · Ctrl+T run
tests · Ctrl+J log panel · Ctrl+B side panel · Ctrl++ / Ctrl+- text size ·
F5 refresh models · F2 rename · Delete delete conversation.

## Settings

Tools > Settings (Ctrl+,) or `~/.config/goodbot/config.json`:

| Key | Default | Meaning |
| --- | --- | --- |
| `ollama_url` | `http://127.0.0.1:11434` | Ollama server |
| `model` | first installed | Model name |
| `projects_dir` | `~/GoodBotProjects` | Where new projects are created |
| `approval` | `auto-edit` | See above |
| `sandbox` | `auto` | `auto` uses Bubblewrap when it works, `off` disables it |
| `think` | `false` | Ask hybrid reasoning models to think first (slower; reasoning shown in grey) |
| `command_timeout` | `120` | Seconds before a command is killed |
| `max_steps` | `24` | Model rounds per request |
| `context_tokens` | `8192` | Context window requested from Ollama |

## Limitations

- Results depend on the model. Small models (1-4B parameters) often stop
  early, write files in the wrong place or produce invalid calls. GoodBot
  reports and recovers from these, but it cannot make a small model competent.
  Use the largest tool-capable model your machine runs comfortably.
- The sandbox needs unprivileged user namespaces (standard on Mint, Ubuntu,
  Fedora and Debian). Inside the sandbox commands have no network access, so
  `pip install` or `npm install` must be run by you in a terminal.
- Programs run by the agent must exit on their own. Servers, GUIs and
  interactive programs are killed at the timeout.
- The sandbox reduces risk; it is not a security guarantee. Bubblewrap hides
  your home folder and blocks network access for commands, but it shares the
  kernel with your system, and path checks protect against mistakes, not
  against a hostile process already running as your user. Without Bubblewrap,
  commands run with your normal permissions (always after approval). Use
  GoodBot on projects you trust and review what it does. See
  [SECURITY.md](SECURITY.md).
- One request runs at a time. Switching conversations is disabled while a
  request runs.
- The GUI has been tested with Tk 8.6 on X11 (Xvfb with Openbox) and in a
  headless test suite; Wayland sessions work through XWayland.
- Reasoning-only models ignore `think: false`; their reasoning is separated
  from the answer and shown in grey, but it costs time.

## Optional integrations

None are required. GoodBot needs only a reachable Ollama server; it can point
to Ollama on another machine through `ollama_url`. When Ollama is unavailable
the status bar says so, chat requests fail with a clear message, and memory,
projects, Git and tests keep working. There is no Codex or cloud integration in
this release.

## Tests

```sh
python3 -m unittest discover -s tests -t . -v               # 65 tests; GUI tests skip without a display
xvfb-run -a python3 -m unittest discover -s tests -t . -v   # include the GUI tests
python3 -m tests.acceptance --model qwen3:8b                # scenarios against a real model
```

The unit tests use a scripted fake Ollama server and need no model. Sandbox
tests skip when Bubblewrap cannot run. See
[docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) for the latest acceptance results.

## Documentation

- [Architecture](docs/ARCHITECTURE.md): modules, data flow and design decisions
- [History](docs/HISTORY.md): how GoodBot got here, and what v0.1.0 measured
- [Acceptance report](docs/ACCEPTANCE.md) · [Release notes](docs/RELEASE_NOTES_1.0.0.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)

## Credits

Created by Rodrigo de Oliveira. Earlier versions were developed as AIAgent,
GoodBotDev and GoodBot II. The 1.0 consolidation was done with the help of
Claude (Anthropic). GoodBot relies on [Ollama](https://ollama.com) and on the
open models you choose to run; each keeps its own license.

## License

[MIT](LICENSE) © 2026 Rodrigo de Oliveira.
