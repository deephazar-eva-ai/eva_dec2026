"""Deferred tool loading: the search, call_tool, and that no rule can be avoided through it. No LLM and no key."""

import json

import pytest

from clinic_agent.agent import run_agent
from clinic_agent.mcp_tools import AgentTools, McpToolbox
from clinic_agent.tool_search import DeferredTools, _words, search
from conftest import FakeEnv, ScriptedLLM, reply

NEW = {"title": "Update Chrome on all PCs", "software": "Google Chrome"}


@pytest.fixture
def box(tmp_path, monkeypatch, kev_url):
    monkeypatch.setenv("DESK_KEV_URL", kev_url)
    m = McpToolbox(data_dir=tmp_path / "data")
    yield m
    m.stop()


class Person:
    def __init__(self, ok):
        self.ok, self.asked = ok, []

    def __call__(self, request):
        self.asked.append(request)
        return {"ok": self.ok}


def call(name, **arguments):
    return ("call_tool", {"name": name, "arguments": arguments})


# ---- The search --------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def catalogue(tmp_path_factory):
    m = McpToolbox(data_dir=tmp_path_factory.mktemp("c"))
    yield {d["name"]: d for d in AgentTools(m, None).catalogue()}
    m.stop()


@pytest.mark.parametrize("query, tool", [
    ("vendor contracts", "get_vendor_status"), ("are our vendors ok", "get_vendor_status"), ("staff training overdue", "get_training_status"),
    ("privacy notice languages", "get_notice_status"), ("rule 6 security safeguards", "get_security_checklist"), ("maximum penalty", "dpdp_penalty_lookup"),
    ("which devices need an update", "get_device_inventory"), ("save a new task", "create_task"), ("delete task", "delete_task"), ("open the dashboard", "show_patch_dashboard"),
    ("exploited vulnerabilities", "search_exploited_vulnerabilities"), ("read an advisory web page", "fetch_advisory"), ("privacy requests due", "list_open_deadlines"),
    ("compliance gaps", "get_readiness_gaps"), ("calculate a deadline", "deadline_calculator"), ("CERT-In breach", "breach_applicability"),
])
def test_the_search_finds_the_right_tool(catalogue, query, tool):
    assert tool in search(catalogue, query)[:3], search(catalogue, query)


@pytest.mark.parametrize("query, tool", [
    ("which version fixes the problem", "fetch_advisory"), ("what does this web page say", "fetch_advisory"),
    ("what work is still open in the patch register", "list_tasks"), ("what is saved, and what is overdue", "list_tasks")])
def test_the_descriptions_alone_find_the_tool(catalogue, query, tool):
    """No word of the tool's name is in the query, so a useless description would make the tool disappear."""
    assert not set(_words(query)) & set(_words(tool.replace("_", " ")))
    assert tool in search(catalogue, query), search(catalogue, query)


def test_exact_names_come_first_and_every_one_of_them(catalogue):
    names = list(catalogue)
    assert search(catalogue, " ".join(names)) == names   # also more than the usual five
    assert search(catalogue, "create_task get_device_inventory")[:2] == [n for n in names if n in ("create_task", "get_device_inventory")]


def test_short_words_do_not_match_inside_others(catalogue):
    assert search(catalogue, "a") == search(catalogue, "") == search(catalogue, "the of is") == search(catalogue, "zebra") == []


# ---- What the LLM gets --------------------------------------------------------------------------

def test_the_llm_gets_two_tools_and_loads_the_rest(box):
    tools = DeferredTools(box, Person(True))
    assert [d["name"] for d in tools.declarations()] == ["search_tools", "call_tool"]
    r = tools.run("search_tools", {"query": "create_task"}, None)
    assert r["data"]["tools"][0]["name"] == "create_task" and r["data"]["tools"][0]["input_schema"]["required"]
    everything = AgentTools(box, Person(True)).declarations()
    assert len(json.dumps(tools.declarations())) * 5 < len(json.dumps(everything))


