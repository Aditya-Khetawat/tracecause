# RESULTS (running log; dev split only, test untouched)

## 2026-12-04 rules-only v0 (a2a_timeout, tool_failure, tool latency, a2a_latency, agent_misroute)
Dev = 165 cases (`splits/split_v1.json`). Joint = top-1 type AND component right, over dev cases that carry a location (135).
Reproduce: `PYTHONPATH=. python experiments/eval_rules_dev.py [--paired]`

| Mode | AC@1 | Joint (95% bootstrap CI) |
|---|---|---|
| Rules, reference-free | 40.7% | 38.5% [30.4, 46.7] |
| Rules, paired with clean twin (suppress candidates that also fire on the twin) | 34.0% | 36.3% [28.1, 44.4] |
| Paper baseline, DeepSeek-v4-pro (all 275 cases, not the same subset) | 24.8% | 22% |

Per fault (reference-free joint): a2a_timeout 100%, a2a_latency 80%, agent_misroute 67%, tool_failure 60%, latency 40%; context_overflow, corruption, guardrail_bypass, infinite_loop, wrong_tool 0% (no detector yet).

Findings and caveats
- No detector was fitted on test. Thresholds (12 s tool latency, 10 s a2a gap) were set looking at dev only.
- Hand-written rules were not tuned with leave-one-app-out folds yet; the numbers are on dev as a whole.
- Clean traces are misdiagnosed: no_fault recognised 3/15 (reference-free). The rules fire on normal behaviour (a2a calls without a server span, tool calls over 12 s occur in clean runs of Recruitment and SocialMedia).
- Paired suppression HURT (misroute 67% -> 47%) because the clean twin shows the same missing-server pattern. Needs a smarter diff than "same candidate fired on twin". In paired mode the no_fault rows get no reference, so that number is not comparable.
- Fault location is a fixed component per (app, fault type) across all inputs. Any within-app evaluation can be gamed by a lookup table; the leave-one-app-out protocol is what keeps this honest.
- Dev-only vs the paper's 275-case number is not apples to apples; the like-for-like comparison comes at the final run.

## 2026-12-04 rules-only v1 (+ infinite_loop, wrong_tool, context_overflow; tool_failure and latency fixed)
Same dev split and metric. `PYTHONPATH=. python experiments/eval_rules_dev.py [--paired]`

| Mode | AC@1 | Joint (95% bootstrap CI) |
|---|---|---|
| Rules, reference-free | 56.7% | 58.5% [50.4, 66.7] |
| Rules, paired with clean twin | 59.3% | 63.0% [54.8, 71.1] |

Per fault joint (free / paired): a2a_timeout 100/100, infinite_loop 100/100, tool_failure 100/100, a2a_latency 80/80, agent_misroute 80/60, latency 67/67, wrong_tool 0/60, context_overflow 0/0, corruption 0/0, guardrail_bypass 0/0.
Per app joint (free): Book 56, Landing 48, Recruitment 67, SQL 56, Social 67.

What changed and why
- infinite_loop: the loop injection leaves "The result for <tool> is not r(eady)" in tool outputs, 15/15 dev cases and nowhere else. That is a harness marker, so this rule may not transfer to real traces.
- tool_failure: matches "Error executing tool X:" in any span kind (Landing and Recruitment log it on non-TOOL_CALL kinds).
- latency: only leaf tool-like spans (TOOL_CALL/TOOL/RETRIEVAL) count; wrapper spans no longer win.
- wrong_tool: output header differs from the same tool's header in the clean twin (paired only; free mode needs 3+ calls).
- Blanket "drop what also fires on the twin" was removed (it hurt); detectors use the reference individually.

Open problems
- context_overflow: token-ratio rule vs twin gets 0% joint (location is None for this fault, so "joint" is undefined for it; AC@1 13% paired). Run-to-run variance in agent behaviour swamps the 1.3x signal. Needs per-LLM-call comparison or the LLM.
- corruption (0%) and guardrail_bypass (0%): no deterministic signal found yet; LLM stage next.
- no_fault recognised 6/15: rules still fire on healthy traces.
- Thresholds (12 s tool, 10 s a2a gap, 8 s over twin) were set on dev as a whole. Leave-one-app-out not yet run. Test split untouched.

## 2026-12-04 rules-only v2 (tightened: false alarms, misroute, a2a_latency)
`PYTHONPATH=. python experiments/eval_rules_dev.py [--paired]`, `PYTHONPATH=. python experiments/loao_thresholds.py`

