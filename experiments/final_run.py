"""Final rules-only run on one split. Writes frozen predictions and a scored summary.

  python experiments/final_run.py dev
  python experiments/final_run.py test      # run ONCE, after the detector hash is frozen

Outputs experiments/final_v1/<split>_{free,paired}.jsonl and <split>_summary.json.
Also scores the paper's shipped LLM predictions on the same cases, for a like-for-like comparison.
"""
import glob
import hashlib
import json
import sys
from pathlib import Path

from tracecause.detectors import diagnose
from tracecause.ingest import load_case, load_labels
from tracecause.scorer import aggregate, bootstrap_ci, score_case

split = sys.argv[1]
assert split in ("dev", "test")
OUT = Path("experiments/final_v1")
OUT.mkdir(parents=True, exist_ok=True)
# line endings normalised, so a Windows (CRLF) checkout and a Unix (LF) checkout hash the same
DET_HASH = hashlib.sha256(Path("tracecause/detectors.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]
frozen = OUT / "FROZEN_DETECTORS_SHA"
if split == "test":
    assert frozen.exists() and frozen.read_text().strip() == DET_HASH, "detectors changed since freeze; refusing to touch test"

L = load_labels("bench")
cases = json.loads(Path("splits/split_v1.json").read_text(encoding="utf-8"))[split]


def tr(u):
    d, r = u.split("/", 1)
    return load_case(f"bench/{d}/{r}", u)


clean = {(L[u]["agent"], L[u]["source_case"]): u for u in cases if L[u]["fault_type"] == "no_fault"}


def dedup(ranking):
    seen, types, comps = set(), [], []
    for c in ranking:
        if c.fault_type not in seen:
            seen.add(c.fault_type)
            types.append(c.fault_type)
            comps.append(c.component)
    return types, comps


def summarize(rows):
    a = aggregate(rows)
    j = [r["joint"] for r in rows if r.get("has_loc")]
    t1 = [r["ac1"] for r in rows if r["true"] != "no_fault"]
    nf = [r for r in rows if r["true"] == "no_fault"]
    a["joint_ci"] = bootstrap_ci(j)
    a["ac1_ci"] = bootstrap_ci(t1)
    a["no_fault_ok"] = f"{sum(r['pred'] == 'no_fault' for r in nf)}/{len(nf)}"
    a["per_fault"] = {}
    for t in sorted({r["true"] for r in rows} - {"no_fault"}):
        xs = [r for r in rows if r["true"] == t]
        a["per_fault"][t] = {"n": len(xs), "ac1": sum(r["ac1"] for r in xs) / len(xs),
                             "joint": (sum(r.get("joint", False) for r in xs) / len(xs)) if xs[0].get("has_loc") else None}
    a["per_app_joint"] = {}
    for app in sorted({r["app"] for r in rows}):
        xs = [r for r in rows if r["app"] == app and r.get("has_loc")]
        a["per_app_joint"][app] = sum(r["joint"] for r in xs) / len(xs)
    return a


summary = {"split": split, "n": len(cases), "detectors_sha": DET_HASH, "rules": {}, "paper_llm_baselines": {}}
for mode in ("free", "paired"):
    rows, preds = [], []
    for u in cases:
        j = L[u]
        # healthy traces are always scored reference-free: the benchmark has no second healthy run to pair them with
        ref = tr(clean[(j["agent"], j["source_case"])]) if mode == "paired" and j["fault_type"] != "no_fault" else None
        dg = diagnose(tr(u), ref)
        types, comps = dedup(dg.ranking)
        loc = j["location"] or {}
        s = score_case(j["fault_type"], loc.get("name"), types, comps)
        rows.append(s | {"true": j["fault_type"], "app": j["agent"], "pred": types[0]})
        preds.append({"uid": u, "ranking": [{"fault_type": t, "component": c} for t, c in zip(types, comps)],
                      "evidence": [c.evidence for c in dg.ranking[:3]]})
    (OUT / f"{split}_{mode}.jsonl").write_text("\n".join(json.dumps(p) for p in preds) + "\n", encoding="utf-8")
    summary["rules"][mode] = summarize(rows)

# paper's shipped LLM predictions (structured view, single trace), restricted to the same cases
key = lambda u: "/".join(u.split("/")[-3:])
want = {key(u): u for u in cases}
for slug in ("deepseek_v4_pro", "qwen3_14b", "qwen3_5_9b"):
    got = {}
    for f in glob.glob(f"bench/results/rca_localization/*_{slug}_structured.jsonl"):
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if key(r["case"]) in want:
                got[key(r["case"])] = r
    rows = []
    for k, r in got.items():
        j = L[want[k]]
        loc = j["location"] or {}
        s = score_case(j["fault_type"], loc.get("name"), r["ranking"], r.get("pred_components") or [])
        rows.append(s | {"true": j["fault_type"], "app": j["agent"], "pred": (r["ranking"] or ["?"])[0]})
    summary["paper_llm_baselines"][slug] = summarize(rows) | {"n_scored": len(rows)}

(OUT / f"{split}_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


def line(name, a):
    lo, hi = a["joint_ci"]
    return f"{name:<26} AC@1 {a['ac1']:6.1%}  Loc@1 {a['loc1']:6.1%}  JOINT {a['joint']:6.1%} [{lo:.1%},{hi:.1%}]  healthy ok {a['no_fault_ok']}"


print(f"split={split} n={len(cases)} detectors_sha={DET_HASH}")
for m, a in summary["rules"].items():
    print(line(f"rules ({m})", a))
for s, a in summary["paper_llm_baselines"].items():
    print(line(f"paper LLM {s}", a))
print("\nper fault joint (free / paired / deepseek):")
for t, v in summary["rules"]["free"]["per_fault"].items():
    p = summary["rules"]["paired"]["per_fault"][t]
    d = summary["paper_llm_baselines"]["deepseek_v4_pro"]["per_fault"].get(t, {})
    f = lambda x: "  n/a" if x is None else f"{x:5.0%}"
    print(f"  {t:<17} {f(v['joint'])} {f(p['joint'])} {f(d.get('joint'))}   (AC@1 {v['ac1']:.0%} / {p['ac1']:.0%} / {d.get('ac1', 0):.0%})")
