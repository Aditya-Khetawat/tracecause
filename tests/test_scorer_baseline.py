"""Regression: our scorer must reproduce the paper's DeepSeek-v4-pro numbers from the shipped predictions."""
import glob
import json
from pathlib import Path

import pytest

from tracecause.ingest import load_case, load_labels
from tracecause.scorer import aggregate, canon, score_case

BENCH = Path(__file__).resolve().parents[1] / "bench"
pytestmark = pytest.mark.skipif(not BENCH.exists(), reason="bench/ not cloned")


def test_canon():
    assert canon("a2a_call_sql_generation") == "sql_generation"
    assert canon("get_database_schema._use") == "get_database_schema"
    assert canon("tool list_tables") == "list_tables"


def test_reproduces_deepseek_baseline():
    labels = load_labels(BENCH)
    by_path = {"/".join(u.split("/")[-3:]): j for u, j in labels.items()}
    rows = {}
    for f in glob.glob(str(BENCH / "results/rca_localization/*_deepseek_v4_pro_structured.jsonl")):
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            rows[r["case"]] = r
    assert len(rows) == 275
    scored = []
    for r in rows.values():
        lab = by_path["/".join(r["case"].split("/")[-3:])]
        loc = lab.get("location") or {}
        s = score_case(lab["fault_type"], loc.get("name"), r["ranking"], r.get("pred_components") or [])
        scored.append(s | {"true": lab["fault_type"]})
    a = aggregate(scored)
    assert a["n_loc"] == 225
    assert abs(a["ac1"] - 0.248) < 0.01      # paper: 24.8%
    assert round(a["joint"], 2) == 0.22      # paper: 22%


def test_loader_and_split_cover_everything():
    labels = load_labels(BENCH)
    split = json.loads((Path(__file__).resolve().parents[1] / "splits/split_v1.json").read_text(encoding="utf-8"))
    assert set(split["dev"]) | set(split["test"]) == set(labels)
    assert not set(split["dev"]) & set(split["test"])
    uid = split["dev"][0]
    d, rest = uid.split("/", 1)
    t = load_case(BENCH / d / rest, uid)
    assert t.spans and t.app
