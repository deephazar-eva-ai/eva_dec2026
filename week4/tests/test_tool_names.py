"""The same tool name on two servers: no tool is hidden, and a call reaches the one that was meant. Real MCP, no LLM."""

import pytest

from clinic_agent import tools as local
from clinic_agent.clinic_mcp import ClinicMcp
from clinic_agent.mcp_tools import TAB_ONLY, AgentTools, McpToolbox
from clinic_agent.tool_search import DeferredTools
from conftest import FakeClinicMcp, FakeEnv

READS = {"readOnlyHint": True}


def offer(clinic_app, *names):
    """The clinic app gets these tools as well."""
    def add(name):
        def tool() -> dict:
            clinic_app.calls.append((name, {}))
            return {"from": "the clinic app"}
        clinic_app.mcp.tool(name=name, description=f"The clinic app's {name}.", annotations=READS)(tool)
        clinic_app.tokens[FakeClinicMcp.TOKEN].add(name)

    for name in names:
        add(name)


@pytest.fixture
def make(clinic_app, tmp_path, monkeypatch, kev_url):
    monkeypatch.setenv("DESK_KEV_URL", kev_url)
    made = []

    def start(kind=AgentTools):
        t = kind(McpToolbox(data_dir=tmp_path / "data"), lambda request: t.asked.append(request) or {"ok": True}, clinic=ClinicMcp(clinic_app.url, FakeClinicMcp.TOKEN))
        t.asked = []
        made.append(t)
        return t

    yield start
    for t in made:
        t.clinic.stop()
        t.mcp.stop()


def names(tools) -> list[str]:
    return [d["name"] for d in tools.catalogue()]


def test_no_names_clash_today(make):
    """If this fails, a new tool has the name of another one: both work, but give the new one its own name."""
    found = names(make())
    assert len(found) == len(set(found)) and not [n for n in found if "__" in n]


def test_both_tools_can_be_called(make, clinic_app):
    offer(clinic_app, "list_tasks", "create_task")
    t = make()
    found = {d["name"]: d["description"] for d in t.catalogue()}
    assert {"list_tasks", "clinic_app__list_tasks", "create_task", "clinic_app__create_task"} <= set(found)
    assert found["clinic_app__list_tasks"].startswith("This is the clinic app's own list_tasks")
    assert t.run("list_tasks", {}, None)["data"]["tasks_in_register"] == 0 and clinic_app.calls == []
    assert t.run("clinic_app__list_tasks", {}, None)["data"] == {"from": "the clinic app"} and clinic_app.calls == [("list_tasks", {})]
    # The approval belongs to the tool that changes something, and the clinic app's namesake never gets its arguments.
    assert t.run("create_task", {"title": "Update Chrome", "software": "Chrome"}, None)["ok"]
    assert [a["tool"] for a in t.asked] == ["create_task"] and len(clinic_app.calls) == 1


@pytest.mark.parametrize("name", ["search_tools", "call_tool", "list_open_deadlines"])
def test_a_name_that_this_program_uses_itself(make, clinic_app, name):
    offer(clinic_app, name)
    t = make(DeferredTools)
    t.declarations()
    assert names(t).count(f"clinic_app__{name}") == 1 and names(t).count(name) == (name == "list_open_deadlines")
    assert t.run("call_tool", {"name": f"clinic_app__{name}", "arguments": {}}, FakeEnv())["data"] == {"from": "the clinic app"}


def test_a_tool_that_only_the_dashboard_uses_hides_nothing(make, clinic_app):
    """The LLM never sees the patch desk's refresh_dashboard, so the clinic app's tool may keep that name. It was offered before, but every call failed."""
    offer(clinic_app, "refresh_dashboard")
    t = make()
    assert "refresh_dashboard" in names(t) and t.run("refresh_dashboard", {}, None)["data"] == {"from": "the clinic app"}


def test_a_new_name_does_not_hide_a_third_tool(make, clinic_app):
    offer(clinic_app, "list_tasks", "clinic_app__list_tasks")
    t = make()
    assert {"list_tasks", "clinic_app__list_tasks", "clinic_app__list_tasks_"} <= set(names(t)) and len(names(t)) == len(set(names(t)))
    t.run("clinic_app__list_tasks_", {}, None)
    t.run("clinic_app__list_tasks", {}, None)
    assert [c[0] for c in clinic_app.calls] == ["list_tasks", "clinic_app__list_tasks"]


def test_the_clinic_apps_known_tools_keep_their_names(make, clinic_app):
    """The agent's own rules look for get_device_inventory, so another server must not be able to answer in its place."""
    t = make()
    t.mcp.start()
    t.mcp.tools["get_device_inventory"] = t.mcp.tools["list_tasks"]
    assert {"get_device_inventory", "patch_desk__get_device_inventory"} <= set(names(t))
    assert t.run("get_device_inventory", {"only_problems": True}, None)["data"] == clinic_app.answers["get_device_inventory"]


def test_names_stay_the_same_while_a_server_is_down(make, clinic_app):
    offer(clinic_app, "list_tasks")
    t = make()
    names(t)
    clinic_app.tokens.clear()
    assert "refused the agent's token" in t.run("clinic_app__list_tasks", {}, None)["error"]   # the agent notices it here
    assert "clinic_app__list_tasks" not in names(t) and "list_tasks" in names(t)
    assert t.run("list_tasks", {}, None)["data"]["tasks_in_register"] == 0


def test_this_programs_own_tools_do_not_clash_with_the_patch_desk(make):
    t = make()
    t.mcp.start()
    assert not {x["name"] for x in local.TOOLS} & set(t.mcp.tools) and TAB_ONLY <= local.CLINIC_TOOLS
