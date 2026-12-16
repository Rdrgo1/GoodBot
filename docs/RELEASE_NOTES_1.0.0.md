# GoodBot 1.0.0 — release notes

GoodBot 1.0.0 is a small desktop assistant for Linux that talks to local
models through Ollama. It closes this development cycle. The v0.1.0
"workforce" (job journal, specialist bots, Academy, benchmarks) was replaced
by one agent loop, a Tkinter window and about 3,100 lines of standard-library
Python.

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

## Requirements

Linux with Python 3.10+, Tk (`python3-tk`), Git, Bubblewrap (recommended) and
Ollama with a tool-capable model. qwen3:8b is recommended. No Python packages
are needed.

## Install

```sh
git clone https://github.com/Rdrgo1/GoodBot.git
cd GoodBot && ./install.sh
goodbot
```

## Known limitations

- Results depend on the model. In this release's acceptance run qwen3:8b
  (CPU only) passed 12 of 14 live scenarios. It handled single-file tasks but
  could not build a small multi-file application. See
  [ACCEPTANCE.md](ACCEPTANCE.md).
- The GUI was tested with Xvfb and Openbox, not on Cinnamon or Wayland. It
  was not tested on a GPU.
- Commands run by the agent have no network access and must exit on their
  own. Servers and GUI programs are stopped at the timeout.
- One request runs at a time.
- There is no Codex or cloud integration in this release.

## Upgrading from 0.1.0

0.1.0 kept its data inside the source tree (`workspace/`, `logs/`). 1.0.0
does not read that data. Copy any projects you want to keep into
`~/GoodBotProjects`. The 0.1.0 code remains available at tag `v0.1.0`.
