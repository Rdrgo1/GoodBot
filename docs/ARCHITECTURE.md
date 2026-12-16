# Architecture

GoodBot 1.0 is one Python package, `goodbot/`, using only the standard
library: about 3,100 lines (a third of it the window), one process, one database.

```text
 gui.py (Tk thread) ──queue──┐          cli.py (terminal)
          │                  │               │
          └──────── agent.py (worker thread) ┘
                      │        │        │
              ollama.py   tools.py   store.py ── SQLite (~/.local/share/goodbot)
              (HTTP)        │    │
                     sandbox.py  git.py
                     (bwrap)     (git CLI)
```

| Module | Responsibility |
| --- | --- |
| `config.py` | XDG paths, settings file, validation of hand-edited values |
| `store.py` | SQLite: conversations, messages (with tool calls and results), memories, opened folders |
| `ollama.py` | Ollama HTTP client: model list, streaming chat, cancellation by closing the socket |
| `toolcalls.py` | Read tool calls from the API field or from text (`<tool_call>` blocks, JSON); separate reasoning from answers |
| `tools.py` | Tool contracts, argument validation, path containment, file and search tools |
| `sandbox.py` | Command execution with Bubblewrap, timeouts, process-group kill, test-runner detection |
| `agent.py` | The request loop: context, streaming, validation, approval, execution, limits, summary |
| `git.py` | status / diff / log / init / commit through the git CLI |
| `projects.py` | Create and list project folders outside the source tree |
| `gui.py` | Desktop window (Tkinter) |
| `cli.py` | Terminal interface |

## The request loop

`Agent.run(prompt)` handles one user message:

1. Store the user message.
2. Build the context: system prompt (identity, project rules, saved
   memories) plus the last `context_messages` stored messages.
3. Stream the reply from Ollama. Text, reasoning and statistics go to the
   interface as events.
4. Extract tool calls. Native `tool_calls` are preferred; if none, text
   formats used by small models are parsed. Undecodable call blocks become an
   error message for the model.
5. For each call: validate against the contract → ask for approval if the
   policy requires it → run → store the result (success or error) as a `tool`
   message.
6. Repeat until the model answers without tool calls, the user stops, or a
   limit is hit.

Limits, all reported in the transcript when they trigger:

| Limit | Value | Where |
| --- | --- | --- |
| Model rounds per request | `max_steps` (24) | `agent.py` |
| Consecutive invalid calls | 4 | `MAX_INVALID_CALLS` |
| Identical consecutive calls | 3 | `MAX_REPEATS` |
| Automatic "continue" after a failed step | 1 | `MAX_NUDGES` |
| Command run time | `command_timeout` (120 s) | `sandbox.py` |
| Command output kept | 12,000 characters (head and tail) | `sandbox.py` |
| File read / write | 256 KiB / 1 MiB | `tools.py` |

When a project request changed files or ran commands, a *Task summary* note
lists the changes, the commands with exit codes and `git diff --stat`.

## Threads

The Tk main loop owns every widget. The agent, Git actions, test runs and
Ollama health checks run on daemon threads that receive plain values and a
`queue.Queue`, and only put events on it. The GUI drains the queue every
40 ms. Worker code must not reference the `App` object: if a worker holds
the last reference to a Tk object, Python can destroy it on the wrong thread
and Tcl aborts the process (this happened during development and is covered
by the GUI tests).

Approvals block the worker on a `threading.Event` that the dialog sets. Stop
and Quit always answer pending approvals, so a worker never waits forever.

## Data

Messages are stored as they happen, including tool calls (in `meta`) and
results, so restarting GoodBot restores the full transcript and the model
receives the same history. `note` messages (errors, summaries) are shown to
the user but never sent to the model.

## Design decisions

- **Standard library only.** The v0.1.0 runtime needed `ollama`, `pydantic`
  and nine transitive packages. Streaming NDJSON over `http.client` and
  hand-written validation of eight small contracts are simpler than keeping
  them.
- **Tkinter.** v0.1.0 had no graphical interface. Tk ships with Python
  (`python3-tk` on Debian-based systems), starts instantly and fits the
  "dense, classic desktop tool" goal.
- **One agent.** DebugBot and JanitorBot were prompts around a single-file
  verifier. Debugging and cleanup are ordinary requests to the same agent.
- **Projects are plain folders.** No cloning, no copies of GoodBot, no
  dependency on the state of GoodBot's own checkout.
- **Sandbox by default, approval otherwise.** Bubblewrap mounts the system
  read-only, hides `/home`, `/root`, `/tmp` and `/run`, mounts only the
  project read-write, and removes network access. Without a working
  Bubblewrap every command requires approval.
- **Accept imperfect models.** Text tool calls, a bare `</think>`, string
  arguments and numbers where strings are expected are all handled, because
  local models produce them.
