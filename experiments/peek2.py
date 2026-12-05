"""DEV-only: show spans of the truth component, faulty vs paired clean. python experiments/peek2.py <fault> <app_prefix> <case>"""
import json, sys
from tracecause.ingest import load_case, load_labels
L = load_labels("bench"); dev = set(json.load(open("splits/split_v1.json", encoding="utf-8"))["dev"])
ft, ap, cs = sys.argv[1:4]
def get(u):
    d, r = u.split("/", 1); return load_case(f"bench/{d}/{r}", u)
u = next(x for x in sorted(dev) if L[x]["fault_type"] == ft and L[x]["agent"].startswith(ap) and x.endswith(f"case_{cs}.json"))
src = L[u]["source_case"]
c = next(x for x in dev if L[x]["fault_type"] == "no_fault" and L[x]["agent"] == L[u]["agent"] and L[x]["source_case"] == src)
name = L[u]["location"]["name"] if L[u]["location"] else "completion"
for tag, uid in (("FAULT", u), ("CLEAN", c)):
    t = get(uid); print("=====", tag, uid.split("/")[-1], "n=", len(t.spans))
    for s in t.spans:
        if name in s.name or (L[u]["location"] is None and s.kind == "LLM_CALL"):
            print(f"  [{s.kind}] {s.name} {s.level} dur={s.duration_ms} start={s.start}\n     in : {(s.input or '')[:160]!r}\n     out: {(s.output or '')[:200]!r}")
