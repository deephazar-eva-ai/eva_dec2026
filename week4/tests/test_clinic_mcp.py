"""The agent as a client of the clinic app's MCP server: real MCP over HTTP, made-up answers, no LLM."""

import json

import pytest

from clinic_agent.clinic_mcp import ClinicMcp
from clinic_agent.config import clinic_mcp
from clinic_agent.mcp_tools import AgentTools, McpToolbox
from conftest import FakeClinicMcp, FakeEnv, HostProcess

TOKEN = FakeClinicMcp.TOKEN


@pytest.fixture
def desk_box(tmp_path, monkeypatch, kev_url):
    monkeypatch.setenv("DESK_KEV_URL", kev_url)
    m = McpToolbox(data_dir=tmp_path / "data")
    yield m
    m.stop()


@pytest.fixture
def tools(clinic_app, desk_box):
    t = AgentTools(desk_box, lambda request: {"ok": False}, clinic=ClinicMcp(clinic_app.url, TOKEN))
    yield t
    t.clinic.stop()


def test_the_clinic_tools_come_from_the_clinic_app(tools, clinic_app):
    names = [d["name"] for d in tools.declarations()]
    assert len(names) == len(set(names)) == 21 and tools.problem == ""   # 3 calculators, open deadlines, 9 of the patch desk, 8 of the clinic app
    assert {"get_next_actions", "get_backup_status", "list_open_deadlines", "create_task"} <= set(names)
    env = FakeEnv()
    assert tools.run("get_device_inventory", {"only_problems": True}, env) == {"ok": True, "data": clinic_app.answers["get_device_inventory"]}
    assert clinic_app.calls == [("get_device_inventory", {"only_problems": True})] and env.requested == []   # not through the tab


def test_what_comes_first_is_said_apart(tools, clinic_app):
    clinic_app.answers["get_next_actions"] = {"actions": [{"what": "Send the report"}, {"what": "Update the firewall"}]}
    r = tools.run("get_next_actions", {"level": "now"}, None)["data"]
    assert r["comes_first"] == "Send the report" and len(r["actions"]) == 2
    clinic_app.answers["get_next_actions"] = {"actions": []}
    assert tools.run("get_next_actions", {"level": "now"}, None)["data"] == {"actions": []}


def test_open_deadlines_stay_on_the_signed_in_tab(tools):
    env = FakeEnv({"/api/rights-cases?status=open": (200, "[]")})
    assert tools.run("list_open_deadlines", {"kind": "requests"}, env)["ok"] and env.requested


def test_a_tool_the_owner_left_out_is_not_read_through_the_tab(tools, clinic_app):
    clinic_app.tokens[TOKEN] = {"get_backup_status"}
    env = FakeEnv()
    assert "get_vendor_status" not in [d["name"] for d in tools.declarations()]
    r = tools.run("get_vendor_status", {"only_problems": True}, env)
    assert "did not include get_vendor_status" in r["error"] and env.requested == [] and clinic_app.calls == []


def test_a_tool_that_may_change_something_is_never_offered(tools, clinic_app):
    assert "erase_everything" not in [d["name"] for d in tools.declarations()]
    assert "There is no tool" in tools.run("erase_everything", {}, None)["error"] and clinic_app.calls == []


def test_a_cancelled_token(tools, clinic_app):
    assert tools.run("get_backup_status", {}, None)["ok"]
    clinic_app.tokens.clear()   # while the agent is connected
    r = tools.run("get_backup_status", {}, FakeEnv())
    assert "refused the agent's token" in r["error"] and "AI programs" in r["error"] and TOKEN not in r["error"]
    assert len(tools.declarations()) == 13 and "refused the agent's token" in tools.problem and "still work" in tools.problem
    clinic_app.tokens[TOKEN] = {"get_backup_status"}
    assert tools.run("get_backup_status", {}, None)["ok"]


