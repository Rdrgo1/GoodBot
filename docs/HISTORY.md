# History

GoodBot was developed by Rodrigo de Oliveira on Linux Mint (Ryzen 7 5700X,
RTX 4060 8 GB, 32 GB RAM) with Python, Ollama and local Qwen3 models. It was
also known as AIAgent, GoodBotDev and GoodBot II.

## Before v0.1.0

The project began as a chat client for local models with persistent memory.
*GoodBotHands* added file operations, and an early demonstration produced a
working graphical calculator. "Operation Pong" was the first local coding
experiment. Later versions added a sandboxed terminal (Bubblewrap), an
approval-based CLI, a task journal, planning, project management and
supervised execution through Codex. The private development history is not
part of the public repository.

## v0.1.0 — "The People's Workforce" (December 2026)

The first public source release focused on **independent verification**: a
durable SQLite workflow asked the model for one new standalone Python file,
ran it in a fresh Bubblewrap sandbox against protected expected output, and
bound the result to the exact patch digest. DebugBot could diagnose a failed
case, JanitorBot could propose documentation-only changes, and an FTS5
"Academy" supplied reviewed lessons.

Measured results (synthetic, one paired run each):

| Experiment | Result |
| --- | --- |
| Standalone examinations across MiMo v2.6 9B, Ornith 9B, Qwen3 8B | 11 of 12 candidates verified |
| Two repair assignments, GoodBot alone | 1/2 verified, 340 tokens |
| + DebugBot | 1/2 verified, 452 tokens |
| + DebugBot + Academy lessons | 2/2 verified, 508 tokens |

What those experiments taught:

- Independent checks matter more than the model's own summary: a
  behavior-changing "cleanup" once passed weak checks, which led to an
  executable-AST guard.
- A second model reviewing the first added tokens but rarely added verified
  results; a short, relevant lesson helped more.
- Durable journals make restarts safe but add states (`pending_review`,
  handoffs) that a person must understand.

## Why 1.0 is smaller

An inspection at the start of the 1.0 work found that v0.1.0 passed its 87
tests but did not work as an assistant: against a real Ollama model the CLI
printed the model's tool call as text and executed nothing; memory lived only
in process memory; generated work went into folders inside the source tree;
there was no streaming and no window. The verification workflow could only
create one new `examples/*.py` file per task.

GoodBot 1.0 keeps the parts that proved useful — local models, Bubblewrap,
validated tool contracts, evidence instead of claims, persistent history —
and drops the rest. The v0.1.0 code remains at tag `v0.1.0`.
