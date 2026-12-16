# GoodBot v1.0.0 — The People's Workforce

**Built locally. Runs locally. Belongs to the user.**

GoodBot is a lightweight, local-first, open-source AI assistant for the Linux
desktop, built around user autonomy, privacy, accessibility and independence
from paid cloud services. It is not meant to compete with Claude or Codex: it
is a personal companion with persistent memory, local models, project
management and practical computer tools. No account, subscription, telemetry
or cloud API is needed.

Version 1.0.0 completes GoodBot's original development cycle and starts
maintenance-oriented development. The v0.1.0 "workforce" (job journal,
specialist bots, Academy, benchmarks) was replaced by one agent loop, a
classic Tkinter window and about 3,100 lines of standard-library Python.

## What you get

- A desktop window with chat, projects, an Activity panel with every tool
  call, Git and test buttons, a log panel and a status bar with real progress.
  The same core also runs in a terminal with `goodbot --cli`.
- Streaming chat with any Ollama model, stoppable with Esc.
- Memories you can view, edit and delete.
- Project work in `~/GoodBotProjects/<name>` or in any folder you open: read,
  write and edit files, search, run commands and tests in a Bubblewrap sandbox
  without network access, with approval rules you choose.
- A summary after each task (files, commands, exit codes, diff stat), and Git
  status, diff, log and commit. GoodBot never pushes.

## Verified and experimental

Verified by 65 automated tests and live runs with qwen3 models: install, the
window and terminal mode, streaming chat and stopping it, memory, history
across restarts, independent projects, creating files, running programs and
tests, recovering from invalid tool calls and failed programs, Git
inspection, and clear errors when Ollama is down. The owner also tested the
release on a Linux Mint workstation.

Experimental: autonomous application development. Success depends on the
model. In the acceptance run, small models on CPU did not complete a small
multi-file application, and single-file edits sometimes needed a retry.
Always review the diff before committing.

## Requirements

Linux with Python 3.10+, Tk (`python3-tk`), Git, Bubblewrap (recommended) and
Ollama with a tool-capable model. qwen3:8b is recommended. No Python packages
are needed.

## Install

```sh
sudo apt install python3-tk bubblewrap git      # Linux Mint / Ubuntu / Debian
curl -fsSL https://ollama.com/install.sh | sh && ollama pull qwen3:8b
git clone https://github.com/Rdrgo1/GoodBot.git
cd GoodBot && ./install.sh
goodbot                                          # or: goodbot --cli
```

## Known limitations

- Results depend on the model. In this release's acceptance run qwen3:8b
  (CPU only) passed 12 of 14 live scenarios. It handled single-file tasks but
  could not build a small multi-file application. See
  [ACCEPTANCE.md](ACCEPTANCE.md).
- The GUI was tested with Xvfb and Openbox, not on Cinnamon or Wayland. It
  was not tested on a GPU.
- The Bubblewrap sandbox reduces risk but is not a security guarantee; it
  shares the kernel with your system. Without Bubblewrap, every command asks
  for approval and runs with your normal permissions. See SECURITY.md.
- Commands run by the agent have no network access and must exit on their
  own. Servers and GUI programs are stopped at the timeout.
- One request runs at a time.
- There is no Codex or cloud integration in this release.

## Upgrading from 0.1.0

0.1.0 kept its data inside the source tree (`workspace/`, `logs/`). 1.0.0
does not read that data. Copy any projects you want to keep into
`~/GoodBotProjects`. The 0.1.0 code remains available at tag `v0.1.0`.
