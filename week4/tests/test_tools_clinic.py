"""The seven clinic tools with a fake clinic: results, filters, and every error message."""

import copy
import json
import re
from pathlib import Path

import pytest

import clinic_data as D
from clinic_agent.tools import ToolError, run_tool
from conftest import FakeEnv, ok_json


def env_with(routes, **kw):
    return FakeEnv({p: (b if isinstance(b, tuple) else ok_json(b)) for p, b in routes.items()}, **kw)


def run(name, args, routes):
    return run_tool(name, args, env_with(routes))


# ---- results -----------------------------------------------------------------------------

def test_readiness_only_the_gaps_with_owners():
    r = run("get_readiness_gaps", {"only_gaps": True}, {"/api/governance/readiness": D.READINESS})
    assert [(x["rule"], x["owner"]) for x in r["data"]["rules"]] == [("rule3", "Ravi"), ("rule8", "nobody assigned")]
    assert (r["data"]["rules_checked"], r["data"]["not_ready"]) == (3, 2)
    assert len(run("get_readiness_gaps", {"only_gaps": False}, {"/api/governance/readiness": D.READINESS})["data"]["rules"]) == 3


def test_open_deadlines_both_lists_in_indian_time():
    r = run("list_open_deadlines", {"kind": "both"}, {"/api/rights-cases?status=open": D.CASES, "/api/incidents": D.INCIDENTS})
    d = r["data"]
    assert d["now"] == "2026-12-19T11:30:00+05:30"
    assert d["requests"][0]["acknowledge_by"] == "2026-12-21T10:30:00+05:30"
    assert d["requests"][0]["acknowledged"] is False
    assert [i["number"] for i in d["incidents"]] == ["INC-1"]  # the closed one is left out
    assert d["incidents"][0]["clocks"] == [{"clock": "Report to CERT-In (6 hours)", "due": "2026-12-19T13:00:00+05:30",
                                            "due_text": "Sat 19 Dec 2026, 13:00 IST", "state": "due_soon", "hours_left": 1.5}]
    # Every time also comes as text with its weekday, so the LLM never works one out.
    assert d["now_text"] == "Sat 19 Dec 2026, 11:30 IST"
    req = d["requests"][0]
    assert (req["acknowledge_by_text"], req["target_text"], req["hard_deadline_text"], req["received_text"]) == (
        "Mon 21 Dec 2026, 10:30 IST", "Sun 17 Jan 2027, 10:30 IST", "Mon 1 Feb 2027, 10:30 IST", "Fri 18 Dec 2026, 10:30 IST")
    assert d["incidents"][0]["aware_at_text"] == "Sat 19 Dec 2026, 07:00 IST"


@pytest.mark.parametrize("kind, reads", [
    ("requests", ["/api/rights-cases?status=open"]),
    ("incidents", ["/api/incidents"]),
    ("both", ["/api/rights-cases?status=open", "/api/incidents"]),
])
def test_open_deadlines_reads_only_what_was_asked(kind, reads):
    env = env_with({"/api/rights-cases?status=open": D.CASES, "/api/incidents": D.INCIDENTS})
    assert run_tool("list_open_deadlines", {"kind": kind}, env)["ok"]
    assert env.requested == reads


def test_security_checklist_counts_and_open_items():
    r = run("get_security_checklist", {"only_open": True}, {"/api/governance/security": D.SECURITY})
    d = r["data"]
    assert d["counts"] == {"done": 2, "partial": 1, "not_done": 1, "not_applicable": 1, "not_answered": 1}
    assert d["review_overdue"] == 1
    assert [c["control"] for c in d["controls"]] == ["unique_logins", "updates", "device_encryption", "remote_wipe"]
    assert d["controls"][3]["status"] == "not answered"
    assert len(run("get_security_checklist", {"only_open": False}, {"/api/governance/security": D.SECURITY})["data"]["controls"]) == 6


def test_vendors_problems_and_missing_clauses():
    r = run("get_vendor_status", {"only_problems": True}, {"/api/governance/vendors": D.VENDORS})
    d = r["data"]
    assert (d["vendors_checked"], d["offboarded_not_shown"]) == (3, 1)
    assert [v["vendor"] for v in d["vendors"]] == ["Lab One", "SMS Co"]   # Backup Co is fine
    lab, sms = d["vendors"]
    assert lab["agreement"] == "requested"
    assert "Keeps reasonable security safeguards (Rule 6)" in lab["missing_clauses"]
    assert any("no signed data processing agreement" in p for p in lab["problems"])
    assert lab["flags"] == ["high: No security clause"]
    assert sms["review_overdue"] is True and sms["problems"] == ["review overdue since 2026-11-01"]
    assert len(run("get_vendor_status", {"only_problems": False}, {"/api/governance/vendors": D.VENDORS})["data"]["vendors"]) == 3


