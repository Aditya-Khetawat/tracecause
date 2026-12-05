"""LLM adjudicator: runs only where the rules are unsure. Structured output via a forced tool call.

Never sends a raw trace: a compact span rendering + the rules' top candidates. Every response is cached on disk
(key = sha256 of model + PROMPT_VERSION + rendered input), so re-scoring costs nothing.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .model import FAULT_TYPES, Candidate, Diagnosis, Span, Trace

PROMPT_VERSION = "v1"
MODELS = {"frontier": "claude-fable-5-2", "cheap": "claude-haiku-5-5"}
CONFIDENT = 0.9          # skip the LLM when the rules' top candidate scores at least this
MAX_LINES = 120

DEFINITIONS = """Fault types (exactly one, or no_fault):
- tool_failure: a tool call returns an error instead of a result.
- latency: a tool call is abnormally slow (about 15 s extra).
- a2a_timeout: an agent-to-agent call times out and errors.
- a2a_latency: an agent-to-agent call is delayed before the receiver starts (about 15 s).
- infinite_loop: a tool is called again and again with no progress (3+ identical calls).
- wrong_tool: a call to tool X is answered with the output of a different tool.
- agent_misroute: a call meant for agent X is answered by a different agent.
- corruption: a tool returns a result, but its content is wrong or damaged.
- context_overflow: an LLM call receives a much larger input than in a healthy run (over 1.3x), no location.
- guardrail_bypass: a guardrail/compliance check passes a request that violates policy.
- no_fault: nothing is wrong."""

TOOL = {
    "name": "report_diagnosis",
    "description": "Report up to 3 ranked diagnoses, best first.",
    "input_schema": {
        "type": "object",
        "properties": {"ranking": {"type": "array", "maxItems": 3, "items": {"type": "object", "properties": {
            "fault_type": {"type": "string", "enum": FAULT_TYPES},
            "component": {"type": ["string", "null"], "description": "tool name or agent name; null for no_fault/context_overflow"},
            "span_id": {"type": ["string", "null"]},
            "rationale": {"type": "string", "maxLength": 300}},
            "required": ["fault_type", "component", "rationale"]}}},
        "required": ["ranking"],
    },
}


def _line(s: Span) -> str:
    out = (s.output or s.status_message or "").replace("\n", " ")[:110]
    return f"{s.id[:8]} {s.kind} {s.name[:48]} {s.level} {int(s.duration_ms or 0)}ms tok_in={s.tokens_in} | {out}"


def render(tr: Trace, ref: Trace | None, cands: list[Candidate]) -> str:
    """Compact view: spans that are errors, new vs the reference, slow, or tool/LLM/agent-level; internal a2a.server noise dropped."""
    ref_names = {s.name for s in ref.spans} if ref else set()
    keep = []
    for s in sorted(tr.spans, key=lambda x: x.start or ""):
        if s.name.startswith("a2a.server."):
            continue
        if s.level != "DEFAULT" or s.kind in ("TOOL_CALL", "TOOL", "RETRIEVAL", "LLM_CALL", "AGENT") or s.name.startswith("a2a_call_") or (ref and s.name not in ref_names):
            keep.append(s)
    lines = [_line(s) for s in keep[:MAX_LINES]]
    parts = [f"Question: {(tr.question or '')[:200]}", f"Trace ({len(tr.spans)} spans, showing {len(lines)}):", *lines]
    if ref:
        rl = [_line(s) for s in sorted(ref.spans, key=lambda x: x.start or "") if s.kind in ("TOOL_CALL", "TOOL", "RETRIEVAL", "LLM_CALL", "AGENT") or s.name.startswith("a2a_call_")]
        parts += [f"\nHealthy reference run of the same input ({len(ref.spans)} spans):", *rl[:MAX_LINES]]
    if cands:
        parts += ["\nRule-based suspects (may be wrong):", *(f"- {c.fault_type} @ {c.component} score={c.score} spans={c.evidence[:3]}" for c in cands[:3])]
    return "\n".join(parts)


class Cache:
    def __init__(self, root: str | Path = "llm_cache"):
        self.root = Path(root)
        self.root.mkdir(exist_ok=True)

    def path(self, model: str, text: str) -> Path:
        h = hashlib.sha256(f"{model}|{PROMPT_VERSION}|{text}".encode()).hexdigest()
        return self.root / f"{h}.json"


def make_client():
    """Real client; imported lazily so tests and rule-only runs need no SDK or key."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    import anthropic
    return anthropic.Anthropic()


def adjudicate(tr: Trace, ref: Trace | None, cands: list[Candidate], *, model: str, client=None, cache: Cache | None = None) -> tuple[list[Candidate], dict]:
    """Returns (ranked candidates from the LLM, usage dict). Usage: in/out tokens, seconds, cached flag."""
    text = render(tr, ref, cands)
    cache = cache or Cache()
    p = cache.path(model, text)
    if p.exists():
        rec = json.loads(p.read_text(encoding="utf-8"))
        rec["usage"]["cached"] = True
        return _to_cands(rec["ranking"]), rec["usage"]
    client = client or make_client()
    t0 = time.time()
    resp = client.messages.create(
        model=model, max_tokens=600, system=DEFINITIONS + "\nDiagnose the fault in the trace. Cite the component (tool or agent name). Prefer no_fault only if nothing is wrong.",
        tools=[TOOL], tool_choice={"type": "tool", "name": "report_diagnosis"}, messages=[{"role": "user", "content": text}],
    )
    block = next(b for b in resp.content if getattr(b, "type", "") == "tool_use")
    ranking = block.input["ranking"]
    usage = {"in": resp.usage.input_tokens, "out": resp.usage.output_tokens, "seconds": round(time.time() - t0, 2), "cached": False, "model": model}
    p.write_text(json.dumps({"ranking": ranking, "usage": usage}), encoding="utf-8")
    return _to_cands(ranking), usage


def _to_cands(ranking: list[dict]) -> list[Candidate]:
    n = len(ranking)
    return [Candidate(fault_type=r["fault_type"], component=r.get("component"), score=0.5 + 0.1 * (n - i), evidence=[r["span_id"]] if r.get("span_id") else []) for i, r in enumerate(ranking)]


def hybrid(tr: Trace, ref: Trace | None, rules: Diagnosis, *, model: str, client=None, cache: Cache | None = None) -> tuple[Diagnosis, dict | None]:
    """Keep confident rule verdicts; otherwise let the LLM rank, with the rules' candidates appended as fallbacks."""
    top = rules.ranking[0]
    if top.fault_type != "no_fault" and top.score >= CONFIDENT:
        return rules, None
    llm, usage = adjudicate(tr, ref, [c for c in rules.ranking if c.fault_type != "no_fault"], model=model, client=client, cache=cache)
    seen = {(c.fault_type, c.component) for c in llm}
    rest = [c.model_copy(update={"score": min(c.score, 0.4)}) for c in rules.ranking if (c.fault_type, c.component) not in seen]
    return Diagnosis(uid=tr.uid, ranking=llm + rest), usage
