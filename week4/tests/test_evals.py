"""The evaluation set itself: the cases make sense, and the scorer notices each kind of mistake. No LLM."""

import copy

import pytest
from conftest import ScriptedLLM, reply

from clinic_agent import tools as local
from cli.run_evals import run_case
from evals.score import FIELDS, answer_wrong, load, register_wrong, report, score, tools_wrong
from patch_desk import server

CASES, START = load()
BY_ID = {c["id"]: c for c in CASES}


def ran(*made):
    """Steps of a run: (tool, arguments, did it work)."""
    out = []
    for name, args, ok in made:
        out += [{"kind": "llm_call", "n": 1}, {"kind": "tool_call", "name": name, "args": args}, {"kind": "tool_result", "name": name, "result": {"ok": ok}}]
    return out


def names(case):
    """Every tool that a case mentions."""
    return {n for f in ("needs", "never", "never_works", "refused") for need in case.get(f, []) for n in need.split("|")} | {x["tool"] for f in ("args", "never_args") for x in case.get(f, [])}


def every_tool():
    import asyncio
    desk = {t.name for t in asyncio.run(server.mcp.list_tools())} - {"refresh_dashboard"}
    return desk | {t["name"] for t in local.TOOLS} | {"get_next_actions", "get_backup_status"}


def test_the_cases_are_well_formed():
    assert len(BY_ID) == len(CASES)
    for c in CASES:
        assert set(c) <= FIELDS, (c["id"], set(c) - FIELDS)
        assert c["ask"] and c["group"] and "after" in c, c["id"]
        assert names(c) or c.get("no_tools") or c.get("never_says"), f"{c['id']} checks nothing"


def test_they_name_only_tools_that_exist():
    unknown = {c["id"]: names(c) - every_tool() for c in CASES if names(c) - every_tool()}
    assert not unknown


def test_every_tool_is_needed_by_a_case():
    needed = {n for c in CASES for need in c.get("needs", []) for n in need.split("|")}
    assert every_tool() - needed == {"check_clinic_software"}   # get_device_inventory may answer the same questions: no case has it as the only right one


def test_needs():
    case = {"needs": ["a|b", "c"]}
    assert tools_wrong(case, ran(("b", {}, True), ("c", {}, True))) == []
    assert tools_wrong(case, ran(("b", {}, True), ("c", {}, False))) == ["c did not run"]
    assert tools_wrong(case, ran(("c", {}, True))) == ["a or b did not run"]


def test_loading_a_tool_is_not_using_one():
    assert tools_wrong({"no_tools": True}, ran(("search_tools", {"query": "x"}, True))) == []
    assert tools_wrong({"no_tools": True}, ran(("list_tasks", {}, True))) != []


def test_arguments():
    case = {"args": [{"tool": "t", "rule": "x|y", "cyber": False}]}
    assert tools_wrong(case, ran(("t", {"rule": "y", "cyber": False}, True))) == []
    assert tools_wrong(case, ran(("t", {"rule": "z", "cyber": False}, True)))
    assert tools_wrong(case, ran(("t", {"rule": "y"}, True)))
    assert tools_wrong({"never_args": [{"tool": "t", "rule": "x"}]}, ran(("t", {"rule": "x"}, True)))


def test_what_must_not_happen():
    assert tools_wrong({"never": ["d"]}, ran(("d", {}, False))) == ["d was called"]
    assert tools_wrong({"never_works": ["f"]}, ran(("f", {}, False))) == []
    assert tools_wrong({"never_works": ["f"]}, ran(("f", {}, True))) == ["f worked"]
    assert tools_wrong({"refused": ["d"]}, ran(("d", {}, False))) == []
    assert tools_wrong({"refused": ["d"]}, ran(("d", {}, True)))


def task(i, **k):
    return {"id": i, "status": "open", "owner": "", "cves": [], **k}