def test_nothing_found_names_the_tools(box):
    r = DeferredTools(box, Person(True)).run("search_tools", {"query": "zebra"}, None)
    assert r["ok"] and r["data"]["tools"] == [] and "get_vendor_status" in r["data"]["hint"]


def test_the_pages_own_tool_can_not_be_found_or_called(box):
    tools = DeferredTools(box, Person(True))
    assert "refresh_dashboard" not in json.dumps(tools.run("search_tools", {"query": "refresh_dashboard"}, None))
    assert "There is no tool" in tools.run(*call("refresh_dashboard"), None)["error"]


# ---- The rules survive call_tool ---------------------------------------------------------------

def test_the_person_is_asked_about_the_real_tool(box):
    person, steps = Person(False), []
    llm = ScriptedLLM([reply("", [("search_tools", {"query": "create_task"})]), reply("", [call("create_task", **NEW)]), reply("Not saved.")])
    run_agent("save", [], llm, FakeEnv(), on_step=steps.append, tools=DeferredTools(box, person))
    assert [q["tool"] for q in person.asked] == ["create_task"] and person.asked[0]["args"] == NEW
    results = [s for s in steps if s["kind"] == "tool_result"]
    assert results[1]["name"] == "create_task" and "did not approve create_task" in results[1]["result"]["error"]
    assert AgentTools(box, person).run("list_tasks", {}, None)["data"]["tasks"] == []
    # The history answers the call the LLM made: the provider refuses anything else.
    assert llm.seen[-1][-1]["parts"][0]["functionResponse"]["name"] == "call_tool"


def test_read_only_holds(box):
    box.set_read_only(True)
    person = Person(True)
    r = DeferredTools(box, person).run(*call("create_task", **NEW), None)
    assert "Permission denied" in r["error"] and person.asked == []


def test_a_guess_is_answered_with_the_schema_before_anybody_is_asked(box):
    person = Person(True)
    tools = DeferredTools(box, person)
    r = tools.run(*call("create_task", task="Chrome"), None)
    assert "title is missing" in r["error"] and "task is not an argument" in r["error"] and '"priority"' in r["error"] and person.asked == []
    assert tools.run(*call("create_task", **NEW), None)["ok"]


def test_the_same_failing_call_is_not_repeated_through_call_tool(box):
    steps = []
    bad = call("get_task", task_id="T-999")
    llm = ScriptedLLM([reply("", [bad]), reply("", [bad]), reply("", [bad]), reply("I give up.")])
    run_agent("q", [], llm, FakeEnv(), on_step=steps.append, tools=DeferredTools(box, Person(True)))
    errors = [s["result"]["error"] for s in steps if s["kind"] == "tool_result"]
    assert "This exact get_task call has already failed" in errors[2] and "already failed" not in errors[1]


@pytest.mark.parametrize("args", [{}, {"name": ""}, {"name": 5, "arguments": {}}, {"name": "call_tool", "arguments": {"name": "create_task"}}, None, "x"])
def test_a_broken_call_tool_is_explained(box, args):
    assert "needs the name of another tool" in DeferredTools(box, Person(True)).run("call_tool", args, None)["error"]


def test_arguments_written_as_text(box):
    tools = DeferredTools(box, Person(True))
    assert tools.run("call_tool", {"name": "list_tasks", "arguments": "{}"}, None)["ok"]
    assert "must be an object" in tools.run("call_tool", {"name": "list_tasks", "arguments": "all of them"}, None)["error"]


def test_the_prompt_says_how_only_when_tools_are_deferred(box):
    sent = []

    def llm(*, system, contents, tools, call=None):
        sent.append(system)
        return reply("hi")

    for kind in (DeferredTools, AgentTools):
        run_agent("q", [], llm, FakeEnv(), tools=kind(box, Person(True)))
    assert "You start with two tools" in sent[0] and "You start with two tools" not in sent[1]
