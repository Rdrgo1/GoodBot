# GoodBot repository instructions

Read [MAINTENANCE.md](MAINTENANCE.md), [SECURITY.md](SECURITY.md), and the [architecture notes](docs/ARCHITECTURE.md).

- Use authorized disposable checkouts, with access limited to the task scope. Keep credentials, private logs and journals, production files, and runtime artifacts outside source changes.
- Give production modules responsibility docstrings and public functions and methods concise purpose docstrings. Explain security invariants, limits, and non-obvious implementation choices near their enforcement. Keep documentation current with changes.
- Use the standard library and deterministic checks where practical. Review dependency additions, security-control changes, and production promotion with an administrator before implementation.
- Preserve independent verification, Bubblewrap, permission checks, and protected acceptance cases. Run `.venv/bin/python -B -m unittest discover -p '*Tests.py' -v` from the repository root.
- Submit candidate patches and evidence for independent review. Model-generated diagnoses, summaries, and Academy proposals remain advisory. Preserve failed and incomplete outcomes in sanitized reports.