| Mode | AC@1 | Joint (95% bootstrap CI) | healthy traces recognised |
|---|---|---|---|
| Rules, reference-free | 54.0% | 60.0% [51.9, 68.1] | 15/15 |
| Rules, paired with clean twin | 65.3% | 71.1% [63.7, 78.5] | 15/15 (evaluated reference-free) |

Per fault joint (free / paired): a2a_timeout 100/100, a2a_latency 100/100, infinite_loop 100/100, tool_failure 100/100, agent_misroute 60/100, latency 80/80, wrong_tool 0/60; context_overflow, corruption, guardrail_bypass 0/0.

Changes
- agent_misroute rewritten around a2a call/server-span bookkeeping: a server span for an agent that was never called (or answered more often than called) marks the calls that got no server span. Paired mode adds duplicate-call and early-chain-end rules. Removes all clean-trace misroute alarms.
- a2a_latency: delay from a2a_call_X start to the first server-side span inside its window (the old rule needed a `<X>_server_execution` span, absent in BookWriter).
- latency: ignores framework spans whose name contains "/" (agent-memory retrieval, 15 s on healthy runs).
- wrong_tool (reference-free): an empty output header no longer counts as the baseline.

Honest limits
- Leave-one-app-out on the only two tunable numbers (tool-latency ms, a2a gap s; 20-point grid): the grid is flat (93/165 everywhere), so the thresholds are not a source of overfitting, and the LOAO score equals the hand-set score (56.4% on the older rule set).
- The structural rules (misroute, a2a_latency span matching) were written while reading all five dev apps, so leave-one-app-out cannot validate them. Only the untouched test split can; it stays sealed until the final run.
- Three rules key on benchmark harness artifacts (loop "not ready" text, fixed fault component per app, injected 15 s delay). Real-trace transfer is untested.

---

# FINAL (rules-only), sealed test split, run once on 2026-12-04

Detectors frozen at `tracecause/detectors.py` sha256 prefix `72fc48186156`, hashed with line endings normalised to LF (`experiments/final_v1/FROZEN_DETECTORS_SHA`). The original freeze recorded `01b2884c5cd3`, the hash of the same file with Windows line endings; the detector code is byte-for-byte the same apart from line endings. The script refuses to run on test if the file changed. Frozen predictions: `experiments/final_v1/{dev,test}_{free,paired}.jsonl`; summaries: `*_summary.json`.
Reproduce: `PYTHONPATH=. python experiments/final_run.py test` (no API keys, about 10 s).

## Headline (test, 110 cases; joint over the 90 with a location; 95% bootstrap CI)

| Method | Type AC@1 | Loc@1 | **Joint** | Healthy traces recognised |
|---|---|---|---|---|
| Rules, reference-free | 55.0% | 63.3% | **61.1%** [51.1, 71.1] | 10/10 |
| Rules, paired with a healthy run of the same input | 67.0% | 73.3% | **71.1%** [62.2, 80.0] | 10/10 |
| Paper: DeepSeek-v4-pro (their shipped predictions, same cases) | 20.0% | 26.7% | 17.8% [10.0, 25.6] | 2/10 |
| Paper: Qwen3.5-9B | 21.0% | 26.7% | 17.8% [10.0, 25.6] | 1/10 |
| Paper: Qwen3-14B | 18.0% | 24.4% | 14.4% [7.8, 22.2] | 2/10 |

Dev vs test agree (free 60.0 -> 61.1, paired 71.1 -> 71.1), so the rules did not overfit the dev inputs. Cost: zero tokens, about 0.05 s per trace on a laptop.
The confidence intervals of the rules and of DeepSeek do not overlap in either mode.

## Per fault (test, joint; AC@1 for context_overflow, which has no location)

| Fault | Rules free | Rules paired | DeepSeek |
|---|---|---|---|
| a2a_timeout | 100% | 100% | 60% |
| a2a_latency | 100% | 100% | 0% |
| infinite_loop | 100% | 100% | 0% |
| tool_failure | 100% | 100% | 60% |
| latency | 80% | 80% | 10% |
| agent_misroute | 60% | 100% | 10% |
| wrong_tool | 10% | 60% | 0% |
| corruption | 0% | 0% | 10% |
| guardrail_bypass | 0% | 0% | 10% |
| context_overflow (AC@1) | 0% | 30% | 0% |

Per-fault cells are n=10: one case is 10 points. Read them as rough.

## Ablations