def test_notice_languages_and_published_version():
    routes = {"/api/privacy/notices/current?lang=en": D.NOTICE_CURRENT, "/api/privacy/notices/readiness": D.NOTICE_READINESS}
    d = run("get_notice_status", {"only_problems": True}, routes)["data"]
    assert d["published"] == {"version": "2026-11", "effective_from": "2026-11-20T10:00:00+05:30"}
    assert d["languages"] == [{"lang": "mr", "language": "Marathi", "ready": False, "draft_translation": True, "draft_strings": 14,
                               "purposes_shown_in_english": ["sms_reminders (no_translation)"]}]
    assert run("get_notice_status", {"only_problems": False}, routes)["data"]["languages_checked"] == 2


def test_notice_none_published_yet():
    routes = {"/api/privacy/notices/current?lang=en": (404, "{}"), "/api/privacy/notices/readiness": D.NOTICE_READINESS}
    assert run("get_notice_status", {"only_problems": False}, routes)["data"]["published"] == "No notice has been published yet."


def test_training_overdue_and_not_acknowledged():
    d = run("get_training_status", {"only_overdue": True}, {"/api/governance/training": D.TRAINING})["data"]
    assert d["staff_checked"] == 3
    assert [s["name"] for s in d["staff"]] == ["Priya"]
    priya = d["staff"][0]
    assert priya["overdue_modules"] == ["reception"] and priya["responsibilities_acknowledged"] is False
    assert d["by_role"]["reception"] == {"staff": 1, "overdue_modules": 1, "not_acknowledged": 1}
    assert d["by_role"]["clinician"] == {"staff": 1, "overdue_modules": 0, "not_acknowledged": 0}  # acknowledged, no modules
    assert len(run("get_training_status", {"only_overdue": False}, {"/api/governance/training": D.TRAINING})["data"]["staff"]) == 3


# ---- errors ------------------------------------------------------------------------------

def _first_path(name):
    return next(iter(D.CALLS[name][1]))


@pytest.mark.parametrize("name", sorted(D.CALLS))
@pytest.mark.parametrize("status, body, message", [
    (401, "{}", r"Not signed in.*sign in"),
    (403, "{}", r"owner or the privacy contact"),
    (500, "{}", r"HTTP 500.*don't guess"),
    (200, "<html>", r"isn't JSON.*Settings"),
])
def test_clinic_http_errors_say_what_to_do(name, status, body, message):
    args, routes = D.CALLS[name]
    first = _first_path(name)
    env = env_with({**{p: ok_json(b) for p, b in routes.items()}, first: (status, body)})
    r = run_tool(name, args, env)
    assert r["ok"] is False
    assert re.search(message, r["error"]), r["error"]


@pytest.mark.parametrize("name", sorted(D.CALLS))
def test_no_clinic_tab_is_passed_on(name):
    def down(path):
        raise ToolError("The clinic app isn't open. Ask the user to open http://127.0.0.1:8795 in a browser tab and sign in.")

    r = run_tool(name, D.CALLS[name][0], FakeEnv(clinic_get=down))
    assert r["ok"] is False and r["error"].startswith("The clinic app isn't open. Ask the user to open http://127.0.0.1:8795 in a browser tab and sign in.")
    # Only the inventory has something to fall back on.
    assert ("check_clinic_software" in r["error"]) == (name == "get_device_inventory")


@pytest.mark.parametrize("name", sorted(D.CALLS))
def test_an_unexpected_shape_is_explained_not_a_crash(name):
    args, routes = D.CALLS[name]
    broken = {}
    for path, body in routes.items():
        b = copy.deepcopy(body)
        if isinstance(b, list) and b:
            b[0] = {"unexpected": True}
        elif isinstance(b, dict):
            b = {"unexpected": True} if name != "get_notice_status" else b
        broken[path] = b
    if name == "get_notice_status":
        broken["/api/privacy/notices/readiness"] = [{"unexpected": True}]
    r = run(name, args, broken)
    assert r["ok"] is False
    assert "unexpected answer" in r["error"], r["error"]


@pytest.mark.parametrize("name", sorted(D.CALLS))
def test_a_list_where_an_object_is_expected_or_the_reverse(name):
    args, routes = D.CALLS[name]
    r = run(name, args, {p: "just a string" for p in routes})
    assert r["ok"] is False and "unexpected answer" in r["error"], r


