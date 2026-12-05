"""Loader for the AgentChaosBench case format (agentic_fault_case/v1)."""
from __future__ import annotations

import json
from pathlib import Path

from .model import Span, Trace


def _s(x) -> str | None:
    if x is None:
        return None
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


def load_case(path: str | Path, uid: str | None = None) -> Trace:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    spans = [
        Span(
            id=s["id"], parent_id=s.get("parent_id"), kind=s.get("span_kind") or "SPAN",
            name=s["name"], level=s.get("level") or "DEFAULT", start=_s(s.get("start_time")),
            duration_ms=s.get("duration_ms"), status_message=_s(s.get("status_message")),
            input=_s(s.get("input")), output=_s(s.get("output")),
            tokens_in=(s.get("tokens") or {}).get("input"), tokens_out=(s.get("tokens") or {}).get("output"),
        )
        for s in raw["trace"]["spans"]
    ]
    return Trace(uid=uid or raw["case_uid"], app=raw["agent"], question=_s(raw.get("question")), spans=spans)


def load_labels(bench_dir: str | Path) -> dict[str, dict]:
    """uid -> label row, uid = '<dataset_dir>/<path from labels.jsonl>' (matches splits/split_v1.json)."""
    out = {}
    for f in sorted(Path(bench_dir).glob("dataset*/labels.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            j = json.loads(line)
            out[f"{f.parent.name}/{j['path']}"] = j
    return out
