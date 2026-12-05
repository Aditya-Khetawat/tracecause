"""DEV-only helper: python experiments/peek.py <fault_type> [app_prefix]"""
import json, sys, collections as C
from tracecause.ingest import load_case, load_labels
L = load_labels("bench"); dev = set(json.load(open("splits/split_v1.json", encoding="utf-8"))["dev"])
ft = sys.argv[1]; ap = sys.argv[2] if len(sys.argv) > 2 else ""
for u in sorted(dev):
    j = L[u]
    if j["fault_type"] != ft or not j["agent"].startswith(ap): continue
    d, r = u.split("/", 1); t = load_case(f"bench/{d}/{r}", u)
    print("##", j["agent"][:12], u.split("/")[-1], "truth:", j["location"], "routed_to:", j["routed_to"], "n=", len(t.spans))
    for s in t.spans:
        if s.level != "DEFAULT" or (s.status_message):
            print("  ERR", s.kind, s.name, s.level, "|", (s.status_message or "")[:120], "|", (s.output or "")[:120])
