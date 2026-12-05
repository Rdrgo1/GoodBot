# Third-party notices

GoodBot's [MIT license](LICENSE) covers its original software and associated documentation to the extent the copyright holder has rights to grant. The repository declares Python dependencies and invokes external tools and models. Their licenses and copyright notices apply to their respective artifacts. This file identifies those artifacts for a source-only release. If an artifact is later bundled, preserve its complete applicable third-party license and notices and satisfy its distribution conditions.

## Python packages

The versions below match the declared source requirements and the audited Python 3.12 environment. License and attribution information was checked against the installed distribution metadata and license files, with pygame checked against its versioned upstream release. Attribution summaries here do not replace the actual notices.

| Package | Version | Role | License and upstream attribution |
| --- | --- | --- | --- |
| ollama | 0.6.5 | Direct runtime Python client | MIT, Ollama |
| pydantic | 2.14.4 | Direct runtime | MIT, Pydantic Services Inc. and contributors |
| annotated-types | 0.8.0 | Runtime via Pydantic | MIT, its contributors |
| anyio | 4.16.0 | Runtime via HTTPX | MIT, Alex Grönholm |
| certifi | 2026.11.20 | Runtime via HTTPX and HTTPCore | MPL-2.0, Mozilla-derived CA bundle distributed by Certifi |
| h11 | 0.16.0 | Runtime via HTTPCore | MIT, Nathaniel J. Smith and contributors |
| httpcore | 1.0.9 | Runtime via HTTPX | BSD-3-Clause, Encode OSS Ltd |
| httpx | 0.29.0 | Runtime via Ollama | BSD-3-Clause, Encode OSS Ltd |
| idna | 3.21 | Runtime via HTTPX and AnyIO | BSD-3-Clause, Kim Davies and contributors |
| pydantic-core | 2.50.5 | Runtime via Pydantic | MIT for the package, Samuel Colvin. Its native wheel also contains Rust code subject to upstream crate terms. |
| typing-inspection | 0.4.5 | Runtime via Pydantic | MIT, Pydantic Services Inc. |
| typing-extensions | 4.16.0 | Runtime via Pydantic, pydantic-core, typing-inspection, and version-conditional AnyIO | PSF-2.0, retain the upstream Python Software Foundation notices and agreements supplied with the package |
| pygame | 2.6.1 | Direct development dependency for the headless test | LGPL v2.1 as documented by pygame. Platform wheels can contain additional libraries under separate terms. |
| pip | 24.0 | Local installation tooling, outside the requirements files | MIT, pip developers and AUTHORS. Bundled pip vendor code has separate notices. |

