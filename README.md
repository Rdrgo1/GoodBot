# GoodBot v0.1.0 — The People's Workforce

> “More intelligence through organization, not just more hardware.”

GoodBot is an experimental local software-development assistant. Its durable workflow can turn a narrowly scoped assignment into a candidate patch and independently verify that patch. The current verifier supports one new standalone Python CLI per step, with exact expected output supplied by a trusted administrator.

## How it works

The supervisor records each step and handoff in SQLite. **GoodBot** proposes source. **DebugBot** can diagnose a failed acceptance case and pass a hypothesis to GoodBot. **JanitorBot** can propose a documentation or formatting-only cleanup after verification. Each role has a typed output and a finite budget. The supervisor activates these roles on recorded events and they share one serialized Ollama inference slot.

**GoodBot Academy** retrieves reviewed lessons using SQLite FTS5. Lessons and diagnoses enter model context as reference material. The independent verifier runs exact candidate bytes in fresh Bubblewrap environments and compares the result against protected expectations. Its receipt binds the base revision, task contract, and patch digest. [Architecture](docs/ARCHITECTURE.md) · [Academy curriculum](docs/ACADEMY.md)

## Requirements

- Linux x86-64 with working user and network namespaces, Bubblewrap, util-linux `prlimit`, and Git.
- Python 3.12 with `venv` and SQLite FTS5. The headless regression suite also uses pygame.
- A local Ollama service at `127.0.0.1:11434` for live development. The regression suite and exact-patch verifier work without Ollama.
- The benchmark host used an RTX 4060 with 8 GiB VRAM, a Ryzen 7 5700X, and 32 GiB RAM. CPU inference may be possible with Ollama. Its speed and supported model sizes depend on the host.

## Install and test

Start from a Git clone of the approved public repository. A source-archive download has no Git metadata. To run repository-bound tests or demos from an archive, initialize the unpacked source before installing:

```sh
git init -b main
git add -- .
git commit -m "Initialize GoodBot source snapshot"
```

Run from the repository root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Install the test dependencies and run discovery across all suites:

```sh
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -B -m unittest discover -p '*Tests.py' -v
```

### Local models and development demos

Install Ollama independently. Review the [Qwen3 8B license](https://ollama.com/library/qwen3:8b/blobs/d18a5cc71b84) before choosing to obtain the default model. GoodBot distributes source only. For the other evaluated models, see the upstream references and artifact-specific license caveats in [third-party notices](THIRD_PARTY_NOTICES.md).

```sh
ollama pull qwen3:8b
ollama list
.venv/bin/python -B GoodBotBenchmark.py --base "$(git rev-parse HEAD)" --exam scope --model qwen3:8b --mode off
```

A successful examination produces a patch and receipt in the printed run directory. For the live specialist demonstration, run DebugBot until its diagnosis is recorded, then use the printed journal path and run ID to start a fresh process:

```sh
.venv/bin/python -B GoodBotWorkforceDemo.py handoff --model qwen3:8b --thinking off
.venv/bin/python -B GoodBotWorkforceDemo.py resume "$JOURNAL" 1
```

Set `JOURNAL` to the printed path before running the second command. To explore the approval-based interactive CLI, run `.venv/bin/python -B GoodBot.py` and enter `/help`. [Benchmark reproduction and results](docs/BENCHMARKS.md)

## What the experiments showed

Across twelve local model examinations, eleven candidates passed independent verification. In a separate two-assignment repair experiment, GoodBot alone and GoodBot with DebugBot each verified one assignment. Adding reviewed Academy lessons verified both and used more tokens. These small synthetic evaluations measure bounded repair and verification under local conditions. They do not establish general software-engineering competence. [Benchmark details](docs/BENCHMARKS.md)

## Security and development

Generated programs run in Bubblewrap with a read-only candidate directory, isolated network, resource limits, and a bounded lifetime. The verifier keeps expected outputs outside the candidate process. The host, supervisor account, Git checkout, Python environment, and Ollama service are trusted. Limits include single-file candidate scope, non-exhaustive acceptance checks, and a lock that coordinates participating GoodBot callers only. [Security model and reporting](SECURITY.md)

GoodBot development began with Operation Pong, an early local coding experiment. It grew into a workflow with exact-patch independent verification, then gained persistent specialist handoffs and reviewed Academy lessons. This release ships GoodBot, DebugBot, and JanitorBot. PlannerBot, TestBot, ReviewBot, and broader project support are planned. [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md)

GoodBot's original source is licensed under the [MIT License](LICENSE). Dependencies and models retain their own terms.
