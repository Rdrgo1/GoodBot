# Third-party notices

GoodBot's [MIT license](LICENSE) covers its own source code and documentation.

GoodBot 1.0 has **no Python package dependencies**: it uses only the Python
standard library (including Tkinter and SQLite). It invokes, but does not
distribute, the following programs, each under its own license:

| Program | Use | License |
| --- | --- | --- |
| [Python](https://www.python.org) and Tcl/Tk | Runtime and window toolkit | PSF License; Tcl/Tk BSD-style license |
| [Ollama](https://github.com/ollama/ollama) | Local model server, reached over HTTP | MIT |
| [Bubblewrap](https://github.com/containers/bubblewrap) | Command sandbox | LGPL-2.0-or-later |
| [Git](https://git-scm.com) | Project history | GPL-2.0 |

Models are downloaded by you through Ollama and are not part of GoodBot.
Each model has its own license and usage terms; review them before use. For
example, the Qwen3 models used during development are published by the Qwen
team under the Apache 2.0 license according to their model cards.

The icon (`goodbot/icon.png`) is original pixel art made for GoodBot and is
covered by the MIT license.

Earlier versions (v0.1.0) depended on the `ollama` and `pydantic` Python
packages and their dependencies; see the v0.1.0 tag for those notices.
