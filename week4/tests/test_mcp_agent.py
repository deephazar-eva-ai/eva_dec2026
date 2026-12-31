"""The agent as a client of the MCP server: the real server in its own process, a scripted LLM, and approvals in code."""

import json
import os
import signal
import subprocess
import time

import pytest

from clinic_agent.agent import run_agent
from clinic_agent.llm import GeminiLLM, gemini_declaration, openai_function
from clinic_agent.mcp_tools import AgentTools, McpToolbox, ServerDown, Stopped
from conftest import FakeEnv, ScriptedLLM, reply

NEW = {"title": "Update Chrome on all PCs", "software": "Google Chrome"}


class Person:
    """Answers approvals, and remembers what was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, request):
        self.asked.append(request)
        a = self.answers.pop(0)
        if isinstance(a, BaseException):
            raise a
        return a if isinstance(a, dict) else {"ok": a}


@pytest.fixture
def box(tmp_path, monkeypatch, kev_url):
    monkeypatch.setenv("DESK_KEV_URL", kev_url)
    m = McpToolbox(data_dir=tmp_path / "data")
    yield m
    m.stop()


def saved(box) -> list:
    r = AgentTools(box, Person()).run("list_tasks", {}, None)
    return r["data"]["tasks"]


def test_one_question_uses_the_internet_the_file_and_the_page(box):
    pages, steps = [], []
    person = Person(True)
    llm = ScriptedLLM([
        reply("Checking.", [("check_clinic_software", {})]),
        reply("Saving.", [("create_task", {**NEW, "cve_ids": ["CVE-2026-2222"]})]),
        reply("Showing.", [("show_patch_dashboard", {})]),
        reply("One task is on the dashboard."),
    ])
    tools = AgentTools(box, person, lambda *a: pages.append(a))
    r = run_agent("Check, save, show.", [], llm, FakeEnv(), on_step=steps.append, tools=tools)
    results = [s["result"] for s in steps if s["kind"] == "tool_result"]
    assert all(x["ok"] for x in results) and r["llm_calls"] == 4
    assert results[2]["data"]["tasks"] == 1 and "view" not in json.dumps(llm.seen[-1])   # the LLM gets the summary, not the page
    assert pages[0][2].structured_content["state"]["d"]["tasks"][0]["title"] == NEW["title"]
    assert [q["tool"] for q in person.asked] == ["create_task"]   # reading and showing need no approval


def test_declining_changes_nothing_and_the_llm_hears_why(box):
    r = AgentTools(box, Person({"ok": False, "reason": "Ravi does it"})).run("create_task", NEW, None)
    assert not r["ok"] and "Nothing was changed" in r["error"] and "Ravi does it" in r["error"] and "Do not call it again" in r["error"]
    assert saved(box) == []


def test_the_person_sees_which_task_in_the_registers_own_words(box):
    AgentTools(box, Person(True)).run("create_task", NEW, None)
    person = Person(False)
    AgentTools(box, person).run("delete_task", {"task_id": "T-1", "reason": "Just the printer note, nothing important"}, None)
    assert person.asked[0]["about"].startswith("T-001: Update Chrome on all PCs") and person.asked[0]["destructive"]
    assert len(saved(box)) == 1


def test_a_wrong_id_is_an_error_before_anybody_is_asked(box):
    person = Person()
    r = AgentTools(box, person).run("delete_task", {"task_id": "T-999", "reason": "old one"}, None)
    assert "Call list_tasks" in r["error"] and person.asked == []


def test_allow_all_covers_new_tasks_in_this_answer_only(box):
    person = Person({"ok": True, "all": True}, {"ok": False}, {"ok": False})
    tools = AgentTools(box, person)
    tools.run("create_task", NEW, None)
    assert tools.run("create_task", {"title": "Update Windows", "software": "Windows"}, None)["ok"] and len(person.asked) == 1
    assert not tools.run("delete_task", {"task_id": "T-001", "reason": "finished"}, None)["ok"]   # never for a delete
    tools.new_question("and Acrobat?")
    assert not tools.run("create_task", {"title": "Update Acrobat", "software": "Acrobat"}, None)["ok"]


def test_the_approval_is_for_the_task_as_it_was_shown(box):
    AgentTools(box, Person(True)).run("create_task", NEW, None)

    def slow_person(request):
        box.call("update_task", {"task_id": "T-001", "owner": "Meena"})   # meanwhile, on the dashboard
        return {"ok": True}

    r = AgentTools(box, slow_person).run("update_task", {"task_id": "T-001", "status": "done"}, None)
    assert not r["ok"] and "changed by somebody else" in r["error"]


def test_a_delete_is_for_the_task_as_it_was_shown_too(box):
    AgentTools(box, Person(True)).run("create_task", NEW, None)

    def slow_person(request):
        box.call("update_task", {"task_id": "T-001", "title": "Something important now"})
        return {"ok": True}

    r = AgentTools(box, slow_person).run("delete_task", {"task_id": "T-001", "reason": "not needed"}, None)
    assert not r["ok"] and "changed by somebody else" in r["error"] and len(saved(box)) == 1


def test_read_only_the_server_refuses_and_nobody_is_asked(box):
    box.set_read_only(True)
    person = Person()
    r = AgentTools(box, person).run("create_task", NEW, None)
    assert "Permission denied" in r["error"] and person.asked == []
    assert AgentTools(box, person).run("list_tasks", {}, None)["ok"]
    box.set_read_only(False)
    assert AgentTools(box, Person(True)).run("create_task", NEW, None)["ok"]


def test_stopping_while_an_approval_waits(box):
    contents = []
    r = run_agent("q", contents, ScriptedLLM([reply("", [("create_task", NEW)])]), FakeEnv(), tools=AgentTools(box, Person(Stopped())), stopped=lambda: len(contents) > 2)
    assert r["answer"].startswith("Stopped by you") and saved(box) == []


def kill_server():
    for pid in subprocess.run(["pgrep", "-P", str(os.getpid())], capture_output=True, text=True).stdout.split():
        try:
            if b"patch_desk.server" in open(f"/proc/{pid}/cmdline", "rb").read():
                os.kill(int(pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
    time.sleep(0.2)


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="needs /proc")
def test_a_server_that_crashed(box):
    tools = AgentTools(box, Person(True, True))
    tools.declarations()
    kill_server()
    assert tools.run("list_tasks", {}, None)["ok"]   # a read: a new server, and once more
    kill_server()
    r = tools.run("create_task", NEW, None)          # a change: never repeated blindly
    assert not r["ok"] and "may or may not have been made" in r["error"]
    assert tools.run("create_task", NEW, None)["ok"]


def test_a_server_that_can_not_start_leaves_the_clinic_tools(tmp_path):
    tools = AgentTools(McpToolbox(module="patch_desk.nothing", data_dir=tmp_path), Person())
    assert len(tools.declarations()) == 10 and "did not start" in tools.problem
    assert "did not start" in tools.run("list_tasks", {}, None)["error"]


def test_a_slow_server_is_given_up(tmp_path):
    m = McpToolbox(data_dir=tmp_path / "d", env={"DESK_KEV_URL": "http://10.255.255.1/"}, timeout=1)
    started = time.monotonic()
    r = AgentTools(m, Person()).run("check_clinic_software", {}, None)
    assert "took too long" in r["error"] and time.monotonic() - started < 15
    m.stop()


def test_the_pages_own_tool_is_hidden_from_the_llm(box):
    tools = AgentTools(box, Person())
    names = [d["name"] for d in tools.declarations()]
    assert len(names) == 19 and "refresh_dashboard" not in names
    assert "There is no tool" in tools.run("refresh_dashboard", {}, None)["error"]
    with pytest.raises(ServerDown):
        box.call("no_such_tool")


def test_the_server_never_gets_the_llm_key(box, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSECRET")
    assert "AIzaSECRET" not in str(box._parameters())


def test_the_schemas_reach_both_providers_whole(box):
    d = next(x for x in AgentTools(box, Person()).declarations() if x["name"] == "create_task")
    assert gemini_declaration(d)["parametersJsonSchema"]["properties"]["priority"]["anyOf"][0]["enum"] == ["critical", "high", "medium", "low"]
    assert openai_function(d)["parameters"] is d["input_schema"]
    sent = []
    llm = GeminiLLM("k", post=lambda url, headers, body: sent.append(json.loads(body)) or (200, b'{"candidates": [{"content": {"parts": [{"text": "hi"}]}}]}'))
    llm(system="s", contents=[], tools=[d])
    assert "input_schema" not in json.dumps(sent[0])


# ---- Prompts for the person, rules for the program ---------------------------------------------------

def test_the_llm_is_always_told_the_rules(box):
    tools = AgentTools(box, Person())
    assert any("critical 2, high 7, medium 30, low 90" in n for n in tools.notes())   # also before anything else has started the server
    assert "policy://" not in json.dumps(tools.declarations()) and "weekly_patch_review" not in json.dumps(tools.declarations())   # not the LLM's to pick


def test_a_server_without_prompts_and_rules_still_works(tmp_path):
    (tmp_path / "small_server.py").write_text("from fastmcp import FastMCP\nm = FastMCP('s')\n@m.tool\ndef hi() -> str:\n    'Says hi.'\n    return 'hi'\nm.run(show_banner=False)\n")
    m = McpToolbox(module="small_server", env={"PYTHONPATH": str(tmp_path)})
    try:
        tools = AgentTools(m, Person())
        assert tools.notes() == [] and m.prompts == {} and "hi" in m.tools and tools.problem == ""
        with pytest.raises(ValueError, match="no longer"):
            m.prompt("weekly_patch_review", {})
    finally:
        m.stop()


def test_a_server_that_can_not_start_has_no_rules(tmp_path):
    assert AgentTools(McpToolbox(module="patch_desk.nothing", data_dir=tmp_path), Person()).notes() == []


def test_every_due_date_comes_with_its_weekday(box):
    tools = AgentTools(box, Person(True))
    tools.run("create_task", {**NEW, "due_date": "2028-02-29"}, None)
    for r in (tools.run("get_task", {"task_id": "T-001"}, None)["data"], tools.run("list_tasks", {}, None)["data"]["tasks"][0]):
        assert (r["due_date"], r["due_date_text"]) == ("2028-02-29", "Tue 29 Feb 2028")
