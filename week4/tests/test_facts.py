"""What comes first, and who may own a task: decided by the program from the clinic app's answers. No LLM."""

import copy

import pytest

from clinic_agent.clinic_mcp import ClinicMcp
from clinic_agent.facts import Facts
from clinic_agent.mcp_tools import AgentTools, McpToolbox
from conftest import FakeClinicMcp

FORTI = {"name": "Fortinet FortiGate (FortiOS)", "version": "7.0.13", "update_to_at_least": "7.0.14", "affected": {"count": 1, "cves": ["CVE-2024-21762"], "used_for_ransomware": True}}
INVENTORY = {"devices_checked": 4, "devices": [
    {"device": "FW-01", "name": "Firewall", "looked_after_by": "Ravi Kumar", "software": [FORTI]},
    {"device": "PC-02", "name": "Accounts computer", "looked_after_by": "Meena Shah", "software": [{"name": "WinRAR", "version": "not known", "possibly_affected": {"count": 1, "cves": ["CVE-2025-8088"]}}]},
    {"device": "PC-01", "name": "Front desk computer", "looked_after_by": "Ravi Kumar", "software": [{"name": "Google Chrome", "version": "143"}]},
    {"device": "PH-01", "name": "personal device of a staff member", "looked_after_by": "nobody assigned", "software": []}]}


@pytest.fixture
def tools(clinic_app, tmp_path, monkeypatch, kev_url):
    monkeypatch.setenv("DESK_KEV_URL", kev_url)
    clinic_app.answers["get_device_inventory"] = copy.deepcopy(INVENTORY)
    box = McpToolbox(data_dir=tmp_path / "data")
    t = AgentTools(box, lambda request: t.asked.append(request) or {"ok": True}, clinic=ClinicMcp(clinic_app.url, FakeClinicMcp.TOKEN))
    t.asked = []
    t.new_question("Save the two most urgent ones")
    yield t
    t.clinic.stop()
    box.stop()


def check(tools) -> dict:
    return tools.run("check_clinic_software", {}, None)["data"]


# ---- What comes first ---------------------------------------------------------------------------------

def test_a_device_that_must_be_updated_now_is_above_the_catalogues_list(tools, clinic_app):
    r = check(tools)
    assert list(r)[0] == "most_urgent" and len(r["software"]) == 7
    assert r["most_urgent"] == [{"software": FORTI["name"], "devices": "FW-01", "version_now": "7.0.13", "update_to_at_least": "7.0.14", "cve_ids": ["CVE-2024-21762"],
                                 "used_for_ransomware": True, "looked_after_by": "Ravi Kumar"}]   # not WinRAR: its version is not known
    check(tools)
    assert len(clinic_app.calls) == 1   # read once for each question


def test_ransomware_first_and_what_is_in_the_register_last(tools, clinic_app):
    other = {"name": "Google Chrome", "version": "1", "update_to_at_least": "2", "affected": {"count": 1, "cves": ["CVE-2026-2222"], "used_for_ransomware": False}}
    clinic_app.answers["get_device_inventory"]["devices"][2]["software"] = [other]
    assert [x["software"] for x in check(tools)["most_urgent"]] == [FORTI["name"], "Google Chrome"]
    assert tools.run("create_task", {"title": "Update FortiOS on FW-01", "software": FORTI["name"], "cve_ids": ["CVE-2024-21762"]}, None)["ok"]
    r = check(tools)["most_urgent"]
    assert [(x["software"], x.get("already_in_register")) for x in r] == [("Google Chrome", None), (FORTI["name"], "T-001")]


@pytest.mark.parametrize("change", ["nothing affected", "not in the token", "app stopped", "odd answer", "no token"])
def test_without_a_sure_answer_the_list_is_as_it_was(tools, clinic_app, change):
    if change == "nothing affected":
        clinic_app.answers["get_device_inventory"]["devices"][0]["software"] = []
    elif change == "not in the token":
        clinic_app.tokens[FakeClinicMcp.TOKEN] = {"get_backup_status"}
    elif change == "app stopped":
        clinic_app.broken = "Out of order"
    elif change == "odd answer":
        clinic_app.answers["get_device_inventory"] = {"devices": [{"device": "PC-01"}, {"software": 5}, None]}
    else:
        tools.clinic, clinic = None, tools.clinic
    r = check(tools)
    if change == "no token":
        tools.clinic = clinic
    assert "most_urgent" not in r and len(r["software"]) == 7


# ---- Who may own a new task -----------------------------------------------------------------------------

def create(tools, **task):
    r = tools.run("create_task", {"title": "Update something now", **task}, None)
    assert r["ok"], r
    return r["data"]["created"]["owner"], r["data"].get("owner_left_empty", ""), tools.asked[-1]["args"]["owner"]


@pytest.mark.parametrize("task", [
    {"software": "FortiGate firewall"}, {"software": "Router", "cve_ids": ["CVE-2024-21762"]}, {"software": "Network", "title": "Update the box FW-01"}, {"software": "Google Chrome"}])
def test_who_looks_after_it_may_own_it(tools, task):
    assert create(tools, owner="Ravi Kumar", **task) == ("Ravi Kumar", "", "Ravi Kumar")   # also when the LLM has not read the inventory itself


@pytest.mark.parametrize("person, software", [
    ("Ravi Kumar", "iPhones and iPads"), ("Ravi Kumar", "Microsoft Windows"), ("Ravi Kumar", "WinRAR"), ("Meena Shah", "Google Chrome"), ("Priya", "FortiGate firewall")])
def test_anybody_else_is_left_out_before_the_user_is_asked(tools, person, software):
    owner, why, shown = create(tools, owner=person, software=software)
    assert (owner, shown) == ("", "") and person in why and "no owner yet" in why


def test_the_user_may_name_anybody_in_this_chat(tools):
    tools.new_question("The owner of the phones is Priya.")
    tools.new_question("Now save it")
    assert create(tools, owner="Priya", software="iPhones and iPads")[0] == "Priya"
    tools.new_chat()
    assert create(tools, owner="Priya", software="Android tablets")[0] == ""


def test_a_suggested_owner_and_the_next_actions_count_too():
    f = Facts()
    f.from_result("check_clinic_software", {"software": [{"software": "Tally Prime", "suggested_owner": "Meena", "cve_ids_without_a_task": []}, {"software": "X", "suggested_owner": ""}]})
    f.from_result("get_next_actions", {"actions": [{"what": "Update Fortinet FortiGate (FortiOS) on FW-01", "who": "Ravi Kumar"}, {"what": "Make a backup"}]})
    assert f.may_own("Meena", {"software": "Tally Prime"}) and f.may_own("Ravi Kumar", {"software": "Firewall", "title": "Update FW-01"})
    assert not f.may_own("Meena", {"software": "FortiGate"}) and not f.may_own("Ravi Kumar", {"software": "Fortinet FortiWeb"})


@pytest.mark.parametrize("data", [None, [], "x", {}, {"devices": None}, {"devices": [{"device": None, "looked_after_by": "R"}]}, {"actions": [{"who": "R"}]}, {"software": [5]}])
def test_an_answer_in_another_shape_is_no_crash(data):
    f = Facts()
    for tool in ("get_device_inventory", "get_next_actions", "check_clinic_software"):
        f.from_result(tool, data)
    assert f.update_first() == [] and not f.may_own("R", {"software": "Chrome"})
