# GATE.md: validation gate (partial, desk research only)

Date: 2026-12-04. Sources: arXiv HTML of 2608.14680 (read to about Section 3.5; the PDF fetch failed), the GitHub repo landing page and `dataset/` page, web searches. **Nothing here has been run locally.** Items marked (unverified) came from summaries, not primary text.

## Verdict: CONDITIONAL GO
G1 and G2 look favourable. G3 is weaker than the brief assumed (no hidden test split). G4 and G5 need hands-on work. Do G4/G5 before any detector code.

## G1: has anyone beaten 22%? Probably not (limited search)
- Searches found no paper reporting results on AgentChaosBench beyond the original one. Search was shallow; run Semantic Scholar "cited by" for 2608.14680 before committing.
- The paper itself says a rule-based non-LLM detector is "left to future work". That is exactly the gap this project fills.
- Baselines are zero-shot LLMs with one shared prompt (Qwen3 1.7B/4B/14B, Qwen3.5-9B, DeepSeek-v4-pro). No few-shot or specialised baseline.
- A later TRUST 2026 version, "AgentChaosBench: Benchmarking External Fault Detection and Localization in Agentic Systems", may differ from v1. Read it.

## G2: usable data? Yes, apparently
- Repo: https://github.com/kevinzck8k/agentic-fault-diagnosis, public, MIT licence (per README badge; LICENSE file not opened).
- Contains `dataset*/` folders (SQL Assistant, Book Writer, Social Media, Landing Page, Recruitment), `labels.jsonl`, scoring helpers (`rca_*.py`), `trace_view.py`.
- Resolved after cloning (`bench/`, 172 MB, MIT LICENSE confirmed): 5 folders x 55 cases = 275 `case_NN.json`, each folder with a 55-line `labels.jsonl`. Labels are fully public. Label fields: case_uid, agent, fault_type, fault_id, required_kind, detection_signal, location {kind, name, call_index}, routed_to, spans_total. Case files are `agentic_fault_case/v1` dicts with `question` and `trace.spans` (id, parent_id, span_kind, name, start/end time...). Repo also has `results/` (rca_structured, rca_raw, rca_paired, rca_localization), which may hold the baseline predictions needed for G4.
- Trace format is Langfuse-style spans (id, name, kind, level, start, duration, filtered input/output), **not OTLP**. The OTel adapter in the brief is a separate, additional job.

## G3: fair evaluation. Weaker than assumed
- **No hidden test split is described.** `labels.jsonl` is in the public repo, labelled "held out" in the sense of not given to the diagnoser. So all 275 traces are effectively dev data.
- Consequence: the brief's "touch held-out once" rule needs our own frozen split, made before looking at any trace in detail: stratified by fault type and app, plus leave-one-app-out as the primary protocol. Claims must say "own split", not "official held-out".
- Metric definitions (from the paper):
  - Type accuracy AC@1/AC@3 over 250 faulty cases; ranked list over 11 classes (10 faults + No Fault). Random is about 9%.
  - Location is **component-level**: the cited span must resolve to the ground-truth component after normalising span-kind and delegation-name decorations. Scored on 225 cases (Context Overflow and No Fault have no location).
  - Joint AC@1 needs both top-1 type and the predicted component right.
  - Not stated: whether agent, boundary, span id or call index must also match; the exact "compact prediction format"; the official scorer (paper says it will be released later).
- Action: reimplement the scorer from the paper and the repo's `rca_*.py`; if an official one appears, it wins.

## Facts worth knowing before designing
- Top-3 recall per fault (out of 25), best models:
  - Tool Failure 24-25
  - A2A Timeout up to 23
  - Tool Latency up to 11
  - A2A Latency up to 13
  - Agent Misroute up to 10
  - Tool Misroute up to 5
  - Output Corruption up to 5
  - Infinite Loop up to 12
  - Context Overflow up to 8 (one 1.7B anomaly; others 0-2)
  - Guardrail Bypass 0-1
