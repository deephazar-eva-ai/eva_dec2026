"""The dashboard's Clinic tab: the demo clinic's MCP server, what the agent makes of its answers, and the tab in a real Chrome."""

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import jsonschema
import pytest

from chrome import CHROME, Chrome
from clinic_agent.clinic_mcp import ClinicMcp
from clinic_agent.clinic_view import ClinicView, _updates
from clinic_agent.config import why_not_connected
from clinic_agent.host import Host
from clinic_agent.mcp_tools import McpToolbox
from clinic_agent.rules import IST
from clinic_agent.ui_host import UiHost
from conftest import FakeEnv
from demo_clinic.mcp import DEMO_TOKEN, OFFERED, RESULTS, _training

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=IST)


class Answers:
    """Stands in for ClinicMcp."""

    def __init__(self, **answers):
        self.answers, self.tools, self.asked = answers, dict.fromkeys(answers), []

    def for_model(self):
        return list(self.tools)

    def ask(self, name, args):
        self.asked.append(name)
        a = self.answers.get(name, "not here")
        return {"ok": True, "data": a} if isinstance(a, dict) else {"ok": False, "error": a}


def view(source, tasks=()):
    d = {"tasks": list(tasks)}
    ClinicView(lambda: source, now=lambda: NOW).fill(d)
    return d["clinic"]


def device(tag, version, to="7.0.14", who="Ravi", state="affected", cves=("CVE-2024-21762",), ransomware=True):
    return {"device": tag, "looked_after_by": who, "software": [{"name": "FortiOS", "version": version, "update_to_at_least": to, state: {"count": 1, "cves": list(cves), "used_for_ransomware": ransomware}}]}


ACTIONS = {"counts": {"now": 1, "this_week": 0, "this_month": 1}, "could_not_be_checked": ["Training"], "actions": [
    {"level": "now", "what": "Make a backup: the last is 9 days old", "why": "Because", "steps": ["One", "Two"], "due": "2026-12-31T18:30:00+05:30", "page_in_the_clinic_app": "Governance, Backups"},
    {"level": "something new", "what": "Old thing", "why": "", "steps": [], "due": "2026-12-20T10:00:00+05:30", "overdue": True, "page_in_the_clinic_app": "Vendors"}]}


# ---- What the agent makes of the answers ------------------------------------------------------------

REAL, DEMO = "http://127.0.0.1:8790", "http://127.0.0.1:8795"


@pytest.mark.parametrize("settings, says", [
    ({}, ["has no token", "Governance, AI programs", "CLINIC_MCP_TOKEN", "CLINIC_MCP_URL"]),
    ({"CLINIC_MCP_TOKEN": "cmt_SECRET", "CLINIC_MCP_URL": DEMO + "/mcp"}, [f"token is for the clinic app at {DEMO}", f"Settings is {REAL}", f"change the address in Settings to {DEMO}"]),
    ({"CLINIC_MCP_TOKEN": "cmt_SECRET", "CLINIC_MCP_URL": "http://192.168.1.5:8790/mcp"}, ["must be an http address on this computer"]),
    ({"CLINIC_MCP_TOKEN": "cmt_SECRET"}, ["has not read it yet", "open it again"]),   # added while the panel was open; without an address it is for 8790
])
def test_without_a_connection_the_tab_says_what_to_change(monkeypatch, tmp_path, settings, says):
    """Through the real host, so the address is the one from the panel's Settings, and the reason is the one of this moment."""
    env = tmp_path / "test.env"
    monkeypatch.setenv("CLINIC_AGENT_ENV_FILE", str(env))
    for name in ("CLINIC_MCP_TOKEN", "CLINIC_MCP_URL"):
        monkeypatch.delenv(name, raising=False)
    host = Host(None, trace_path=tmp_path / "trace.jsonl", logs_dir=tmp_path, mcp=McpToolbox(data_dir=tmp_path))
    host.settings = {"clinic_url": REAL}
    env.write_text("".join(f"{k}={v}\n" for k, v in settings.items()))
    d = {"tasks": []}
    host.ui.fill(d)
    assert d["clinic"]["connected"] is False and all(x in d["clinic"]["problem"] for x in says), d["clinic"]["problem"]
    assert "SECRET" not in d["clinic"]["problem"]


