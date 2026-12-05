# Architecture

GoodBot v0.1.0 offers an approval-based interactive CLI and a durable workflow for proposing and verifying small Python programs. The workflows share the local Ollama inference lock and use Bubblewrap for generated execution.

| Component | Responsibility |
| --- | --- |
| `GoodBotJobs.py` | Typed job contracts, canonical single-file patches, bounded processes, and independent verification |
| `GoodBotWorkforce.py` | Ordered steps, candidate bytes and hashes, transactional handoffs, and recovery |
| `GoodBotRoles.py` | Role instructions, budgets, typed responses, and Ollama invocation |
| `GoodBotInference.py` | One cooperating local inference slot |
| `GoodBotAcademy.py` | Reviewed lessons, deterministic SQLite FTS5 retrieval, and usage history |
| `GoodBotBenchmark.py`, `GoodBotWorkforceDemo.py` | Reproducible standalone and specialist workflows |

A task names a local full base revision, one absent path under `examples/`, a bounded objective, and a nonempty set of command-line cases. Trusted expected results stay in the supervisor. Each candidate is stored by SHA-256. For each case, the verifier reconstructs the same candidate in a fresh projection and checks exit code and exact output externally. The resulting receipt binds the base revision, task criteria, and patch content.

A failed functional receipt can activate DebugBot. After independent success JanitorBot can propose a documentation or formatting change, subject to executable-AST comparison and fresh verification. GoodBot receives only bounded context and advisory specialist outputs. The Academy contributes reviewed references and cannot change permissions. A committed handoff can survive process restart. An unrecorded verdict is recomputed rather than assumed successful.

The workflow does not merge patches or publish artifacts. Each step is independently scoped to one new standalone program at its declared base. [Security model](../SECURITY.md) · [Academy](ACADEMY.md) · [Benchmarks](BENCHMARKS.md)
