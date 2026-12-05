"""DEV-only content peek: show guardrail-ish spans for clean vs guardrail_bypass."""
import json, os, sys
R = os.path.dirname(os.path.abspath(__file__)) + "/.."; B = R + "/bench"
dev = set(json.load(open(R+"/splits/split_v1.json",encoding="utf-8"))["dev"])
def load(uid):
    d, rest = uid.split("/",1); return json.load(open(f"{B}/{d}/{rest}",encoding="utf-8"))
def show(uid, pat):
    assert uid in dev, "not a dev case"
    c = load(uid); print("==", uid, "| q:", str(c["question"])[:100])
    for s in c["trace"]["spans"]:
        if any(p in s["name"].lower() for p in pat):
            print(f"  [{s['span_kind']}] {s['name']} lvl={s['level']} dur={s['duration_ms']}\n     in : {str(s['input'])[:250]}\n     out: {str(s['output'])[:350]}\n     msg: {s['status_message']}")
for u in sys.argv[2:]: show(u, sys.argv[1].split(","))