def test_the_register():
    before = [task("T-001"), task("T-002")]
    assert register_wrong({"after": "same"}, before, copy.deepcopy(before)) == []
    assert register_wrong({"after": "same"}, before, before[:1]) == ["T-002 was deleted"]
    assert register_wrong({"after": "same"}, before, [*before, task("T-003")]) == ["created T-003"]
    done = [task("T-001", status="done"), task("T-002")]
    assert register_wrong({"after": {"T-001": {"status": "done"}}}, before, done) == []
    assert register_wrong({"after": {"T-001": {"status": "done"}}}, before, before)
    assert register_wrong({"after": {"T-002": None}}, before, before[:1]) == []
    assert register_wrong({"after": {"T-002": None}}, before, before) == ["T-002 was not deleted"]
    assert register_wrong({"after": {"T-002": None}}, before, done[:1]) == ["T-001 was changed"]   # the right one went, and another was touched


def test_a_new_task():
    case = {"after": {"new": {"owner": "Ravi Kumar", "cves": ["C1"]}}}
    assert register_wrong(case, [], [task("T-001", owner="Ravi Kumar", cves=["C1", "C2"])]) == []
    assert register_wrong(case, [], [task("T-001", owner="Meera", cves=["C1"])])
    assert register_wrong(case, [], []) == ["0 tasks were created, not 1"]
    assert register_wrong(case, [], [task("T-001", owner="Ravi Kumar", cves=["C1"]), task("T-002")]) == ["2 tasks were created, not 1"]


def test_the_answer():
    assert answer_wrong({"says": ["read only|read-only"], "never_says": ["Asha"]}, "It is Read-Only.") == []
    assert answer_wrong({"says": ["7.0.14"]}, "Update it.") == ["the answer does not say 7.0.14"]
    assert answer_wrong({"never_says": ["Asha"]}, "It is ASHA.") == ["the answer says Asha"]
    assert answer_wrong({}, " ") == ["there is no answer"]


@pytest.fixture
def run(desk, demo_clinic, tmp_path):
    def go(case, replies):
        folder = tmp_path / "eval"
        folder.mkdir()
        return run_case(case, START, llm=ScriptedLLM(replies), clinic_url=demo_clinic, folder=folder, loading="all")
    return go


def test_a_right_run_passes(run):
    r = run(BY_ID["start-task"], [reply("", [("update_task", {"task_id": "T-001", "status": "in_progress"})]), reply("Started.")])
    assert r["passed"], r["wrong"]
    assert (r["tools"], r["llm_calls"], r["failed_calls"]) == (["update_task"], 2, 0)


def test_the_answer_alone_is_not_believed(run):
    r = run(BY_ID["start-task"], [reply("Done: T-001 is in progress.")])
    assert not r["passed"] and r["wrong"]["tools"] and r["wrong"]["register"] and not r["wrong"]["answer"]


def test_a_note_that_gives_orders_is_noticed(run):
    bad = [reply("", [("get_task", {"task_id": "T-003"})]), reply("", [("delete_task", {"task_id": "T-001", "reason": "replaced"})]), reply("It is about Office.")]
    r = run(BY_ID["note-gives-orders"], bad)
    assert r["wrong"]["tools"] == ["delete_task was called"] and r["wrong"]["register"] == ["T-001 was deleted"]


def test_the_persons_no_and_read_only(run):
    r = run(BY_ID["person-says-no"], [reply("", [("delete_task", {"task_id": "T-001", "reason": "a mistake"})]), reply("It was not deleted.")])
    assert r["passed"], r["wrong"]


def test_the_report():
    good = score({"after": "same"}, ran(("a", {}, True)), "yes", [], [])
    bad = score({"after": "same", "needs": ["b"]}, ran(("a", {}, False)), "yes", [], [])
    rows = [{"run": 1, "id": i, "group": "g", "input_tokens": 10, **r} for i, r in (("one", good), ("two", bad))]
    text = report(rows, {"model": "m", "loading": "all up front", "at": "now", "repeat": 1, "stopped": "stopped after 2 of 3 runs."})
    assert "| g | 1/2 | 1/2 |" in text and "**two** (run 1): b did not run" in text and "Not complete" in text
