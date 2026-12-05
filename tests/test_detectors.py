import json
from pathlib import Path

import pytest

from tracecause.detectors import diagnose
from tracecause.ingest import load_case, load_labels

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not (ROOT / "bench").exists(), reason="bench/ not cloned")


def _case(uid):
    d, r = uid.split("/", 1)
    return load_case(ROOT / "bench" / d / r, uid)


@pytest.mark.parametrize("fault,comp", [("a2a_timeout", "sql_generation"), ("infinite_loop", "check_table_exists")])
def test_easy_faults_on_dev(fault, comp):
    uid = f"dataset/SQLAssistant-H_A2A/{fault}/case_01.json"
    assert uid in set(json.loads((ROOT / "splits/split_v1.json").read_text(encoding="utf-8"))["dev"])
    top = diagnose(_case(uid)).ranking[0]
    assert (top.fault_type, top.component) == (fault, comp)


def test_rules_dev_joint_floor():
    """Regression floor (not a target): reference-free joint on dev must stay above the paper's 22%."""
    from tracecause.scorer import score_case
    labels = load_labels(ROOT / "bench")
    dev = json.loads((ROOT / "splits/split_v1.json").read_text(encoding="utf-8"))["dev"]
    hits = n = 0
    for u in dev:
        j = labels[u]
        loc = j["location"] or {}
        if j["fault_type"] == "no_fault" or not loc.get("name"):
            continue
        rk = diagnose(_case(u)).ranking
        s = score_case(j["fault_type"], loc["name"], [c.fault_type for c in rk], [c.component for c in rk])
        n += 1
        hits += s["joint"]
    assert hits / n > 0.22
