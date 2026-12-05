"""DEV-only EDA: at the truth tool, faulty vs clean twin. Per fault type, per case line."""
import collections as C, json, sys
from tracecause.ingest import load_labels
L = load_labels("bench"); dev = json.load(open("splits/split_v1.json", encoding="utf-8"))["dev"]
def raw(u):
    d, r = u.split("/", 1); return json.load(open(f"bench/{d}/{r}", encoding="utf-8"))["trace"]["spans"]
clean = {(L[u]["agent"], L[u]["source_case"]): u for u in dev if L[u]["fault_type"] == "no_fault"}
want = sys.argv[1]; app = sys.argv[2] if len(sys.argv) > 2 else ""
for u in dev:
    j = L[u]
    if j["fault_type"] != want or not j["agent"].startswith(app): continue
    name = j["location"]["name"]; c = clean[(j["agent"], j["source_case"])]
    def calls(uid): return [s for s in raw(uid) if s["span_kind"] == "TOOL_CALL" and s["name"].startswith(name)]
    f, r = calls(u), calls(c)
    sig = lambda s: str(s.get("output"))[:40].replace("\n", " ")
    print(j["agent"][:8], u[-7:-5], f"calls f/c={len(f)}/{len(r)}", "| f out sigs:", dict(C.Counter(sig(s) for s in f)), "| c:", dict(C.Counter(sig(s) for s in r)))