def test_a_clinic_app_that_is_not_running(desk_box):
    t = AgentTools(desk_box, lambda r: {"ok": False}, clinic=ClinicMcp("http://127.0.0.1:9/mcp", TOKEN))
    env = FakeEnv()
    r = t.run("get_device_inventory", {"only_problems": True}, env)
    assert "is not answering" in r["error"] and "check_clinic_software" in r["error"] and env.requested == []
    assert "not answering" in t.run("get_readiness_gaps", {"only_gaps": True}, env)["error"]
    assert len(t.declarations()) == 13 and "is not answering" in t.problem
    assert "is not answering" in t.run("get_next_actions", {"level": "now"}, env)["error"]


def test_an_error_of_the_clinic_app_reaches_the_llm(tools, clinic_app):
    clinic_app.broken = "the clinic app couldn't read the inventory"
    r = tools.run("get_device_inventory", {"only_problems": True}, None)
    assert not r["ok"] and "couldn't read the inventory" in r["error"]


def test_wrong_arguments_are_an_error_not_a_crash(tools):
    assert not tools.run("get_device_inventory", {}, None)["ok"]
    assert "must be an object" in tools.run("get_device_inventory", ["x"], None)["error"]


@pytest.mark.parametrize("clinic_url, used", [("http://127.0.0.1:8790", True), ("http://localhost:8790/", True), ("http://127.0.0.1:8795", False), ("", False),
                                              ("http://192.168.1.5:8790", False)])
def test_the_token_is_only_for_its_own_clinic_app(monkeypatch, clinic_url, used):
    monkeypatch.setenv("CLINIC_MCP_TOKEN", TOKEN)
    assert clinic_mcp(clinic_url) == (("http://127.0.0.1:8790/mcp", TOKEN) if used else None)


@pytest.mark.parametrize("url", ["http://192.168.1.5:8790/mcp", "https://127.0.0.1/mcp", "http://127.0.0.1.evil.example/mcp", "http://a@127.0.0.1:8790/mcp", "nonsense"])
def test_the_token_never_crosses_the_network(monkeypatch, url):
    monkeypatch.setenv("CLINIC_MCP_TOKEN", TOKEN)
    monkeypatch.setenv("CLINIC_MCP_URL", url)
    with pytest.raises(ValueError, match="on this computer"):
        clinic_mcp(url)


def test_without_a_token_nothing_changes():
    assert clinic_mcp("http://127.0.0.1:8790") is None


# ---- Through the real host -------------------------------------------------------------------

def test_the_host_uses_the_token_and_keeps_it_to_itself(host_env, fake_gemini, clinic_app, tmp_path):
    h = HostProcess({**host_env, "CLINIC_MCP_TOKEN": TOKEN, "CLINIC_MCP_URL": clinic_app.url})
    try:
        h.send({"type": "hello", "api_key": "AIzaTEST", "clinic_url": clinic_app.place})
        ready = h.until("ready", 30)[-1]
        assert (ready["tools"], ready["clinic_via"], ready["tool_loading"], ready["problem"]) == (21, "mcp", "search", "")
        fake_gemini.call("search_tools", {"query": "backup"})
        fake_gemini.call("call_tool", {"name": "get_backup_status", "arguments": {}})
        fake_gemini.text("One problem.")
        h.send({"type": "ask", "question": "are we backed up?"})
        msgs = h.until("done", 30)
        steps = [m["step"] for m in msgs if m["type"] == "step"]
        assert [s["name"] for s in steps if s["kind"] == "tool_call"] == ["search_tools", "get_backup_status"]
        assert not [m for m in msgs if m["type"] == "clinic_get"]
        declared = fake_gemini.requests[0]["body"]["tools"][0]["functionDeclarations"]
        assert [d["name"] for d in declared] == ["search_tools", "call_tool"]
        assert TOKEN not in json.dumps([ready, msgs, fake_gemini.requests])
        # The demo clinic at another address: the signed-in tab again, and the token stays home.
        before = len(clinic_app.requests)
        h.send({"type": "hello", "api_key": "AIzaTEST", "clinic_url": "http://127.0.0.1:8795"})
        ready = h.until("ready", 30)[-1]
        assert (ready["tools"], ready["clinic_via"]) == (19, "tab") and len(clinic_app.requests) == before
    finally:
        h.close()
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert TOKEN.encode() not in f.read_bytes(), f