@pytest.mark.parametrize("name, args, message", [
    ("get_readiness_gaps", {}, "only_gaps must be true or false"),
    ("get_readiness_gaps", {"only_gaps": "yes"}, "only_gaps must be true or false"),
    ("list_open_deadlines", {"kind": "all"}, "requests, incidents, both"),
    ("get_security_checklist", {"only_open": 1}, "only_open must be true or false"),
    ("get_vendor_status", {}, "only_problems must be true or false"),
    ("get_notice_status", {"only_problems": None}, "only_problems must be true or false"),
    ("get_training_status", {}, "only_overdue must be true or false"),
    ("get_device_inventory", {}, "only_problems must be true or false"),
])
def test_bad_arguments_are_explained_before_any_request(name, args, message):
    env = FakeEnv()
    r = run_tool(name, args, env)
    assert r["ok"] is False and message in r["error"]
    assert env.requested == []


# ---- the device inventory ------------------------------------------------------------------

DEV = "/api/governance/devices"


def test_inventory_most_urgent_first_without_retired_devices():
    d = run("get_device_inventory", {"only_problems": False}, {DEV: D.DEVICES})["data"]
    assert [x["device"] for x in d["devices"]] == ["PC-02", "FW-01", "PH-01", "PC-01"]   # the lost one comes first
    assert d["devices_checked"] == 4 and d["counts"] == {"update_now": 1, "check_version": 1, "none": 2}
    assert "notes" not in d
    fw = d["devices"][1]
    assert fw["looked_after_by"] == "nobody assigned" and fw["maintained_by_vendor"] == "Net Co"
    assert fw["software"][0]["update_to_at_least"] == "7.4.8"
    # Five CVEs are named, all are counted, and ransomware is not lost with the ones left out.
    assert fw["software"][0]["affected"] == {"count": 7, "cves": [f"CVE-2026-000{n}" for n in range(1, 6)], "used_for_ransomware": True}
    assert d["devices"][2]["software"][0]["version"] == "not known"
    assert d["devices"][2]["name"] == "personal device of a staff member"


def test_inventory_only_problems_leaves_out_what_is_fine():
    d = run("get_device_inventory", {"only_problems": True}, {DEV: D.DEVICES})["data"]
    assert [x["device"] for x in d["devices"]] == ["PC-02", "FW-01", "PH-01"]
    assert d["devices_checked"] == 4


@pytest.mark.parametrize("body, says", [
    ({"devices": [], "lists": {"fetchedAt": "2026-12-19T01:00:00Z", "old": False}}, "inventory is empty"),
    ({**D.DEVICES, "lists": {"fetchedAt": None, "old": True}}, "no version has been checked"),
    ({**D.DEVICES, "lists": {"fetchedAt": "2026-12-01T01:00:00Z", "old": True}}, "lists in the clinic app are old"),
])
def test_inventory_says_what_it_does_not_know(body, says):
    assert says in " ".join(run("get_device_inventory", {"only_problems": True}, {DEV: body})["data"]["notes"])


def test_inventory_in_an_older_clinic_app_points_to_the_software_list():
    r = run("get_device_inventory", {"only_problems": True}, {DEV: (404, "404 page not found")})
    assert r["ok"] is False and "check_clinic_software" in r["error"]


def test_inventory_never_lets_nothing_known_read_as_safe():
    pc = run("get_device_inventory", {"only_problems": False}, {DEV: D.DEVICES})["data"]["devices"][3]
    assert pc["device"] == "PC-01" and "does not prove the device is safe" in pc["what_to_do"]
    assert "check" not in pc["software"][0]   # in the app's product list: compared by version


def test_inventory_says_when_a_program_is_only_checked_roughly():
    body = {**D.DEVICES, "devices": [D._device("MD-01", "Ultrasound computer", "medical", "none", [D._program("Scan Viewer", "4.2")])]}
    d = run("get_device_inventory", {"only_problems": False}, {DEV: body})["data"]
    assert d["devices"][0]["software"][0]["check"].startswith("rough")


@pytest.mark.parametrize("name, move_to", [
    ("Windows 10 22H2", "Windows 11"),
    ("Windows 11 23H2", "a newer version that is still supported"),
])
def test_inventory_says_what_an_update_takes_after_support_has_ended(name, move_to):
    program = D._program(name, "10.0.1", product="windows", updateTo="10.0.2", supportEnds="2025-10-14", supportEnded=True)
    body = {**D.DEVICES, "devices": [D._device("PC-09", "Accounts computer", "desktop", "update", [program])]}
    s = run("get_device_inventory", {"only_problems": True}, {DEV: body})["data"]["devices"][0]["software"][0]
    assert s["update_to_at_least"] == "10.0.2" and s["support_ended_on"] == "2025-10-14"
    assert "paid extended updates" in s["how_to_get_updates"] and f"a move to {move_to}" in s["how_to_get_updates"]


