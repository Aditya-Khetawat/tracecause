"""Typed trace model. Every input format is normalized into these."""
from __future__ import annotations

from pydantic import BaseModel

FAULT_TYPES = [
    "a2a_latency", "a2a_timeout", "agent_misroute", "context_overflow", "corruption",
    "guardrail_bypass", "infinite_loop", "latency", "tool_failure", "wrong_tool", "no_fault",
]


class Span(BaseModel):
    id: str
    parent_id: str | None = None
    kind: str                      # AGENT, LLM_CALL, TOOL_CALL, MEMORY, CHAIN, SPAN, ...
    name: str
    level: str = "DEFAULT"         # DEFAULT / ERROR / ...
    start: str | None = None
    duration_ms: float | None = None
    status_message: str | None = None
    input: str | None = None
    output: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None


class Trace(BaseModel):
    uid: str
    app: str
    question: str | None = None
    spans: list[Span]


class Candidate(BaseModel):
    """One ranked guess: a fault type and the component it blames."""
    fault_type: str
    component: str | None = None
    score: float = 0.0
    evidence: list[str] = []       # span ids / attributes the guess relied on


class Diagnosis(BaseModel):
    uid: str
    ranking: list[Candidate]       # best first