- **MIT.** Keep the original copyright and license notice with redistributed copies or substantial portions. [MIT text](https://opensource.org/license/mit)
- **BSD-3-Clause.** Preserve copyright, conditions, and disclaimer in source distributions and reproduce them with binary distribution materials. Observe the non-endorsement clause. [BSD-3-Clause text](https://opensource.org/license/bsd-3-clause)
- **PSF-2.0.** Retain the applicable agreement and notices. Include the required summary of changes when distributing a derivative of the covered Python material. [Python licensing history and terms](https://docs.python.org/3.12/license.html)
- **MPL-2.0.** When distributing covered files, retain their notices and satisfy the corresponding source and recipient information requirements for any covered executable form. Certifi's covered CA bundle and source remain under their applicable terms. Separately licensed files in a larger work may retain their own terms. [MPL 2.0](https://www.mozilla.org/en-US/MPL/2.0/) · [Certifi upstream](https://github.com/certifi/python-certifi)
- **LGPL and GPL.** A distribution of covered code or binaries requires the applicable notices, license text and corresponding-source arrangements. For linked LGPL works, check the ability to replace or relink the library, and the permitted terms for modification and debugging those changes. A pygame wheel requires separate review of its bundled codec and support libraries. [pygame 2.6.1 license](https://github.com/pygame/pygame/blob/2.6.1/docs/LGPL.txt)

Runtime edges come from installed metadata. This inventory excludes unselected package extras. AnyIO's `exceptiongroup>=1.0.2` applies only below Python 3.11 and is inactive in the audited Python 3.12 environment. A different interpreter, OS, architecture, or choice of extras requires an updated dependency inventory.

## Host-installed components

| Component and observed version | Use | Governing terms |
| --- | --- | --- |
| CPython 3.12.3, distro revision 3.12.3-1ubuntu0.18 | Interpreter and standard library | PSF-2.0 and inherited/third-party notices supplied by the build. [Python licenses](https://docs.python.org/3.12/license.html) |
| SQLite 3.45.1, distro revision 3.45.1-1ubuntu2.12 | Task journals and Academy FTS5 via CPython | Upstream delivered SQLite code is public domain. Check distro additions if redistributing the distro package. [SQLite copyright](https://sqlite.org/copyright.html) |
| OpenSSL 3.0.13, distro revision 3.0.13-0ubuntu3.18 | Host TLS library under CPython's SSL support | Apache-2.0 for upstream OpenSSL 3, with build-specific notices. [OpenSSL license](https://openssl-library.org/source/license/) |
| Bubblewrap 0.9.0, distro revision 0.9.0-1ubuntu0.3 | External sandbox executable | LGPL-2.0-or-later for the principal code per distro copyright and upstream. [Bubblewrap v0.9.0](https://github.com/containers/bubblewrap/blob/v0.9.0/COPYING) |
| prlimit 2.39.3, util-linux revision 2.39.3-9ubuntu6.7 | External resource-limit executable | GPL-2.0-or-later for `prlimit.c`. Util-linux has files under additional licenses. [prlimit source header](https://github.com/util-linux/util-linux/blob/v2.39.3/sys-utils/prlimit.c) |
| Git 2.43.0, distro revision 1:2.43.0-1ubuntu7.5 | External tool for base and patch metadata | GPL-2.0-only as a whole, with file-level exceptions and other terms in its distribution. [Git v2.43.0 COPYING](https://github.com/git/git/blob/v2.43.0/COPYING) |
| Ollama 0.40.21 | External loopback inference service and CLI | MIT for Ollama, copyright Ollama. A binary distribution must also account for its embedded components and optional runtime artifacts. [Ollama v0.40.21 license](https://github.com/ollama/ollama/blob/v0.40.21/LICENSE) |
| NVIDIA driver and `nvidia-smi` 620.73.04 | Optional benchmark telemetry | NVIDIA driver agreement and any separately licensed components of the installed distribution. [NVIDIA driver agreement](https://www.nvidia.com/en-us/drivers/nvidia-license/) |

An independently installed executable remains separate from GoodBot when invoked as a process or through localhost. A container, installer, or offline bundle carrying a copy requires a new distribution audit even when the component runs separately. For Apache-2.0 materials, include the license, preserve applicable attribution and NOTICE content, and identify modified files as the license requires. [Apache-2.0 §4](https://www.apache.org/licenses/LICENSE-2.0#redistribution)

## Model artifacts

These are externally installed checkpoint artifacts used for development and evaluation. A tag can change, so the digest prefix identifies the observed checkpoint. The GoodBot MIT grant covers neither weights nor tokenizers, templates, or projectors.

| Installed model | Manifest prefix | License evidence and distribution boundary |
| --- | --- | --- |
| `qwen3:8b` | `500a1f067a9f` | Ollama's installed license layer contains Apache-2.0. Preserve the applicable upstream license and attribution, any NOTICE, and modification documentation for redistributed derivatives or quantizations. [Ollama license layer](https://ollama.com/library/qwen3:8b/blobs/d18a5cc71b84) |
| `ornith:9b` | `a75697c14589` | Upstream declares MIT. The installed license layer still contains literal year and holder placeholders. Confirm the actual Ornith notice and Qwen3.5 base attribution before any weight redistribution. [Ornith model card](https://huggingface.co/ornith-ai/Ornith-1.0-9B) · [Ollama license layer](https://ollama.com/library/ornith:9b/blobs/b1bca6ec8117) · [Qwen3.5-9B base license](https://huggingface.co/Qwen/Qwen3.5-9B/blob/main/LICENSE) |
| `mimo-v2.6:9b` | `cc58eacf0e3e` | The installed layer points to a pinned Xiaomi MiMo model card declaring MIT. The card describes its use notice as informational. The layer is a pointer, so collect the full copyright/license notice and Qwen3.5 ancestry and check the projector terms before distributing that manifest's files. [Pinned model card](https://huggingface.co/XiaomiMiMo/MiMo-V2.6-Distill-Qwen-9B/blob/1f09ddcc1a0ea45751ae0dfe2af20d533168c46f/README.md) · [Ollama license layer](https://ollama.com/library/mimo-v2.6:9b/blobs/607f82dcb20b) |

## Generated software and benchmark material

The GoodBot license does not grant rights to a user's inputs, private logs, external datasets, or third-party code that appears in model output. Review generated software for source provenance, copied fragments, dependency licenses, confidentiality, and rights to publish before assigning a license. A verified runtime result establishes test behavior only. It neither establishes ownership nor replaces model-provider or dataset terms. This source release includes sanitized aggregate results and synthetic test fixtures. Model-output patches and operational evidence remain outside the public artifact.

See the [benchmark summary](docs/BENCHMARKS.md) for the evaluation scope and the [Academy curriculum](docs/ACADEMY.md) for the sanitized lessons.
