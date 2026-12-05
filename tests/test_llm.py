from types import SimpleNamespace

from tracecause.detectors import diagnose
from tracecause.llm import Cache, adjudicate, hybrid, render
from tracecause.model import Span, Trace


def _trace():
    sp = [Span(id="a1", kind="TOOL_CALL", name="get_schema._use", duration_ms=10, output="ok"),
          Span(id="a2", kind="SPAN", name="a2a.server.noise")]
    return Trace(uid="t", app="x", spans=sp)


class FakeClient:
    def __init__(self):
        self.calls = 0
        self.messages = self

    def create(self, **kw):
        self.calls += 1
        assert kw["tool_choice"]["name"] == "report_diagnosis"
        blk = SimpleNamespace(type="tool_use", input={"ranking": [{"fault_type": "corruption", "component": "get_schema", "rationale": "x"}]})
        return SimpleNamespace(content=[blk], usage=SimpleNamespace(input_tokens=100, output_tokens=20))


def test_render_drops_server_noise():
    assert "a2a.server.noise" not in render(_trace(), None, [])


def test_cache_and_hybrid(tmp_path):
    fc, cache, tr = FakeClient(), Cache(tmp_path), _trace()
    r1, u1 = adjudicate(tr, None, [], model="m", client=fc, cache=cache)
    r2, u2 = adjudicate(tr, None, [], model="m", client=fc, cache=cache)
    assert fc.calls == 1 and not u1["cached"] and u2["cached"] and r1 == r2
    dg, usage = hybrid(tr, None, diagnose(tr), model="m", client=fc, cache=cache)
    assert dg.ranking[0].fault_type == "corruption" and usage is not None
