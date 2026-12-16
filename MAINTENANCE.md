# Maintenance guide

## Where to look

| Change | File |
| --- | --- |
| A tool's behavior or contract | `goodbot/tools.py` (`TOOL_SPECS`, `Workspace.tool_*`) |
| What needs approval | `goodbot/agent.py` (`Agent._authorize`) |
| Sandbox mounts and limits | `goodbot/sandbox.py` (`build_bwrap`, `run`) |
| How model output is interpreted | `goodbot/toolcalls.py` |
| System prompts and loop limits | `goodbot/agent.py` (top of file) |
| Settings and defaults | `goodbot/config.py` |
| Window, menus, shortcuts | `goodbot/gui.py` |
| Database schema | `goodbot/store.py` (`SCHEMA`; add columns with `ALTER TABLE` guarded by a check) |

## Rules

1. Tk widgets are touched only on the Tk thread. Worker functions receive the
   event queue and plain values, never the `App` (see docs/ARCHITECTURE.md).
2. Every new tool needs a contract in `TOOL_SPECS`, a `kind` (`read`,
   `write`, `command`, `memory`) that decides approval, path checks through
   `Workspace.resolve`, and tests in `tests/test_tools.py`.
3. Errors a model can fix are raised as `ToolError`; the loop sends the
   message back to the model. Never let a model-caused error reach the user
   as a traceback.
4. Keep limits as named constants with a comment stating unit and purpose.

## Verify a change

```sh
python3 -m unittest discover -s tests -t . -v
xvfb-run -a python3 -m unittest discover -s tests -t . -v   # with GUI tests
python3 -m tests.acceptance --model qwen3:8b                # live model, optional
```

`tests/fake_ollama.py` is a scripted Ollama stand-in: give it a list of
replies (text, tool calls, errors, truncated streams) to test the loop
deterministically. Run the GUI by hand for interface changes; a passing GUI
test does not prove the window looks right.

## Release

1. Update `__version__` in `goodbot/__init__.py`, `CHANGELOG.md` and
   `docs/ACCEPTANCE.md`.
2. Run the full suite with a display and the acceptance script.
3. Tag `vX.Y.Z` on the merged commit and publish release notes.
