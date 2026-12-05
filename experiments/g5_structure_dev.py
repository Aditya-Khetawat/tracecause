"""G5 exploration on DEV ONLY: faulty-vs-clean structural deltas per fault type, per app."""
import json, os, statistics as S, collections as C
R = os.path.dirname(os.path.abspath(__file__)) + "/.."
B = R + "/bench"; dev = set(json.load(open(R + "/splits/split_v1.json", encoding="utf-8"))["dev"])
labs = {}
for d in os.listdir(B):
    if d.startswith("dataset"):
        for l in open(f"{B}/{d}/labels.jsonl", encoding="utf-8"):
            j = json.loads(l); labs[f"{d}/{j['path']}"] = j
def feats(uid):
    d, rest = uid.split("/", 1)
    sp = json.load(open(f"{B}/{d}/{rest}", encoding="utf-8"))["trace"]["spans"]
    k = C.Counter(s["span_kind"] for s in sp)
    return dict(n=len(sp), agent=k["AGENT"], llm=k["LLM_CALL"], tool=k["TOOL_CALL"],
                err=sum(1 for s in sp if s.get("level") == "ERROR"),
                dur=sum(s.get("duration_ms") or 0 for s in sp if s["span_kind"] in ("AGENT","TOOL_CALL","LLM_CALL")),
                maxdur=max((s.get("duration_ms") or 0) for s in sp))
clean = {(u.split("/")[0], labs[u]["source_case"]): feats(u) for u in dev if labs[u]["fault_type"] == "no_fault"}
rows = C.defaultdict(list)
for u in sorted(dev):
    j = labs[u]
    if j["fault_type"] == "no_fault": continue
    c = clean[(u.split("/")[0], j["source_case"])]; f = feats(u)
    rows[j["fault_type"]].append({k: f[k] - c[k] for k in f} | {"app": u.split("/")[0], "ratio": f["n"] / c["n"]})
print(f"{'fault':<17}{'n':>3} | span ratio min/med/max | d_agent min/max | d_llm | d_tool | err>0 | d_maxdur_ms med")
for t, r in sorted(rows.items()):
    rt = [x["ratio"] for x in r]
    print(f"{t:<17}{len(r):>3} | {min(rt):.2f} {S.median(rt):.2f} {max(rt):.2f} | {min(x['agent'] for x in r):>3} {max(x['agent'] for x in r):>3} | "
          f"{min(x['llm'] for x in r):>3},{max(x['llm'] for x in r):>3} | {min(x['tool'] for x in r):>3},{max(x['tool'] for x in r):>3} | "
          f"{sum(x['err']>0 for x in r):>2}/{len(r)} | {S.median(x['maxdur'] for x in r):.0f}")
