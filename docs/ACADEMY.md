# Academy curriculum

The demo seeds two reviewed lessons from synthetic CLI exercises. These summaries exclude raw prompts, patches, and operational logs. Academy retrieval limits results by project scope and review status. Proposed lessons require a separate administrator review.

## Unicode casefold

**Trigger.** Case-insensitive uniqueness tests include non-ASCII values.

**Corrective action.** When the requested behavior is Unicode caseless comparison, apply `str.casefold()` consistently before comparison and output. Test a pair where lowercasing and casefolding differ, such as `Straße` and `STRASSE`. Preserve first-seen order when the objective requires it.

**Evidence.** The independent synthetic function examination checked casefolding, stable output, and no arguments. [Benchmark summary](BENCHMARKS.md)

## Integer doubling

**Trigger.** A standalone CLI exits normally but fails arithmetic output checks.

**Corrective action.** Convert the argument to `int` and multiply by two. Verify an input other than two and include a negative integer so addition cannot pass by coincidence.

**Evidence.** The independent scope examination used positive and negative inputs. In the restart exercise, DebugBot's diagnosis survived a restart and GoodBot's corrected candidate passed both checks. [Benchmark summary](BENCHMARKS.md)
