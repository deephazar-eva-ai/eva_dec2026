"""run_tool never raises: every problem goes back to the LLM as an error result."""

from clinic_agent.tools import ToolError, run_tool
from conftest import FakeEnv


def test_an_unknown_tool_lists_the_real_ones():
    r = run_tool("send_email", {}, FakeEnv())
    assert r["ok"] is False
    assert 'no tool called "send_email"' in r["error"]
    for name in ("deadline_calculator", "get_vendor_status", "dpdp_penalty_lookup"):
        assert name in r["error"]


def test_an_unexpected_exception_becomes_an_error_result():
    def boom(path):
        raise RuntimeError("boom")

    r = run_tool("get_readiness_gaps", {"only_gaps": False}, FakeEnv(clinic_get=boom))
    assert r == {"ok": False, "error": "The tool failed unexpectedly (boom). Tell the user; don't guess the answer."}


def test_a_tool_error_passes_through_as_it_is():
    def closed(path):
        raise ToolError("Exactly this message.")

    assert run_tool("get_vendor_status", {"only_problems": True}, FakeEnv(clinic_get=closed)) == {"ok": False, "error": "Exactly this message."}


def test_missing_arguments_are_treated_as_empty():
    assert run_tool("dpdp_penalty_lookup", None, FakeEnv())["ok"] is False
