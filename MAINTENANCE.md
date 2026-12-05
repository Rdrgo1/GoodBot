# GoodBot Laboratory maintenance guide

## Where to look

| Module | Responsibility |
| --- | --- |
| [GoodBot](GoodBot.py) | Interactive CLI, mode selection, and the lock that protects task recovery |
| [GoodBotBrain](GoodBotBrain.py) | Ollama prompts, conversation history, and bounded tool sessions |
| [GoodBotNerves](GoodBotNerves.py) | Tool schemas, input checks, approval, dispatch, and permission audit |
| [GoodBotHands](GoodBotHands.py) | Workspace path containment, text operations, and action logs |
| [GoodBotCode](GoodBotCode.py) | Python syntax checks, backups, and atomic source replacement |
| [GoodBotTerminal](GoodBotTerminal.py) | Bubblewrap isolation, process limits, and execution reports |
| [GoodBotWatchdog](GoodBotWatchdog.py) | Attempt budgets, duplicate detection, and evidence checks |
| [GoodBotSupervisor](GoodBotSupervisor.py) | SQLite task journal, attempts, and explicit resume |

## Document decisions where they matter

1. Open each production module with a short docstring that states its responsibility. Keep cross-module workflows in this guide.
2. Start each public function or method docstring with its purpose. Add parameters, return values, exceptions, and side effects when the signature leaves them unclear. State units for sizes and durations at the interface.
3. Use comments to explain why a decision matters, such as why syntax validation occurs before approval or why interrupted tasks require inspection before retry. Keep repetitive narrations out of the code.
4. Document limits alongside their constants or enforcing code. State what resource is bounded, where enforcement happens, and what callers see when a limit is reached.
5. Update docs and examples in the same patch as related behavior. Keep instructions concise and link to the code that defines the policy.

## Invariants and limitations

- Workspace operations enforce path containment. The tool dispatcher rejects symlink components and hard-linked file targets before recoverable schema feedback. Python replacement checks its target again at execution. These checks assume a trusted workspace root and do not provide a race-free filesystem transaction against a concurrent hostile writer.
- Read-only mode blocks writes and Python execution. Ask mode gates those operations on explicit approval. Preflight checks provide recoverable feedback for known input errors. Failures after dispatch may leave effects that need inspection.
- Python source arrives as UTF-8 physical lines and is syntax-checked before replacement. Existing changed source is backed up. A same-directory temporary file supports atomic replacement. Syntax validity alone provides no runtime evidence.
- Terminal execution requires Linux, Bubblewrap, prlimit, and a compatible virtual environment. The isolated process receives a read-only workspace and runtime, an isolated network, and a bounded temporary filesystem. CPU, memory, file size, process count, and elapsed time limits cap resource use. Reports expose up to 3,000 bytes per output stream before decoding.
- Workspace file operations impose a 1 MiB size limit. Fingerprinting limits the scan to 2,048 entries, 1 MiB per file, and 32 MiB total to bound repeat detection. It hashes dependency contents too, so edits can permit retesting. Agent budgets cap rounds, tool calls, generated tokens, and elapsed time at checkpoints. An in-flight Ollama call has a separate client timeout.
- The CLI holds an exclusive process lock while it recovers interrupted tasks. Journal entries record observations and can lag an operation interrupted by process exit. Resume requires explicit administrator action. A model summary or a successful program exit alone does not establish acceptance.

## Choose dependencies and verify changes

1. Check the standard library and existing dependencies first. Use `pathlib`, `tempfile`, `subprocess`, `hashlib`, `sqlite3`, and `unittest` where their guarantees fit. Evaluate installed Pydantic for typed data boundaries that currently require several manual shape checks.
2. For a proposed package, explain the capability gap, maintenance and security posture, license, transitive footprint, compatibility, and verification cost. Keep development tools out of runtime requirements and obtain administrator authorization before adding a dependency.
3. Use Git diff checks, syntax checks, and installed linters before asking a model to inspect code. Review lint findings before applying fixes.
4. Run the suite from the repository root. The explicit pattern includes all four regression modules.

   ```bash
   .venv/bin/python -B -m unittest discover -p '*Tests.py' -v
   ```

5. Report runner constraints and failures. If the outer runner prevents namespace setup, rerun on an authorized namespace-capable host with the application sandbox intact. The headless regression uses pygame from the test environment. Record its version alongside the runtime packages.

## Operation 004 jobs

Use [requirements-test.txt](requirements-test.txt) to reproduce the regression environment. It includes the existing runtime pins and declares pygame 2.6.1 for the existing headless test. Installing into a new environment requires administrator authorization. Keep the same regression discovery command as new suites are added. Review the [task contract and verification boundaries](docs/ARCHITECTURE.md) and the [benchmark instructions](docs/BENCHMARKS.md) before widening a job's scope.

## Operation 005 workforce

Use the [workforce architecture](docs/ARCHITECTURE.md) for durable task execution, reviewed lesson proposals, and the specialist benchmark. Retain the standalone workflow for exact-patch verification and keep the journal and acceptance inputs under the trusted supervisor account.
