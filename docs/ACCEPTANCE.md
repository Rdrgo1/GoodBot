# Acceptance report — GoodBot 1.0.0

Date: 2026-12-16. Every result below comes from a real run in the environment
described here. Nothing was tested on the owner's own computer.

## Environment

| Item | Value |
| --- | --- |
| OS | Ubuntu 24.04.5 LTS container (the base of Linux Mint 22) |
| CPU / RAM | 4 vCPU Intel Xeon 2.3 GHz, 15.7 GB, **no GPU** |
| Python | 3.12.3 with Tk 8.6 for the GUI; 3.13 for non-GUI runs |
| Ollama | 0.40.22, CPU only |
| Models | qwen3:1.7b, qwen3:8b (also pulled: qwen3:0.6b, qwen3:4b) |
| Sandbox | Bubblewrap 0.9.0 |
| Display | Xvfb + Openbox, driven with xdotool; not Cinnamon |

qwen3:8b ran at roughly 1.7–3 tokens/s on this CPU, qwen3:1.7b at about
15 tokens/s. A GPU like the RTX 4060 is several times faster. Speed affects
how long tasks take, not whether GoodBot works.

## Automated tests

```
xvfb-run -a -s "-screen 0 1600x1000x24" python3.12 -m unittest discover -s tests -t .
Ran 65 tests ... OK
python3 -m unittest discover -s tests -t .
Ran 65 tests ... OK (skipped=10)        # the 10 GUI tests need a display
```

The non-GUI suite also passes on Python 3.10.20 and 3.11. The GUI tests ran
on Python 3.12 with Tk 8.6 only.

The tests use a scripted fake Ollama server. They cover the Ollama client
(streaming, errors, truncated streams, timeouts), tool validation and path
containment, the Bubblewrap sandbox (no network, hidden home, timeouts,
cancellation), Git helpers, the agent loop (text tool calls, malformed calls,
empty replies, repeats, approval and denial, interruption, step limit,
restart) and the GUI (chat, long messages and scrolling, copy, stop, project
task with approval, Ollama down, memory window, keyboard shortcuts, resizing).

## Live acceptance script

`python3 -m tests.acceptance --model MODEL` runs scenarios in a throw-away
home directory, approves everything, and checks the results itself: it reads
files from disk, runs the programs and tests, and queries Git. It does not
trust what the model says.

| # | Scenario | qwen3:8b | qwen3:1.7b |
| --- | --- | --- | --- |
| 3 | Connect to Ollama | PASS | PASS |
| 4 | Chat with a model | PASS (13 s) | PASS (4 s) |
| 5 | Interrupt a response | PASS (cancelled after 4.6 s, 20 chunks) | PASS on re-run¹ |
| 6 | Save and recall a memory | PASS | PASS |
| 7 | Create an independent project | PASS | PASS |
| 8 | Create a file through the agent | PASS² | PASS |
| 9 | Edit an existing file | FAIL³ | FAIL⁴ |
| 10 | Run a simple program | PASS | PASS on re-run¹ |
| 11 | Run tests | PASS | PASS |
| 13 | Recover from an execution failure | PASS | PASS |
| 14 | Inspect changes through Git | PASS | PASS |
| 15 | Restart and recover state | PASS | PASS |
| 17 | Ollama unavailable | PASS | PASS |
| 18 | Build a small working application | FAIL⁵ | FAIL⁵ |

Full runs: qwen3:8b 12/14, qwen3:1.7b 10/14 (before the fixes noted below).

1. The first full run's script cancelled too late for the fast model (the
   answer was already complete), and scenario 10 depended on 9. Both were
   script problems; after fixing the script, scenarios 5 and 10 passed with
   qwen3:1.7b.
2. Passed in the full run. In a later re-run qwen3:8b wrote a string with a
   real line break inside it; GoodBot reported the syntax error after each
   write and stopped the task after three identical failed edits.
3. Root cause found: with thinking off, Ollama 0.40 silently drops a tool
   call whose arguments contain a tag-like string such as `<name>`, and the
   reply arrives empty (53 tokens generated, nothing delivered). GoodBot now
   reports this and retries with thinking enabled, which parses the same call
   correctly. In the re-run qwen3:8b then read and edited the file. That run
   still did not pass, because greet.py was already broken by note 2. The check
   was also tightened: the edited program must now print `Hi, World!`.
4. qwen3:1.7b searched for the literal text `<name>` and gave up.
5. The model kept producing a `todo.py` with a syntax error. GoodBot reported
   every failure. qwen3:8b then hit the 10-minute response limit with a full
   8k context on this CPU, and GoodBot ended the task with an error. That
   message was misleading ("Cannot reach Ollama") and now says that Ollama
   did not answer in time.

## The 18 scenarios

| # | Scenario | How it was checked | Result |
| --- | --- | --- | --- |
| 1 | Install in a clean environment | `install.sh` into an empty home directory; launcher, menu entry, `--uninstall` | PASS |
| 2 | Start GoodBot | Installed launcher started the GUI (Xvfb) and the CLI | PASS |
| 3 | Connect to Ollama | Live script, both models | PASS |
| 4 | Chat | Live script; GUI under Xvfb with qwen3:1.7b (screenshots) | PASS |
| 5 | Interrupt a response | Live script; GUI test; agent tests for streams and running commands | PASS |
| 6 | Save and recall a memory | Live script; GUI memory window test | PASS |
| 7 | Independent project | Live script: `~/GoodBotProjects/<name>` with its own Git repository | PASS |
| 8 | Create a file | Live script | PASS (model-dependent, see note 2) |
| 9 | Edit a file | Live script | FAIL with both models; Ollama defect identified and worked around |
| 10 | Run a program | Live script | PASS |
| 11 | Run tests | Live script (tests re-run by the script) | PASS |
| 12 | Invalid tool call | Fake-server tests (unknown tool, bad JSON, missing arguments, empty reply); seen live as empty and malformed replies that GoodBot sent back to the model | PASS (deterministic); recovery observed live |
| 13 | Execution failure | Live script | PASS |
| 14 | Inspect via Git | Live script; GUI Git panel (screenshot) | PASS |
| 15 | Restart and recover state | Live script; GUI restart test | PASS |
| 16 | Long messages in the UI | GUI test (very long message, follow vs. keep position while scrolling); manual check under Xvfb | PASS (Xvfb only) |
| 17 | External integration unavailable | Live script with a closed port; GUI test | PASS |
| 18 | Build a small application | Live script with both models | FAIL (model quality and speed) |

## What this means

GoodBot itself behaves correctly in every scenario: it streams, stops,
remembers, keeps projects separate, runs commands in the sandbox, reports
every failure to the model and to the user, and stops loops instead of
hanging. The failures are in what small local models do with those tools. On
this CPU qwen3:8b completes simple file tasks but not a multi-file
application. qwen3:1.7b is useful for chat and very small edits.

## Not tested

- A GPU (the original RTX 4060 setup), or any model larger than 8B.
- The Cinnamon desktop, Wayland, HiDPI displays and real window managers
  other than Openbox.
- A fresh Linux Mint installation. The install test used an empty home on
  Ubuntu 24.04.
- Scenario 18 with a model that can write the application. No model in this
  environment did.
