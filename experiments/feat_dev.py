"""DEV-only feature table by fault type: median/min/max of candidate signals."""
import collections as C, json, statistics as S
from tracecause.ingest import load_case, load_labels
L = load_labels("bench"); dev = json.load(open("splits/split_v1.json", encoding="utf-8"))["dev"]
def raw(u):
    d, r = u.split("/", 1); return json.load(open(f"bench/{d}/{r}", encoding="utf-8"))["trace"]["spans"]
rows = C.defaultdict(list)
for u in dev:
    sp = raw(u); tc = [s for s in sp if s["span_kind"] == "TOOL_CALL"]
    byname = C.defaultdict(list)
    for s in tc: byname[s["name"]].append(s)
    maxrep = max((len(v) for v in byname.values()), default=0)
    ident_out = max((max(C.Counter(str(x.get("output"))[:200] for x in v).values()) for v in byname.values()), default=0)
    ident_in = max((max(C.Counter(str(x.get("input"))[:300] for x in v).values()) for v in byname.values()), default=0)
    distinct_out = max((len({str(x.get("output"))[:60] for x in v}) for v in byname.values() if len(v) > 1), default=0)
    tok = 0
    llm_in = max((len(str(s.get("input") or "")) for s in sp if s["span_kind"] == "LLM_CALL"), default=0)
    rows[L[u]["fault_type"]].append(dict(maxrep=maxrep, ident_out=ident_out, ident_in=ident_in, distinct_out=distinct_out, llm_in=llm_in, ntool=len(tc)))
print("sample tokens field:", [s.get("tokens") for s in raw(dev[0]) if s.get("tokens")][:2])
for t, r in sorted(rows.items()):
    f = lambda k: f"{min(x[k] for x in r)}/{S.median(x[k] for x in r):.0f}/{max(x[k] for x in r)}"
    print(f"{t:<17} maxrep {f('maxrep'):<10} ident_out {f('ident_out'):<10} ident_in {f('ident_in'):<10} distinct_out {f('distinct_out'):<9} llm_in {f('llm_in')}")
