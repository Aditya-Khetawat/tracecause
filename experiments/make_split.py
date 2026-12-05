"""Freeze the dev/test split. Deterministic, no randomness.
Unit = (app, source_case). Each unit holds 1 clean + 10 faulty traces, so pairs stay together
and the split is stratified by fault type and app by construction.
dev: source_case 001-003 (165 cases)   test: source_case 004-005 (110 cases)
Primary dev protocol: leave-one-application-out over the dev cases."""
import json, glob, os, hashlib
B = os.path.join(os.path.dirname(__file__), "..", "bench")
out = {"dev": [], "test": []}
for f in sorted(glob.glob(f"{B}/dataset*/labels.jsonl")):
    for l in open(f):
        j = json.loads(l)
        uid = f"{os.path.basename(os.path.dirname(f))}/{j['path']}"
        out["dev" if j["source_case"] in ("001", "002", "003") else "test"].append(uid)
for k in out: out[k].sort()
out["sha256"] = hashlib.sha256(json.dumps([out["dev"], out["test"]]).encode()).hexdigest()
json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "splits", "split_v1.json"), "w"), indent=1)
print(len(out["dev"]), len(out["test"]), out["sha256"][:12])
