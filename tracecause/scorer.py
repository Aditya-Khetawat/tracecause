"""Scorer: top-1/top-3 type accuracy, component localization, joint accuracy.

Rules follow arXiv 2608.14680 and the canonicalization in the benchmark repo's rca_localization.py
(MIT, Zhang et al.). If an official scorer is released, it wins.
"""
from __future__ import annotations

import random


def norm(x) -> str:
    return str(x or "").strip().lower()


def canon(x) -> str:
    """Reduce a cited span name / truth name to its bare component identity."""
    s = norm(x)
    for pre in ("tool_call ", "llm_call ", "tool ", "a2a ", "agent ", "llm ", "memory "):
        if s.startswith(pre):
            s = s[len(pre):]
            break
    s = s.removeprefix("a2a_call_")
    for suf in ("._use", ".use", "_use"):
        if s.endswith(suf):
            s = s[: -len(suf)]
            break
    return s.strip(" ._")


def score_case(true_type: str, true_component: str | None, ranking: list[str], components: list[str | None]) -> dict:
    """ranking/components are parallel lists, best first."""
    t = canon(true_component) if true_component else None
    comps = [canon(c) for c in components]
    ac1 = bool(ranking) and ranking[0] == true_type
    ac3 = true_type in ranking[:3]
    out = {"ac1": ac1, "ac3": ac3, "has_loc": t is not None and true_type != "no_fault"}
    if out["has_loc"]:
        loc1 = bool(comps) and comps[0] == t
        out |= {"loc1": loc1, "loc3": t in comps[:3], "joint": ac1 and loc1}
    return out


def aggregate(rows: list[dict]) -> dict:
    faulty = [r for r in rows if r["true"] != "no_fault"]
    loc = [r for r in faulty if r["has_loc"]]
    m = lambda xs, k: sum(x[k] for x in xs) / len(xs) if xs else float("nan")
    return {"n_faulty": len(faulty), "ac1": m(faulty, "ac1"), "ac3": m(faulty, "ac3"),
            "n_loc": len(loc), "loc1": m(loc, "loc1"), "loc3": m(loc, "loc3"), "joint": m(loc, "joint")}


def bootstrap_ci(values: list[bool], n: int = 2000, seed: int = 0) -> tuple[float, float]:
    rng = random.Random(seed)
    k = len(values)
    means = sorted(sum(values[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n)]
