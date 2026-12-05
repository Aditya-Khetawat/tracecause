# tracecause

Find what broke, and where, in a multi-agent system's execution trace.

When a multi-agent app fails, engineers get a trace of model calls, tool calls and agent-to-agent messages, and must work out which fault happened and which component caused it. On the AgentChaosBench benchmark ([arXiv 2608.14680](https://arxiv.org/abs/2608.14680)), the best published method, an LLM reading the trace, gets both the fault type and its location right **22%** of the time. `tracecause` uses deterministic trace analysis instead, with no LLM, and gets **61% reference-free and 71% with a healthy reference run**, on a sealed test split.

## Results (sealed test split, 110 traces, run once)

| Method | Joint type + location | 95% CI | Healthy traces recognised |
|---|---|---|---|
| **tracecause, reference-free** | **61.1%** | 51.1 – 71.1 | 10/10 |
| **tracecause, paired with a healthy run** | **71.1%** | 62.2 – 80.0 | 10/10 |
| DeepSeek-v4-pro (paper's predictions, same cases) | 17.8% | 10.0 – 25.6 | 2/10 |
| Qwen3.5-9B (paper's predictions, same cases) | 17.8% | 10.0 – 25.6 | 1/10 |

Zero tokens, about 0.05 s per trace. Dev and test agree (60.0 → 61.1 reference-free; 71.1 → 71.1 paired). Full tables, per-fault results, error analysis and threats to validity: [RESULTS.md](RESULTS.md). The go/no-go research: [GATE.md](GATE.md).

**What works:**
- Timeouts, tool errors, A2A delays, loops: 100%.
- Tool latency: 80%.
- Misrouting: 60% reference-free, 100% paired.

**What doesn't:**
- Silent data corruption and context overflow: 0%. These need knowledge of what the right content is.
- Guardrail bypass: 0%. Telemetry records that a guardrail said "pass", never whether the request should have passed. Logging the policy id, judged input, score and threshold would make it checkable.

## How it works

```
trace (+ optional healthy run of the same input)
  -> typed span model                    tracecause/model.py, ingest.py
  -> detectors, one per fault family     tracecause/detectors.py
       error strings · caller→server delay · leaf-tool latency
       A2A call/server bookkeeping · output-shape mismatch vs reference
  -> ranked (fault type, component, evidence span ids)
  -> scorer (paper's component matching) tracecause/scorer.py
```

Every candidate cites the span ids it relied on. An LLM adjudicator for the cases rules can't settle is implemented (`tracecause/llm.py`, Anthropic, structured output, disk cache) but **not evaluated**: there was no paid API budget.

## Reproduce

```bash
git clone --depth 1 https://github.com/kevinzck8k/agentic-fault-diagnosis.git bench   # benchmark data, MIT
pip install -e ".[dev]"
pytest                                        # includes a check that the scorer reproduces the paper's 22%
python experiments/final_run.py test          # headline table from scratch, ~10 s, no API keys
```

The split (`splits/split_v1.json`) holds inputs 1–3 of each app for development and inputs 4–5 as the test set; each faulty trace stays with its healthy twin. The test run refuses to start if `tracecause/detectors.py` changed after the freeze.

## Limitations

- **Small benchmark.** It has 5 apps × 5 inputs. Per-fault test cells are n=10.
- **Injection artifacts.** Three rules key on how faults were injected: the loop's "not ready" text, a fixed 15 s delay, and A2A server-span bookkeeping. Transfer to production traces is untested.
- **Paired mode needs a healthy run** of the same input.
- **Not yet built:** an adapter for generic OpenTelemetry GenAI traces.
