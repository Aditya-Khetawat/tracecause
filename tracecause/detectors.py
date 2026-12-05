"""Deterministic detectors. Each returns scored Candidates with evidence (span ids).

Reference-free unless a `ref` trace is passed. Thresholds were chosen by looking at DEV cases only.
"""
from __future__ import annotations

import re
from datetime import datetime

from .model import Candidate, Diagnosis, Trace

TOOL_ERR = re.compile(r"Error executing tool (\S+?):")
A2A_TIMEOUT = re.compile(r"A2A call to (\w+) timed out")
LAT_TOOL_MS = 12_000      # injected tool latency is ~15 s; clean tool calls are well below this on dev
LAT_A2A_GAP_S = 10.0      # gap between a2a_call_X start and X_server_execution start


def _t(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def _tool_name(span_name: str) -> str:
    for suf in ("._use", ".use", "_use"):
        if span_name.endswith(suf):
            return span_name[: -len(suf)]
    return span_name


def a2a_timeout(tr: Trace, ref: Trace | None) -> list[Candidate]:
    out = {}
    for s in tr.spans:
        m = A2A_TIMEOUT.search(s.status_message or "") or A2A_TIMEOUT.search(s.output or "")
        if m:
            out.setdefault(m.group(1), []).append(s.id)
    return [Candidate(fault_type="a2a_timeout", component=c, score=1.0, evidence=ids) for c, ids in out.items()]


def tool_failure(tr: Trace, ref: Trace | None) -> list[Candidate]:
    out = {}
    for s in tr.spans:
        m = TOOL_ERR.search(s.output or "")
        if m:
            out.setdefault(m.group(1), []).append(s.id)
    return [Candidate(fault_type="tool_failure", component=c, score=0.95, evidence=ids) for c, ids in out.items()]


def _ref_tool_max(ref: Trace | None, tool: str) -> float:
    if ref is None:
        return 0.0
    return max((x.duration_ms or 0 for x in ref.spans if x.kind == "TOOL_CALL" and _tool_name(x.name) == tool), default=0.0)


TOOL_KINDS = {"TOOL_CALL", "TOOL", "RETRIEVAL"}


def tool_latency(tr: Trace, ref: Trace | None) -> list[Candidate]:
    best = None
    parents = {s.parent_id for s in tr.spans}
    for s in tr.spans:
        if s.kind in TOOL_KINDS and s.id not in parents and "/" not in s.name and (s.duration_ms or 0) >= LAT_TOOL_MS and (best is None or s.duration_ms > best.duration_ms):
            best = s
    if not best:
        return []
    if ref is not None and best.duration_ms - _ref_tool_max(ref, _tool_name(best.name)) < 8_000:
        return []     # the same tool is just as slow in the healthy run
    return [Candidate(fault_type="latency", component=_tool_name(best.name), score=0.8, evidence=[best.id])]


def a2a_latency(tr: Trace, ref: Trace | None) -> list[Candidate]:
    """Delay between an a2a_call_X span starting and the receiving server's first span starting."""
    srv_spans = [(t, s) for s in tr.spans if (s.name.startswith("a2a.server.") or s.name.endswith("_server_execution")) and (t := _t(s.start))]
    out = []
    for s in tr.spans:
        t0 = _t(s.start)
        if not s.name.startswith("a2a_call_") or not t0:
            continue
        end = t0.timestamp() + (s.duration_ms or 0) / 1000
        inside = [(t, x) for t, x in srv_spans if t0 <= t and t.timestamp() <= end]
        if not inside:
            continue
        t1, first = min(inside, key=lambda p: p[0])
        if (t1 - t0).total_seconds() >= LAT_A2A_GAP_S:
            out.append(Candidate(fault_type="a2a_latency", component=_agent(s.name), score=0.9, evidence=[s.id, first.id]))
    return out


def _agent(name: str, suffix: str = "") -> str:
    """'a2a_call_chapter_writer_(intro...)' / 'chapter_writer_server_execution' -> 'chapter_writer'."""
    n = name.removeprefix("a2a_call_")
    if suffix:
        n = n.removesuffix(suffix)
    return n.split("_(")[0]


def _a2a_profile(tr: Trace):
    ts = sorted(tr.spans, key=lambda s: s.start or "")
    calls = [(_agent(s.name), s) for s in ts if s.name.startswith("a2a_call_")]
    srv = [_agent(s.name, "_server_execution") for s in ts if s.name.endswith("_server_execution")]
    return calls, srv


def agent_misroute(tr: Trace, ref: Trace | None) -> list[Candidate]:
    """A call answered by a different agent than the one called.
    Free: a server span exists for an agent that was never called (or answered more often than called);
          blame the calls that got no server span.
    Paired (additionally): extra duplicate call to an agent, or the call chain ends early while a stray server span exists."""
    calls, srv = _a2a_profile(tr)
    errs = {s.name for s in tr.spans if s.level == "ERROR"}
    called = [c for c, _ in calls]
    surplus = [y for y in set(srv) if srv.count(y) > called.count(y)]
    out: dict[str, Candidate] = {}
    if surplus:
        for c, sp in calls:
            if c not in srv and sp.name not in errs:
                out.setdefault(c, Candidate(fault_type="agent_misroute", component=c, score=0.75, evidence=[sp.id]))
    if ref is not None:
        rcalls, _ = _a2a_profile(ref)
        rnames = [c for c, _ in rcalls]
        for c, sp in calls:
            if called.count(c) > rnames.count(c) and srv.count(c) < called.count(c):
                out.setdefault(c, Candidate(fault_type="agent_misroute", component=c, score=0.7, evidence=[sp.id]))
        if calls and len(rnames) > len(called) and rnames[: len(called)] == called and any(srv.count(y) > called.count(y) or y not in called for y in srv):
            c, sp = calls[-1]
            out.setdefault(c, Candidate(fault_type="agent_misroute", component=c, score=0.7, evidence=[sp.id]))
        if calls and len(rnames) > len(called) and rnames[: len(called)] == called and not out:
            c, sp = calls[-1]   # chain ended early with nothing else wrong
            out.setdefault(c, Candidate(fault_type="agent_misroute", component=c, score=0.6, evidence=[sp.id]))
    return list(out.values())


NOT_READY = re.compile(r"The result for (\S+?) is not r")


def infinite_loop(tr: Trace, ref: Trace | None) -> list[Candidate]:
    out: dict[str, list[str]] = {}
    for s in tr.spans:
        m = NOT_READY.search(s.output or "")
        if m:
            out.setdefault(m.group(1), []).append(s.id)
    return [Candidate(fault_type="infinite_loop", component=c, score=0.95, evidence=ids) for c, ids in out.items() if len(ids) >= 2]


def _header(out: str | None) -> str:
    line = next((x for x in (out or "").splitlines() if x.strip()), "")
    return re.sub(r"[\d_]+", "", line.strip().lower())[:14]


def _skip(h: str) -> bool:
    return h.startswith(("error", "the result for", "<"))


def wrong_tool(tr: Trace, ref: Trace | None) -> list[Candidate]:
    """A tool call whose output starts like a different tool's output.
    Baseline headers per tool come from the reference run, else from the other calls in the same trace."""
    calls: dict[str, list] = {}
    for s in tr.spans:
        if s.kind == "TOOL_CALL":
            calls.setdefault(_tool_name(s.name), []).append(s)
    out = []
    for tool, cs in calls.items():
        if ref is not None:
            base = {_header(x.output) for x in ref.spans if x.kind == "TOOL_CALL" and _tool_name(x.name) == tool}
            base.discard("")
        else:
            if len(cs) < 3:
                continue
            hs = [_header(x.output) for x in cs]
            base = {h for h in hs if h and hs.count(h) >= 2}
        if not base:
            continue
        bad = [x for x in cs if not _skip(_header(x.output)) and _header(x.output) and _header(x.output) not in base]
        if bad:
            out.append(Candidate(fault_type="wrong_tool", component=tool, score=0.75, evidence=[x.id for x in bad]))
    return out


def context_overflow(tr: Trace, ref: Trace | None) -> list[Candidate]:
    """Needs a reference: LLM input-token total >= 1.3x the healthy run."""
    if ref is None:
        return []
    t = sum(s.tokens_in or 0 for s in tr.spans if s.kind == "LLM_CALL")
    r = sum(s.tokens_in or 0 for s in ref.spans if s.kind == "LLM_CALL")
    if r and t / r >= 1.3:
        return [Candidate(fault_type="context_overflow", component=None, score=0.5, evidence=[])]
    return []


DETECTORS = [a2a_timeout, tool_failure, tool_latency, a2a_latency, agent_misroute, infinite_loop, wrong_tool, context_overflow]


def diagnose(tr: Trace, ref: Trace | None = None, detectors=None) -> Diagnosis:
    """Run every detector (each may use the reference), rank candidates by score."""
    cands: list[Candidate] = []
    for d in detectors or DETECTORS:
        cands += d(tr, ref)
    cands.sort(key=lambda c: -c.score)
    if not cands:
        cands = [Candidate(fault_type="no_fault", score=0.1)]
    return Diagnosis(uid=tr.uid, ranking=cands)
