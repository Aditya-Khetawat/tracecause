"""Rules-only evaluation on DEV. Prints overall, per-fault and per-app numbers with bootstrap CIs.
Usage: python experiments/eval_rules_dev.py"""
import collections as C
import json
import sys

from tracecause.detectors import diagnose
from tracecause.ingest import load_case, load_labels
from tracecause.scorer import aggregate, bootstrap_ci, score_case

L = load_labels("bench")
dev = json.load(open("splits/split_v1.json", encoding="utf-8"))["dev"]


def tr(u):
    d, r = u.split("/", 1)
    return load_case(f"bench/{d}/{r}", u)


PAIRED = "--paired" in sys.argv
clean = {(L[u]["agent"], L[u]["source_case"]): u for u in dev if L[u]["fault_type"] == "no_fault"}
rows = []
for u in dev:
    j = L[u]
    ref = None
    if PAIRED and j["fault_type"] != "no_fault":
        ref = tr(clean[(j["agent"], j["source_case"])])
    dg = diagnose(tr(u), ref)
    # rank by distinct fault types, keep the first component per type
    seen, ranking, comps = set(), [], []
    for c in dg.ranking:
        if c.fault_type not in seen:
            seen.add(c.fault_type); ranking.append(c.fault_type); comps.append(c.component)
    loc = j["location"] or {}
    s = score_case(j["fault_type"], loc.get("name"), ranking, comps)
    rows.append(s | {"true": j["fault_type"], "app": j["agent"], "uid": u, "pred": ranking[:1]})

a = aggregate(rows)
joint = [r["joint"] for r in rows if r.get("has_loc")]
lo, hi = bootstrap_ci(joint)
print("MODE:", "paired (clean twin)" if PAIRED else "reference-free")
print(f"DEV n={len(rows)}  AC@1={a['ac1']:.1%}  AC@3={a['ac3']:.1%}  Loc@1={a['loc1']:.1%}  JOINT={a['joint']:.1%} [{lo:.1%},{hi:.1%}]")
nf = [r for r in rows if r["true"] == "no_fault"]
print(f"no_fault correctly recognised: {sum(r['pred'] == ['no_fault'] for r in nf)}/{len(nf)}")
print(f"\n{'fault':<18}{'n':>3}{'AC@1':>7}{'Joint':>7}")
for t in sorted({r["true"] for r in rows} - {"no_fault"}):
    xs = [r for r in rows if r["true"] == t]
    print(f"{t:<18}{len(xs):>3}{sum(r['ac1'] for r in xs)/len(xs):>7.0%}{sum(r.get('joint', False) for r in xs)/len(xs):>7.0%}")
print("\nper app joint:")
for app in sorted({r["app"] for r in rows}):
    xs = [r for r in rows if r["app"] == app and r.get("has_loc")]
    print(f"  {app[:22]:<24}{sum(r['joint'] for r in xs)/len(xs):.0%}")
if "--confusion" in sys.argv:
    cm = C.Counter((r["true"], r["pred"][0]) for r in rows)
    for k, v in sorted(cm.items()):
        print(k, v)