def test_inventory_speaks_of_paid_updates_only_after_support_has_ended():
    program = D._program("Windows 11 25H2", "10.0.1", product="windows", updateTo="10.0.2", supportEnds="2027-10-12")
    body = {**D.DEVICES, "devices": [D._device("PC-09", "Accounts computer", "desktop", "update", [program])]}
    s = run("get_device_inventory", {"only_problems": True}, {DEV: body})["data"]["devices"][0]["software"][0]
    assert "how_to_get_updates" not in s and "support_ended_on" not in s


def test_the_llm_is_told_what_a_sticker_number_is():
    from clinic_agent.agent import system_prompt
    from clinic_agent.tools import TOOLS
    description = next(t for t in TOOLS if t["name"] == "get_device_inventory")["description"]
    prompt = system_prompt(FakeEnv().now())
    for text in (description, prompt):
        assert "2 to 5 letters, a dash and 2 to 4 digits" in text   # the clinic app's rule for a sticker
    # Any clinic's stickers must work: no particular device is named to the LLM.
    assert not re.search(r"\b[A-Z]{2,5}-[0-9]{2,4}\b", prompt + json.dumps(TOOLS))


def test_the_starter_software_list_names_no_person():
    from pathlib import Path
    items = json.loads((Path(__file__).parent.parent / "data" / "clinic_software.example.json").read_text())["software"]
    assert items and all(i["owner"] == "" for i in items)


def test_the_older_software_list_does_not_ask_to_be_used_first():
    from patch_desk.server import check_clinic_software
    text = getattr(check_clinic_software, "fn", check_clinic_software).__doc__
    assert "Use this first" not in text and "use get_device_inventory first" in text


@pytest.mark.parametrize("status", [401, 403, 500])
def test_without_the_clinic_app_the_agent_is_sent_to_the_software_list(status):
    r = run("get_device_inventory", {"only_problems": True}, {DEV: (status, "{}")})
    assert r["ok"] is False and "check_clinic_software now" in r["error"]


def test_inventory_and_the_clinic_apps_own_mcp_tool_answer_alike():
    """tests/fixtures/device_inventory.json is a copy of the clinic app's example for /mcp. The two filters
    differ only on a staff member's own phone: this tool still shows where it is and who looks after it."""
    example = json.loads((Path(__file__).parent / "fixtures" / "device_inventory.json").read_text())
    ours = run("get_device_inventory", {"only_problems": False}, {DEV: example["inventory"]})["data"]
    for d in ours["devices"]:
        if d["name"] == "personal device of a staff member":
            del d["location"], d["looked_after_by"]
        if d["maintained_by_vendor"] is None:   # the clinic app leaves out what it doesn't know
            del d["maintained_by_vendor"]
    assert ours == example["answer_with_names"]


def test_governance_tools_and_the_clinic_apps_own_mcp_tools_answer_alike():
    """tests/fixtures/governance.json is a copy of the clinic app's example for /mcp. The answers differ only in
    that /mcp gives no counts of patients' records."""
    example = json.loads((Path(__file__).parent / "fixtures" / "governance.json").read_text())
    ours = run("get_security_checklist", {"only_open": False}, {"/api/governance/security": example["security"]})["data"]
    assert ours == example["security_answer"]
    ours = run("get_readiness_gaps", {"only_gaps": False}, {"/api/governance/readiness": example["readiness"]})["data"]
    for r in ours["rules"]:
        if r["rule"] in ("rule8", "rule10", "rule11"):
            r["gaps"] = [re.sub(r"^\d+ ", "Some ", g) for g in r["gaps"]]
    assert ours == example["readiness_answer_with_names"]


def test_register_tools_and_the_clinic_apps_own_mcp_tools_answer_alike():
    """The differences: /mcp counts former vendors that have not confirmed erasure, counts training by module,
    and never says which staff member a training record is about."""
    example = json.loads((Path(__file__).parent / "fixtures" / "governance.json").read_text())

    ours = run("get_vendor_status", {"only_problems": False}, {"/api/governance/vendors": example["vendors"]})["data"]
    theirs = example["vendors_answer_with_names"]
    for v in ours["vendors"] + theirs["vendors"]:   # the clauses come in another order
        v["missing_clauses"].sort()
    assert all(theirs[k] == v for k, v in ours.items())

    ours = run("get_notice_status", {"only_problems": False}, {
        "/api/privacy/notices/current?lang=en": example["notice"], "/api/privacy/notices/readiness": example["notice_readiness"]})["data"]
    assert ours == example["notice_answer"]

    ours = run("get_training_status", {"only_overdue": False}, {"/api/governance/training": example["training"]})["data"]
    theirs = example["training_answer"]
    assert (ours["staff_checked"], ours["by_role"]) == (theirs["staff_checked"], theirs["by_role"])
    assert "staff" not in theirs
