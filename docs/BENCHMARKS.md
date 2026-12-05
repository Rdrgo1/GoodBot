# Benchmark summaries

The following are historical local results from the development runs. This release carries the harnesses and aggregate results. The exercises are synthetic and use independently checked CLI output.

## Standalone verification

Run `.venv/bin/python -B GoodBotBenchmark.py --base "$(git rev-parse HEAD)"` to examine installed models. It compares thinking enabled and disabled where advertised. Select one model, mode, and task with `--model`, `--mode`, and `--exam`. Run `--verify-patch` with the same base and examination to independently recheck a candidate without inference.

| Model | Thinking off | Thinking on |
| --- | ---: | ---: |
| MiMo v2.6 9B | 2/2 | 2/2 |
| Ornith 9B | 2/2 | 2/2 |
| Qwen3 8B | 2/2 | 1/2 |

Overall, 11 of 12 candidates verified. One thinking-on response exhausted the generation limit and failed schema validation. Its functional outcome was unmeasured. The evaluation used a 4,096-token context and a 768-token generation limit.

## Specialist comparison

Run `.venv/bin/python -B GoodBotWorkforceDemo.py demo --model qwen3:8b --thinking off`. Each arm starts from the same faulty seed for each of two assignments. The experiment measures recovery and separately records proposal validity, scope violations, and verified function.

| Configuration | Verified | Valid schemas | Specialist activations | Generated tokens | Elapsed | Sampled peak GPU / system RAM |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| GoodBot | 1/2 | 3/3 | 0 | 340 | 11.93 s | 6,334 MiB / 9.21 GiB |
| GoodBot + DebugBot | 1/2 | 6/6 | 3 | 452 | 12.09 s | 6,336 MiB / 9.31 GiB |
| GoodBot + DebugBot + Academy | 2/2 | 6/6 | 3 | 508 | 13.32 s | 6,338 MiB / 9.34 GiB |

No case required a manual intervention after launch. Academy-assisted recovery resolved the Unicode exercise in this run. DebugBot alone increased token use with no increase in verified assignments. Some diagnoses were incorrect, and retrieval also selected an incidental lesson. A separate live restart demonstration recovered the arithmetic assignment. A documentation-only Janitor patch passed both protected cases. An earlier behavior-changing cleanup passed those limited cases and led to adding the executable-AST guard.

These measurements come from one small paired exercise per condition. Speed varies with model load, CPU offloading, and host activity. The memory values are sampled host-wide peaks and may miss short spikes. New runs can produce different candidates and outcomes.