@pytest.mark.parametrize("address, shown", [("http://user:pass@127.0.0.1:8790", "not one on this computer"), ("", "not one on this computer"), ("http://[::1]:8790/x?<b>", "http://[::1]:8790.")])
def test_only_the_address_itself_gets_onto_the_page(monkeypatch, tmp_path, address, shown):
    monkeypatch.setenv("CLINIC_AGENT_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.setenv("CLINIC_MCP_TOKEN", "cmt_SECRET")
    monkeypatch.setenv("CLINIC_MCP_URL", DEMO + "/mcp")
    text = why_not_connected(address)
    assert shown in text and not any(x in text for x in ("pass", "<b>", "SECRET"))


def test_actions_become_tasks_that_the_register_accepts():
    a = view(Answers(get_next_actions=ACTIONS, get_device_inventory={}, get_backup_status={}))["actions"]
    assert a[0]["new_task"]["due_date"] == "2026-12-31" and "today at 18:30 IST" in a[0]["due_text"]
    assert a[1]["new_task"]["due_date"] is None and "11 days ago" in a[1]["due_text"] and a[1]["level"] == "this_month"   # a past date would be refused


def test_one_line_per_program_with_every_device():
    rows = _updates({"devices": [device("FW-01", "7.0.13"), device("FW-02", "7.0.12", who="Meena"), device("FW-03", "7.4.1", to="7.4.11")]})
    assert [(r["where"], r["owner"]) for r in rows] == [("FW-01, FW-02", "Nobody"), ("FW-03", "Ravi")]   # two people: nobody is chosen for them
    assert rows[0]["new_task"]["title"] == "Update FortiOS on FW-01, FW-02 to 7.0.14 or later" and rows[0]["new_task"]["priority"] == "critical"


def test_long_answers_still_fit_a_task():
    rows = _updates({"devices": [device(f"PC-{i:03d}", f"1.{i}", cves=[f"CVE-2026-{1000 + i}"]) for i in range(60)]})
    assert len(rows) == 1 and len(rows[0]["new_task"]["title"]) <= 120 and len(rows[0]["new_task"]["cve_ids"]) == 20 and "and 56 more" in rows[0]["where"]


def test_what_already_has_a_task():
    source = Answers(get_next_actions=ACTIONS, get_device_inventory={"devices": [device("FW-01", "7.0.13")]}, get_backup_status={})
    tasks = [{"id": "T-001", "status": "open", "software": "governance, backups", "title": "Make a backup: the last is 8 days old", "cve_text": "None"},
             {"id": "T-002", "status": "open", "software": "FortiOS", "title": "Another title", "cve_text": "CVE-2024-21762, CVE-2024-1"}]
    v = view(source, tasks)
    assert (v["actions"][0]["task"], v["actions"][1]["task"], v["updates"][0]["task"]) == ("T-001", "", "T-002")
    v = view(source, [{**t, "status": "done"} for t in tasks])
    assert v["actions"][0]["task"] == v["updates"][0]["task"] == ""   # the work came back


def test_the_same_update_in_both_lists_is_one_task():
    actions = {"actions": [{"level": "now", "what": w, "why": "", "steps": [], "page_in_the_clinic_app": "Governance, Devices"} for w in ("Update FortiOS on FW-01", "Update FortiOS on FW-011")]}
    v = view(Answers(get_next_actions=actions, get_device_inventory={"devices": [device("FW-01", "7.0.13")]}, get_backup_status={}),
             [{"id": "T-009", "status": "open", "software": "FortiOS", "title": "x", "cve_text": "CVE-2024-21762"}])
    assert v["actions"][0]["new_task"]["cve_ids"] == ["CVE-2024-21762"] and [a["task"] for a in v["actions"]] == ["T-009", ""]


def test_a_tool_the_owner_left_out_is_said_and_the_rest_is_shown():
    v = view(Answers(get_next_actions=ACTIONS))
    assert len(v["actions"]) == 2 and v["problem"] == "" and any("get_backup_status is not included" in n for n in v["notes"]) and any("Training" in n for n in v["notes"])


def test_a_dead_clinic_app_is_asked_once_and_not_by_every_click():
    source = Answers(get_next_actions="The clinic app is not answering. Tell the user, and don't guess.")
    fill = ClinicView(lambda: source, now=lambda: NOW).fill
    for _ in range(5):
        d = {"tasks": []}
        fill(d)
    assert source.asked == ["get_next_actions"] and d["clinic"]["problem"] == "The clinic app is not answering."


@pytest.mark.parametrize("bad", [{}, {"actions": None}, {"actions": [{}]}, {"actions": ["x"]}, {"actions": [], "counts": 5}])
def test_an_answer_of_another_shape_is_a_problem_not_a_crash(bad):
    v = view(Answers(get_next_actions=bad, get_device_inventory={"devices": [5]}, get_backup_status={"problems": 5}))
    assert "was not understood" in v["problem"]


# ---- The demo clinic's MCP server ----------------------------------------------------------------------

def post(url, body, token=DEMO_TOKEN):
    req = urllib.request.Request(url + "/mcp", data=body if isinstance(body, bytes) else json.dumps(body).encode(), headers={"authorization": f"Bearer {token}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_the_demo_clinic_speaks_mcp_and_says_no_names_of_patients_or_phones(demo_clinic):
    c = ClinicMcp(demo_clinic + "/mcp", DEMO_TOKEN)
    c.start()
    assert set(c.for_model()) == set(OFFERED) and len(OFFERED) == 8
    args = {"get_next_actions": {"level": "all"}, "get_backup_status": {}, "get_security_checklist": {"only_open": False}, "get_readiness_gaps": {"only_gaps": False}, "get_training_status": {"only_overdue": False}}
    said = {n: c.ask(n, args.get(n, {"only_problems": False})) for n in OFFERED}
    assert all(r["ok"] for r in said.values()), said
    everything = json.dumps(said)
    for private in ("Demo-Patil", "SN-DEMO", "Dr Rao's own iPhone", "INC-2026", "Priya Nair", "+91"):
        assert private not in everything
    assert not c.ask("get_next_actions", {"level": "yesterday"})["ok"]
    c.stop()


def test_the_demo_clinics_mcp_refuses_what_it_should(demo_clinic):
    assert post(demo_clinic, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, "wrong")[0] == 401
    for nonsense in (b"", b"{", b"[]", b"5", b'{"method": 1, "id": 1, "params": 3}', b"[" * 5000):
        assert post(demo_clinic, nonsense)[0] == 400
    assert "error" in post(demo_clinic, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_open_deadlines"}})[1]


ARGUMENTS = {"get_next_actions": [{"level": x} for x in ("now", "this_week", "all")], "get_backup_status": [{}], "get_security_checklist": [{"only_open": x} for x in (True, False)],
             "get_readiness_gaps": [{"only_gaps": x} for x in (True, False)], "get_training_status": [{"only_overdue": x} for x in (True, False)],
             **{n: [{"only_problems": x} for x in (True, False)] for n in ("get_device_inventory", "get_vendor_status", "get_notice_status")}}


@pytest.mark.parametrize("name", sorted(OFFERED))
def test_the_demo_clinic_answers_as_the_real_clinic_app_promises(demo_clinic, name):
    """demo_clinic/output_schemas.json is a copy of the clinic app's. A demo that answers in another shape would hide faults that a real clinic has."""
    listed = post(demo_clinic, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]["result"]["tools"]
    schema = next(t for t in listed if t["name"] == name)["outputSchema"]
    assert schema["additionalProperties"] is False and set(RESULTS) == set(OFFERED)
    for args in ARGUMENTS[name]:
        r = post(demo_clinic, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})[1]["result"]
        assert not r["isError"] and json.loads(r["content"][0]["text"]) == r["structuredContent"]
        jsonschema.validate(r["structuredContent"], schema)


def test_the_real_clinic_apps_example_answers_fit_too():
    """The copies of its schemas and of its example answers must be from the same version."""
    fixtures = Path(__file__).parent / "fixtures"
    devices, rest = (json.loads((fixtures / f"{x}.json").read_text()) for x in ("device_inventory", "governance"))
    for name, answer in [("get_device_inventory", devices["answer_with_names"]), ("get_device_inventory", devices["answer_without_names"]), ("get_security_checklist", rest["security_answer"]),
                         ("get_readiness_gaps", rest["readiness_answer_with_names"]), ("get_readiness_gaps", rest["readiness_answer_without_names"]),
                         ("get_vendor_status", rest["vendors_answer_with_names"]), ("get_notice_status", rest["notice_answer"]), ("get_training_status", rest["training_answer"])]:
        jsonschema.validate(answer, RESULTS[name])


@pytest.mark.parametrize("only_overdue", [True, False])
def test_the_demo_counts_training_as_the_real_clinic_app_does(only_overdue):
    example = json.loads((Path(__file__).parent / "fixtures" / "governance.json").read_text())
    ours = _training(FakeEnv({"/api/governance/training": (200, json.dumps(example["training"]))}), only_overdue)["data"]
    theirs = example["training_answer"]
    if only_overdue:
        theirs = {**theirs, "by_role": {"receptionist": theirs["by_role"]["receptionist"]}, "by_module": {"reception": theirs["by_module"]["reception"]}}
    assert {k: v for k, v in ours.items() if k != "notes"} == {k: v for k, v in theirs.items() if k != "notes"}


# ---- A server that hangs, and Stop -----------------------------------------------------------------------

@pytest.fixture
def silent():
    """Accepts connections and never answers."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    yield f"http://127.0.0.1:{s.getsockname()[1]}/mcp"
    s.close()


def test_a_clinic_app_that_hangs_is_given_up(silent):
    c = ClinicMcp(silent, DEMO_TOKEN, timeout=1)
    c.start_seconds = 1
    started = time.monotonic()
    assert not c.ask("get_backup_status", {})["ok"] and time.monotonic() - started < 6


# ---- The tab, in Chrome ------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    if not CHROME:
        pytest.skip("needs Chrome or Chromium")
    c = Chrome(tmp_path_factory.mktemp("profile"))
    yield c
    c.close()


@pytest.fixture
def page_of(tmp_path, kev_url, chrome):
    box, open_ = McpToolbox(data_dir=tmp_path / "data", env={"DESK_KEV_URL": kev_url}), []

    def make(source, read_only=False):
        box.set_read_only(read_only)
        ui = UiHost(box, fill=ClinicView(lambda: source).fill)
        ui.messages = []
        ui.on_message = ui.messages.append
        page = chrome.open(ui.show("show_patch_dashboard", {"tab": "clinic"}, box.call("show_patch_dashboard", {"tab": "clinic"})))
        page.says("Without a task", True, 30)
        open_.append((page, ui))
        return page, ui, box

    yield make
    for page, ui in open_:
        page.close()
        ui.close()
    box.stop()


def test_the_clinic_tab_makes_tasks_and_filters(page_of, demo_clinic):
    c = ClinicMcp(demo_clinic + "/mcp", DEMO_TOKEN)
    page, ui, box = page_of(c)
    page.says("Devices that need an update", True)
    page.says("7.0.13 → 7.0.14 or later", True)
    page.click("Create a task", True, near="Looked after by: Ravi Kumar")
    page.says("In the register: T-001", True)
    t = box.call("get_task", {"task_id": "T-001"}).structured_content
    assert (t["owner"], t["priority"], t["cves"]) == ("Ravi Kumar", "critical", ["CVE-2024-21762"]) and "7.0.14" in t["title"]
    page.click("This month", True)
    page.wait("!document.body.innerText.includes('Send 1 incident report') && document.body.innerText.includes('Encrypt the laptops')", True)
    page.click("Create a task", True, near="Encrypt the laptops")   # an action, with its own due date
    page.says("In the register: T-002", True)
    page.click("Ask the agent", True, near="Encrypt the laptops")
    page.says("The question is in the side panel", True)
    assert "Encrypt the laptops" in ui.messages[0]
    c.stop()


def test_text_from_the_clinic_app_is_only_text(page_of):
    evil = "{{ d.total }} <script>window.EVIL = 1</script><img src=x onerror='window.EVIL = 1'>"
    page, _, _ = page_of(Answers(get_next_actions={"counts": {"now": 1}, "actions": [{"level": "now", "what": evil, "why": evil, "steps": [evil], "page_in_the_clinic_app": evil}]},
                                 get_device_inventory={"devices": [device(evil, evil, who=evil)], "notes": [evil]}, get_backup_status={"problems": [{"problem": evil}]}))
    page.says("{{ d.total }} <script>", True)
    page.click("How to do it", True)
    assert page.js("window.EVIL === undefined", True)


def test_not_connected_and_read_only(page_of):
    page, _, _ = page_of(None)
    page.says("The clinic app is not connected", True)
    page, _, _ = page_of(Answers(get_next_actions=ACTIONS), True)
    page.says("Make a backup", True)
    assert "Create a task" not in page.js("document.body.innerText", True)