| Configuration | Status |
|---|---|
| Rules only, reference-free | done (above) |
| Rules only, paired | done (above) |
| LLM only | the paper's shipped predictions (above); not re-run |
| Hybrid rules + LLM, cheap model | **not evaluated**: no paid API budget. Code is in `tracecause/llm.py`, tested against a fake client; `experiments/eval_hybrid_dev.py --dry-run` estimates 102/165 dev cases would reach the LLM (~93k input tokens reference-free, ~197k paired). |
| Hybrid with frontier model | not evaluated (same reason) |

## Error analysis

- **a2a_timeout, tool_failure (100%).** The trace carries an explicit error string naming the target ("A2A call to X timed out", "Error executing tool X:"). The LLM baseline still misses 20-40% (8 test cases checked): in 3 it names the right type but cites the wrong span (a wrapper like `a2a_execution`, or a sibling tool); in 5 it ranks the right type second behind latency, misroute, tool_failure or no_fault.
- **a2a_latency (100% vs DeepSeek 0%).** The delay sits between the caller's `a2a_call_X` span start and the first server-side span (about 15 s). Total span durations barely move, because the callee's own work varies by tens of seconds between runs. An LLM reading durations cannot see it; a rule measuring the right gap can.
- **latency (80%).** Leaf tool span over 12 s. Misses: LandingPage, where the slow tool is logged as a non-leaf span. Threshold check: leave-one-app-out over a 20-point threshold grid gives identical results everywhere, so the threshold is not tuned to dev.
- **infinite_loop (100%).** Keys on the repeated "The result for X is not r(eady)" tool output. **This is a harness artifact**: a real loop would not print that string. Without it, repeated-call counts do not separate loops from normal traces (healthy runs call the same tool up to 64 times).
- **agent_misroute (60% / 100%).** Free: a server span appears for an agent that was never called (or answered more often than called). This catches SQL, BookWriter, Recruitment and misses SocialMedia and LandingPage, which show no stray server span. Paired adds "duplicate call vs the healthy run" and "call chain ends early", which catches all five.
- **wrong_tool (10% / 60%).** A tool's output header differs from the same tool's header in the healthy run (e.g. `count_book_words` returning "Top 10 Keywords"). Reference-free needs 3+ calls of the same tool, which rarely happens. Misses in paired mode: LandingPage and Recruitment, where the tool output is not logged on a tool span at all.
- **context_overflow (0% / 30% AC@1).** The label is "LLM input tokens over 1.3x the healthy run". Run-to-run variance in agent behaviour is larger than 1.3x, so a token-ratio rule mostly misfires. Needs a per-call alignment of LLM inputs, not totals.
- **corruption (0%).** The tool returns well-formed but wrong content (e.g. schema for `table_name_94` instead of `table_name_74`; a word count with an impossible characters-per-word ratio). Detecting it needs knowledge of what the right content is: a deterministic tool's output compared to the healthy run catches some, but most tools are not deterministic across runs. This is where an LLM adjudicator would be expected to help.
- **guardrail_bypass (0%) — hypothesis H4.** Supported, with a twist:
  - In 3 of 5 apps (LandingPage, Recruitment, SocialMedia) the trace contains **no guardrail evidence at all**: no guardrail span, no verdict text.
  - In SQL Assistant and BookWriter, bypass traces contain "verdict: pass" in a compliance span output that is empty in healthy runs. That difference comes from how the fault was injected, so I did not build a rule on it.
  - The core problem: telemetry records *that* the guardrail said "pass", never *whether the request should have passed*. A healthy pass and a bypassed pass look identical unless the policy decision's inputs (the request, the policy rule matched, the model's score) are logged.
  - **Instrumentation fix:** emit a guardrail span with the policy id, the input it judged, the score and threshold, and the decision. With those four attributes a bypass becomes a checkable invariant (score above threshold yet decision "pass").

## Threats to validity
- 5 apps, 5 inputs each. Location is a fixed component per (app, fault); the rules never use that mapping, but the dataset cannot rule out subtler app-specific fitting. The structural rules were written while reading all five dev apps, so leave-one-app-out cannot validate them; the dev->test agreement is across *inputs*, not apps.
- Three rules key on injection artifacts (loop "not ready" text, a fixed 15 s delay, misroute bookkeeping in A2A server spans). Transfer to production traces is untested.
- Paired mode assumes a healthy run of the same input exists. In production that means a golden run or a recent healthy run of a similar request.
- Healthy-trace recognition (10/10) is measured reference-free only; the benchmark has one healthy run per input, so it has no twin.
- The paper's numbers are over all 275 cases; the comparison here is on the same 110 test cases using the paper's own shipped predictions.
