"""Hybrid (rules + LLM) on DEV. Usage:
  python experiments/eval_hybrid_dev.py --dry-run [--paired]     # count LLM calls + token estimate, no API
  python experiments/eval_hybrid_dev.py --model cheap [--paired] [--limit N]
Cached responses are reused, so reruns cost nothing."""
import json
import sys

from tracecause.detectors import diagnose
from tracecause.ingest import load_case, load_labels
from tracecause.llm import CONFIDENT, MODELS, Cache, hybrid, render
from tracecause.scorer import aggregate, bootstrap_ci, score_case

arg = lambda k, d=None: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
PAIRED, DRY = "--paired" in sys.argv, "--dry-run" in sys.argv
model = MODELS[arg("--model", "cheap")]
limit = int(arg("--limit", 10**9))
L = load_labels("bench"); dev = json.load(open("splits/split_v1.json", encoding="utf-8"))["dev"]
tr = lambda u: load_case(f"bench/{u.split('/', 1)[0]}/{u.split('/', 1)[1]}", u)
clean = {(L[u]["agent"], L[u]["source_case"]): u for u in dev if L[u]["fault_type"] == "no_fault"}

rows, calls, chars, tin, tout, cached = [], 0, 0, 0, 0, 0
client = None
for u in dev:
    j = L[u]
    t = tr(u)
    ref = tr(clean[(j["agent"], j["source_case"])]) if PAIRED and j["fault_type"] != "no_fault" else None
    rules = diagnose(t, ref)
    top = rules.ranking[0]
    needs = top.fault_type == "no_fault" or top.score < CONFIDENT
    if DRY:
        if needs:
            calls += 1; chars += len(render(t, ref, [c for c in rules.ranking if c.fault_type != "no_fault"]))
        continue
    if needs and calls >= limit:
        dg, usage = rules, None
    else:
        if client is None:
            from tracecause.llm import make_client
            client = make_client()
        dg, usage = hybrid(t, ref, rules, model=model, client=client, cache=Cache())
        if usage:
            calls += 1; tin += usage["in"]; tout += usage["out"]; cached += usage["cached"]
    seen, ranking, comps = set(), [], []
    for c in dg.ranking:
        if c.fault_type not in seen:
            seen.add(c.fault_type); ranking.append(c.fault_type); comps.append(c.component)
    loc = j["location"] or {}
    rows.append(score_case(j["fault_type"], loc.get("name"), ranking, comps) | {"true": j["fault_type"], "pred": ranking[:1]})

if DRY:
    print(f"DRY RUN ({'paired' if PAIRED else 'reference-free'}): {calls}/{len(dev)} dev cases reach the LLM; "
          f"rendered input about {chars} chars = ~{chars // 4} input tokens (+~150 output tokens per call, plus ~350 for the system prompt and schema)")
    sys.exit()
a = aggregate(rows)
lo, hi = bootstrap_ci([r["joint"] for r in rows if r.get("has_loc")])
print(f"HYBRID {model} ({'paired' if PAIRED else 'free'}) LLM calls={calls} (cached {cached}) tokens in/out={tin}/{tout}")
print(f"AC@1={a['ac1']:.1%} AC@3={a['ac3']:.1%} Loc@1={a['loc1']:.1%} JOINT={a['joint']:.1%} [{lo:.1%},{hi:.1%}]")
nf = [r for r in rows if r["true"] == "no_fault"]
print(f"no_fault recognised {sum(r['pred'] == ['no_fault'] for r in nf)}/{len(nf)}")
for t in sorted({r["true"] for r in rows} - {"no_fault"}):
    xs = [r for r in rows if r["true"] == t]
    print(f"  {t:<17}{sum(r['ac1'] for r in xs) / len(xs):>5.0%} ac1 {sum(r.get('joint', False) for r in xs) / len(xs):>5.0%} joint")
