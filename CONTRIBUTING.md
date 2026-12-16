# Contributing

GoodBot 1.0 closes a development cycle; changes should keep it small.
Bug fixes, clearer errors and better documentation are welcome. New features
should solve a concrete problem in the existing workflow.

1. Read [AGENTS.md](AGENTS.md) and the [maintenance guide](MAINTENANCE.md).
2. Describe the problem and how you will verify the fix.
3. Make a focused change with tests. Use the fake Ollama server for agent
   behavior; name the model and settings for any live-model observation,
   including failures.
4. Run `xvfb-run -a python3 -m unittest discover -s tests -t . -v` and report
   which tests ran and which were skipped.

Security issues: see [SECURITY.md](SECURITY.md).
