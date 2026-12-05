"""Leave-one-app-out check of the two hand-set thresholds (DEV only).
For each held-out app: pick (tool_ms, a2a_gap_s) maximising joint+no_fault on the other 4 apps, score on the held-out app."""
import itertools, json
import tracecause.detectors as D
from tracecause.ingest import load_case, load_labels
from tracecause.scorer import score_case
L = load_labels("bench"); dev = json.load(open("splits/split_v1.json", encoding="utf-8"))["dev"]
T = {u: load_case(f"bench/{u.split('/',1)[0]}/{u.split('/',1)[1]}", u) for u in dev}
def correct(u, ref=None):
    j = L[u]; rk = D.diagnose(T[u], ref).ranking; loc = j["location"] or {}
    if j["fault_type"] == "no_fault": return rk[0].fault_type == "no_fault"
    if not loc.get("name"): return False
    return score_case(j["fault_type"], loc["name"], [c.fault_type for c in rk], [c.component for c in rk])["joint"]
apps = sorted({L[u]["agent"] for u in dev}); grid = list(itertools.product([6000, 8000, 10000, 12000, 14000], [4.0, 7.0, 10.0, 12.0]))
res = {}
for tm, gap in grid:
    D.LAT_TOOL_MS, D.LAT_A2A_GAP_S = tm, gap
    res[(tm, gap)] = {u: correct(u) for u in dev}
tot = n = 0
for app in apps:
    tr_u = [u for u in dev if L[u]["agent"] != app]; te_u = [u for u in dev if L[u]["agent"] == app]
    best = max(grid, key=lambda g: sum(res[g][u] for u in tr_u))
    a = sum(res[best][u] for u in te_u); tot += a; n += len(te_u)
    print(f"held-out {app[:20]:<22} chosen {best}  held-out correct {a}/{len(te_u)}")
fixed = (12000, 10.0)
print(f"LOAO total {tot}/{n} = {tot/n:.1%}   vs hand-set {fixed}: {sum(res[fixed].values())}/{len(dev)} = {sum(res[fixed].values())/len(dev):.1%}")
print("grid range over all dev:", min(sum(v.values()) for v in res.values()), "-", max(sum(v.values()) for v in res.values()))
