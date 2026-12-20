"""No patient data reaches the LLM: one test for every clinic tool, and the trace is checked too.

The fake clinic answers are seeded with sentinel names, ids, phone numbers and notes
(tests/clinic_data.py). None may appear in what a tool returns. A new clinic tool can't be added
without a case here: test_every_clinic_tool_has_a_privacy_case fails until it has one.
"""

import json

import pytest

from clinic_agent.agent import run_agent
from clinic_agent.tools import CLINIC_TOOLS, run_tool
from clinic_agent.trace import Tracer, read_all
from clinic_data import CALLS, SENTINELS
from conftest import FakeEnv, ScriptedLLM, ok_json, reply


def env_for(routes):
    return FakeEnv({path: ok_json(body) for path, body in routes.items()})


def test_every_clinic_tool_has_a_privacy_case():
    assert set(CALLS) == CLINIC_TOOLS


@pytest.mark.parametrize("name", sorted(CALLS))
def test_no_sentinel_leaves_a_clinic_tool(name):
    args, routes = CALLS[name]
    r = run_tool(name, args, env_for(routes))
    assert r["ok"], r
    text = json.dumps(r, ensure_ascii=False)
    leaks = [s for s in SENTINELS if s in text]
    assert not leaks, f"{name} leaked {leaks}"


@pytest.mark.parametrize("name", sorted(CALLS))
def test_the_sentinels_really_are_in_the_clinic_answers(name):
    """Guards the test above: the fake answers do hold personal details for the tool to drop."""
    _, routes = CALLS[name]
    raw = json.dumps(routes, ensure_ascii=False)
    assert any(s in raw for s in SENTINELS), name


def test_the_trace_holds_no_sentinel(tmp_path):
    """What is sent to the LLM (and so written to the trace) is the tool results: no patient data."""
    tracer = Tracer(tmp_path / "trace.jsonl", "privacy")
    calls = [(name, args) for name, (args, _) in sorted(CALLS.items())]
    llm = ScriptedLLM([reply("Checking everything.", calls), reply("Done.")], tracer=tracer)
    routes = {}
    for _, r in CALLS.values():
        routes.update(r)
    contents = []
    run_agent("Check everything", contents, llm, env_for(routes))
    # The scripted LLM doesn't write requests itself; record what a real one would send.
    tracer.request(call=2, attempt=1, model="m", url="u", headers={"x-goog-api-key": "AIzaSECRETKEY"}, body={"contents": contents})
    text = (tmp_path / "trace.jsonl").read_text()
    assert "functionResponse" in text
    leaks = [s for s in SENTINELS if s in text]
    assert not leaks, leaks
    assert "AIzaSECRETKEY" not in text
    assert read_all(tmp_path / "trace.jsonl")[-1]["headers"]["x-goog-api-key"] == "AIza…redacted"
