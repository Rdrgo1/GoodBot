# Contributing

Use a disposable Git checkout and keep credentials, operational logs, model files, and private workspaces outside your changes. Read [AGENTS.md](AGENTS.md) and the [maintenance guide](MAINTENANCE.md) before editing.

1. Describe the affected workflow, risk, and verification approach.
2. Make a focused change. Update the relevant docstrings and explain any changed security invariant near the implementation.
3. Install the test requirements in a Python 3.12 virtual environment and run `.venv/bin/python -B -m unittest discover -p '*Tests.py' -v` on a Linux host with Bubblewrap namespaces enabled.
4. Share the result and any limits on reproduction. For model-dependent changes, identify the model and settings and report failed as well as successful attempts.

Discuss dependency additions, security-control changes, and scope changes with maintainers before implementation. Report security issues through [SECURITY.md](SECURITY.md).
