# Changelog

## 1.0.0 — 2026-12-16

"The People's Workforce". First stable release; it completes the original
development cycle and starts maintenance-oriented development. GoodBot was
rebuilt around a small, working core; see [docs/HISTORY.md](docs/HISTORY.md)
for why.

### Added
- Desktop window (Tkinter): projects and conversations sidebar, streaming
  transcript with code formatting, Activity panel with every tool call and its
  full result, Git/Tests panel, log panel, status bar with model, Ollama state,
  sandbox state, approval mode, current round and elapsed time.
- Terminal interface (`goodbot --cli`) on the same core.
- Persistent conversations and memories in SQLite under `~/.local/share/goodbot`.
  Memories can be viewed, edited and deleted.
- Projects as independent folders under `~/GoodBotProjects` (with Git), or any
  existing folder.
- Tools with declared contracts: `list_dir`, `read_file`, `write_file`,
  `edit_file`, `search`, `run_command`, `run_tests`, `save_memory`.
- Approval modes `ask`, `auto-edit` (default) and `auto`; approval dialog
  showing the exact command or content.
- Real interruption (Esc) of model streams and running commands.
- Task summary after project work: changed files, commands and exit codes,
  `git diff --stat`. Git status, diff (including new files), log and commit.
- `install.sh` for a per-user installation with a menu entry; no root, no pip.
- 65 automated tests (fake Ollama server, sandbox, Git, Tk GUI under Xvfb) and
  a live-model acceptance script.

### Changed
- Tool calls that local models print as text (`<tool_call>`, `<tools>`, JSON
  blocks) are executed; malformed calls are returned to the model as
  correctable errors instead of being ignored.
- Reasoning from thinking models (including a bare `</think>`) is separated
  from the answer.
- An empty reply after tokens were generated is reported and retried with
  thinking enabled (works around Ollama 0.40 dropping tool calls whose
  arguments contain tag-like text such as `<name>`).
- A request that Ollama is too slow to answer is reported as slow, not as
  "cannot reach Ollama".
- Commands run in Bubblewrap with the project writable, personal folders
  hidden and no network; without Bubblewrap every command needs approval.
- No Python dependencies: the Ollama client is plain `http.client`.

### Removed
- The v0.1.0 workforce: durable job journal, exact-patch verifier,
  DebugBot, JanitorBot, Academy lessons, benchmarks and demos. Debugging and
  cleanup are ordinary requests to the single agent.
- The old CLI with FAST/AGENT/ENGINEER modes and the assignment journal.
- `requirements.txt` (`ollama`, `pydantic` and nine transitive packages).
- Runtime folders inside the source tree (`workspace/`, `logs/`).

## 0.1.0 — The People's Workforce

First public source release candidate: durable SQLite task steps,
GoodBot/DebugBot/JanitorBot roles sharing one Ollama slot, an FTS5 Academy of
reviewed lessons, independent verification tied to an exact patch digest,
synthetic benchmarks and 87 regression tests. Available at tag `v0.1.0`.
