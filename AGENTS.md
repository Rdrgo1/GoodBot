# GoodBot repository instructions

Read [MAINTENANCE.md](MAINTENANCE.md), [SECURITY.md](SECURITY.md), and the [architecture notes](docs/ARCHITECTURE.md).

- Work in a disposable checkout. Keep credentials, private logs, databases and personal projects out of source changes.
- Give modules a responsibility docstring and public functions a short purpose docstring. Explain security limits and non-obvious choices next to the code that enforces them. Update documentation in the same change.
- Use the standard library. Discuss any new dependency, security-control change or scope expansion with the owner first.
- Preserve the sandbox, path containment, approval policy and tool-call validation. Run `python3 -m unittest discover -s tests -t . -v` (under `xvfb-run -a` to include GUI tests).
- Report results honestly: say which tests ran, which were skipped, and which model was used for any live check.