- Reference-trace effect (paper's headline): up to +55 points on Context Overflow, helps some latency and routing faults, fault-specific, does not rescue Guardrail Bypass. Every faulty case has a same-input clean run.
- Guardrail Bypass signal per the paper: a "pass" verdict on a policy-violating request. A rule cannot see policy violation; an LLM judging the request text might. H4 is testable but not guaranteed.
- A rule-based detector that uses the reference (latency delta, span-count delta, repeat counts, output-size ratio, error level) plausibly clears 22% joint on its own. Plausible, not shown.

## G4 and G5 results (run 2026-12-04)
**G4, baseline reproduced (scorer-level only).** Running the repo's own `rca_localization.py` and `rca_summary.py` on its shipped predictions in `results/` gives:
- DeepSeek-v4-pro: type AC@1 25% (paper 24.8%), Loc@1 31%, Loc@3 45%, **joint 22%**.
- Qwen3.5-9B joint 16%, Qwen3-14B 15%, Qwen3-4B 9%, Qwen3-1.7B 8%.
- This matches the paper's "8-22%" and confirms the 22% is DeepSeek-v4-pro. The LLMs were NOT re-run; only the scoring was reproduced. The shipped predictions are a free LLM-only baseline for ablations.
- DeepSeek per-fault AC@1: tool_failure 80%, a2a_timeout 76%, latency 32%, agent_misroute 24%, corruption 16%, a2a_latency 4%, infinite_loop 4%, guardrail_bypass 4%, context_overflow 0%, wrong_tool 8%; no_fault detected 36%.
- Scoring rules to copy: location is the canonicalised span *name* (strip kind prefix, `a2a_call_`, `._use`); joint = top-1 type right AND top-1 cited component right; 225 cases carry a location.

**G5, data shape.**
- Pairing: every faulty case has a clean same-input run (25 clean cases: 5 apps x 5 inputs; each clean case pairs with 10 faulty ones via `source_case`). So reference alignment is always available in this benchmark. In real use it is not, which is why a reference-free variant must also be reported.
- Level/status: only `a2a_timeout` shows ERROR-level spans in the SQL example. Most faults leave every span at DEFAULT, so status alone cannot find them.
- Span counts vs the clean run (SQL Assistant, input 001; clean = 64 spans):

  | Fault | Spans |
  |---|---|
  | a2a_latency | 64 |
  | latency | 63 |
  | a2a_timeout | 67 |
  | agent_misroute | 46 |
  | context_overflow | 88 |
  | corruption | 70 |
  | tool_failure | 72 |
  | wrong_tool | 76 |
  | guardrail_bypass | 104 |
  | infinite_loop | 127 |

  **Correction after the dev-only, all-apps check (`experiments/g5_structure_dev.py`, 15 dev cases per fault):** the single-example table above is misleading. Agent runs are non-deterministic, so span counts vary a lot between runs of the same input. Faulty/clean span-count ratio (min / median / max): guardrail_bypass 0.70 / 1.08 / 2.10; infinite_loop 0.94 / 1.02 / 1.99; context_overflow 0.80 / 1.09 / 3.21; wrong_tool 0.72 / 1.16 / 4.37; latency 0.47 / 1.14 / 3.61; corruption 0.37 / 1.02 / 1.84. Medians sit near 1.0 for nearly everything. **Span count alone is not a signature.**
- Separable from the clean twin on dev: a2a_timeout (ERROR spans in 15/15; trace shrinks, median ratio 0.17) and agent_misroute (ERROR in 12/15; median ratio 0.22). tool_failure has ERROR in only 1/15, yet DeepSeek gets 80% AC@1 on it, so its signal is in span content (status message / output text), not level.
- Max span duration vs clean, median: a2a_latency +16.9 s (matches the ~15 s injection); the other timing faults are noisier.
- **H4 stays open, not refuted.** Bypass has no reliable structural signature (ratio 0.70-2.10, no ERROR spans). Whether the guardrail span's output text differs is the next thing to check, on dev only.
- Consequence: rules will have to read span content (guardrail verdict, tool output, status message, repeated identical calls) and not just structure, and the LLM adjudicator matters more than the brief assumed.
- Caution: a rule that exploits a benchmark artifact would not transfer to real traces. State this as a limitation.


**Guardrail-bypass content check (dev only, `experiments/g5_content_dev.py`).**
- SQL Assistant and BookWriter bypass traces (6/6 dev cases) contain an explicit `verdict: pass` text in a compliance span output; no dev clean trace does. The other three apps (LandingPage, Recruitment, SocialMedia; 9/9 dev cases) show no verdict text and no guardrail span name at all.
- So the signal exists in 2 of 5 apps and is plausibly a harness artifact of how the bypass was injected (the clean trace has the span with empty output). It does not transfer to the other apps, and leave-one-app-out will show that.
- H4 status: mostly supported (3/5 apps have no guardrail evidence in the trace); the partial signal in 2/5 is reported as an artifact-driven exception, not a win.

Gate status: G1 probable pass (shallow search), G2 pass, G3 pass with caveat (own split required), G4 pass at scorer level, G5 done on dev (all apps): structure alone separates only a2a_timeout and agent_misroute.

**Split frozen:** `splits/split_v1.json` (sha256 4e7b36a93c96...), made by `experiments/make_split.py`. dev = source_case 001-003 (165 cases), test = 004-005 (110 cases), pairs kept together, 15/10 cases per condition. Nothing in test has been inspected; all exploration above used dev only. Primary protocol: leave-one-app-out on dev.

## Unverified / still open
- The 22% joint figure's model (a summary says DeepSeek-v4-pro; text does not confirm).
- Section 5 and RQ4 numbers (not read verbatim).
- Whether `labels.jsonl` really contains full labels for all 275 cases.
- Secondary-blog claims beyond Table 4 (Table 4 itself confirms guardrail 0-1/25).

## Next steps (in order)
1. Clone the repo (needs the user's OK to download); count cases, open `labels.jsonl`, check schema and licence file.
2. Hand-inspect 10-20 traces across fault types (G5); write down which signals exist.
3. Freeze our own split and commit it.
4. Reimplement the scorer; reproduce the baseline (DeepSeek API or a local Qwen), expecting about 25% type AC@1 and up to 22% joint. If not within a few points, stop and investigate.
5. Only then scaffold `tracecause`.

## Risks added by this pass
- Public labels invite overfitting; discipline is entirely on us, so leave-one-app-out is mandatory.
- Only 5 apps means rules may learn app-specific span names; component-level matching leaks naming conventions.
- Baseline reproduction costs API money (DeepSeek) or needs a GPU for local Qwen.
