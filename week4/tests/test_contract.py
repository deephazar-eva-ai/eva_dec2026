"""Contract tests for the MCP server. No LLM and no key: a client calls the tools directly.

    uv run pytest tests/test_contract.py -v
"""

import asyncio
import json

import jsonschema
import pytest
from fastmcp import Client

from patch_desk import server

TASK = {"title": "Update FortiOS on the firewall", "software": "FortiGate firewall", "priority": "critical", "cve_ids": ["CVE-2026-1111"]}


def text(r) -> str:
    return r.content[0].text


def data(r) -> dict:
    assert not r.is_error, text(r)
    return json.loads(text(r))


# ---- What the server promises ----------------------------------------------------------------

def test_the_tools_are_the_ones_in_the_readme():
    async def go():
        async with Client(server.mcp) as c:
            return {t.name: t for t in await c.list_tools()}

    tools = asyncio.run(go())
    assert set(tools) == {"check_clinic_software", "search_exploited_vulnerabilities", "fetch_advisory", "create_task", "list_tasks", "get_task", "update_task",
                          "delete_task", "show_patch_dashboard", "refresh_dashboard"}
    writers = {n for n, t in tools.items() if not t.annotations.read_only_hint}
    assert writers == {"create_task", "update_task", "delete_task"}   # the agent asks for approval for exactly these
    assert {n for n in writers if tools[n].annotations.destructive_hint} == {"update_task", "delete_task"}
    assert tools["show_patch_dashboard"].meta["ui"]["resourceUri"].startswith("ui://")
    for t in tools.values():
        assert len(t.description) > 40 and t.input_schema["type"] == "object"


def test_the_rules_say_what_the_server_does(desk):
    """The program loads this text at the start. It must not promise other dates than create_task gives."""
    async def go():
        async with Client(server.mcp) as c:
            return [str(r.uri) for r in await c.list_resources()], (await c.read_resource("policy://patch-rules"))[0].text

    uris, rules = asyncio.run(go())
    assert "policy://patch-rules" in uris
    for p in server.PRIORITIES:
        t = data(desk("create_task", title=f"Update the {p} one", software=p, priority=p))["created"]
        assert f"{p} {t['days_left']}" in rules


def prompt(name, **args) -> str:
    async def go():
        async with Client(server.mcp) as c:
            return (await c.get_prompt(name, args)).messages[0].content.text
    return asyncio.run(go())


def test_the_prompts_for_the_person():
    async def go():
        async with Client(server.mcp) as c:
            return {p.name: p for p in await c.list_prompts()}

    prompts = asyncio.run(go())
    assert {n: [(a.name, a.required) for a in p.arguments or []] for n, p in prompts.items()} == {
        "weekly_patch_review": [], "plan_update": [("software", True)], "explain_vulnerability": [("cve_id", True)]}
    for p in prompts.values():
        assert p.title and p.description and not any("JSON" in a.description for a in p.arguments or [])   # a person reads these
    assert "Do not save or change anything" in prompt("weekly_patch_review")
    assert "this software: FortiGate firewall." in prompt("plan_update", software=" FortiGate\nfirewall ")
    assert "Explain CVE-2024-21762 " in prompt("explain_vulnerability", cve_id="cve-2024-21762")


@pytest.mark.parametrize("name, args, says", [
    ("explain_vulnerability", {"cve_id": "the Fortinet one"}, "must look like CVE-2024-21762"), ("explain_vulnerability", {"cve_id": "CVE-2024-21762 and more"}, "2 to 20 characters"),
    ("plan_update", {"software": " "}, "2 to 80 characters"), ("plan_update", {"software": "x" * 81}, "2 to 80 characters"), ("plan_update", {}, "software")])
def test_a_prompt_says_what_the_person_must_correct(name, args, says):
    with pytest.raises(Exception, match=says):
        prompt(name, **args)


PAGES = {"show_patch_dashboard", "refresh_dashboard"}   # their answer is the dashboard's page


def closed(schema):
    """The schema, but nothing may be in an answer that is not described."""
    if isinstance(schema, list):
        return [closed(x) for x in schema]
    if not isinstance(schema, dict):
        return schema
    return {**{k: closed(v) for k, v in schema.items()}, **({"additionalProperties": False} if "properties" in schema else {})}


def test_every_result_is_described_field_by_field(desk, monkeypatch):
    """Both ways: a field that is missing, or that nobody described, fails here and not in somebody's client."""
    async def go():
        async with Client(server.mcp) as c:
            return {t.name: t.output_schema for t in await c.list_tools()}

    schemas = asyncio.run(go())
    seen = set()

    def fits(tool, **args):
        r = desk(tool, **args)
        jsonschema.validate(data(r), closed(schemas[tool]))
        assert r.structured_content == data(r)
        seen.add(tool)
        return data(r)

    assert "hint" in fits("list_tasks")
    fits("create_task", **TASK, note="After 7 pm")
    fits("create_task", title="Replace the router", software="Router")
    fits("get_task", task_id="T-001")
    fits("update_task", task_id="T-001", status="in_progress", note="Ordered")
    assert fits("list_tasks")["found"] == 2
    assert "already_in_register" in fits("check_clinic_software")["software"][0]["newest"][0]
    assert fits("search_exploited_vulnerabilities", query="Fortinet")["found"]
    assert "hint" in fits("search_exploited_vulnerabilities", query="Tally Prime")
    monkeypatch.setattr(server, "software", lambda: [{"name": "Chrome", "vendor": "Google", "products": ["Chrome"], "where": "PCs", "owner": "Meena"}])
    monkeypatch.setattr(server.Catalogue, "source", lambda self: {"catalogue": "CISA", "downloaded_at": None, "warning": "old"})
    assert "before_create_task" not in fits("check_clinic_software")
    monkeypatch.setattr(server, "fetch_page", lambda url: {"url": url, "title": "", "text": "Update to 7.0.14", "shortened": False})
    fits("fetch_advisory", url="https://fortiguard.example/psirt/1")
    fits("delete_task", task_id="T-002", reason="Moved away")
    assert seen == set(schemas) - PAGES
    for name in seen:
        assert schemas[name]["properties"] and set(schemas[name]["required"]) <= set(schemas[name]["properties"])


def test_what_web_py_returns_is_what_the_page_type_says(monkeypatch):
    """fetch_page itself is replaced above, so its keys are compared here."""
    from patch_desk import results, web
    monkeypatch.setattr(web, "_fetch", lambda url, most=0: {"url": url, "title": "t", "text": "{}", "shortened": False})
    for url in ("https://a.example/x", "https://nvd.nist.gov/vuln/detail/CVE-2024-21762"):
        assert set(web.fetch_page(url)) | {"warning"} == set(results.Page.__annotations__)


def test_a_note_changed_by_hand_does_not_make_a_saved_change_look_lost(desk):
    """The client refuses an answer that does not fit its description, and then nobody would know that the change was made."""
    data(desk("create_task", **TASK))
    path = server.data_dir() / "patch_register.json"
    file = json.loads(path.read_text())
    file["tasks"][0].update(notes=["call Ravi", {"text": 7}, {"at": None}, None], cves=["CVE-2026-1111", 5])
    path.write_text(json.dumps(file))
    assert [n["text"] for n in data(desk("get_task", task_id="T-001"))["notes"]] == ["call Ravi", "7", "", "None"]
    t = data(desk("update_task", task_id="T-001", status="done"))["updated"]
    assert (t["status"], t["cves"]) == ("done", ["CVE-2026-1111"]) and data(desk("list_tasks"))["found"] == 1
    assert not desk("show_patch_dashboard").is_error


# ---- Permission ------------------------------------------------------------------------------

@pytest.mark.parametrize("tool, args", [("create_task", TASK), ("update_task", {"task_id": "T-001", "status": "done"}), ("delete_task", {"task_id": "T-001", "reason": "not needed"})])
def test_a_read_only_caller_can_not_change_anything(desk, monkeypatch, tool, args):
    data(desk("create_task", **TASK))
    before = (server.data_dir() / "patch_register.json").read_bytes()
    monkeypatch.setenv("DESK_SCOPES", "desk:read")
    r = desk(tool, **args)
    assert r.is_error and "Permission denied" in text(r) and "Nothing was changed" in text(r)
    assert "Read only" in text(r)   # it says what the user can do about it
    assert (server.data_dir() / "patch_register.json").read_bytes() == before


def test_a_caller_with_no_scope_at_all_is_read_only(desk, monkeypatch):
    monkeypatch.delenv("DESK_SCOPES")
    assert desk("create_task", **TASK).is_error
    assert data(desk("list_tasks"))["tasks_in_register"] == 0


@pytest.mark.parametrize("scopes", ["", "desk:writer", "desk", "DESK:WRITE", "nodesk:write"])
def test_only_the_exact_scope_counts(desk, monkeypatch, scopes):
    monkeypatch.setenv("DESK_SCOPES", scopes)
    assert "Permission denied" in text(desk("create_task", **TASK))


# ---- Errors say what to do next ---------------------------------------------------------------

@pytest.mark.parametrize("tool, args, says", [
    ("update_task", {"task_id": "T-999", "status": "done"}, "Call list_tasks"),
    ("delete_task", {"task_id": "T-001"}, "reason: is required"),
    ("delete_task", {"task_id": "T-001", "reason": "  "}, "at least 5 characters"),
    ("get_task", {"task_id": "the firewall one"}, "must look like T-001"),
    ("create_task", {"title": "x", "software": "Chrome"}, "at least 5 characters"),
    ("create_task", {"title": "Update Chrome", "software": "Chrome", "due_date": "2020-01-01"}, "in the past; today is"),
    ("create_task", {"title": "Update Chrome", "software": "Chrome", "due_date": "2027-02-30"}, "YYYY-MM-DD"),
    ("create_task", {"title": "Update Chrome", "software": "Chrome", "cve_ids": ["CVE-LATEST"]}, "never make one up"),
    ("create_task", {"title": "Update Chrome", "software": "Chrome", "priority": "urgent"}, "'critical', 'high', 'medium' or 'low'"),
    ("create_task", {"software": "Chrome", "urgency": 1}, "title: is required; urgency: is not an argument"),
    ("create_task", {"title": "Update Chrome", "software": "Chrome", "source_url": "javascript:alert(1)"}, "https://"),
    ("check_clinic_software", {"days": 0}, "days:"),
    ("search_exploited_vulnerabilities", {"query": "!!"}, "no words to search for"),
    ("fetch_advisory", {"url": "http://127.0.0.1:8795/api/patients"}, "public address"),
    ("format_disk", {}, "Use only the tools you were given"),
])
def test_an_error_tells_the_model_what_to_do(desk, tool, args, says):
    r = desk(tool, **args)
    assert r.is_error and says in text(r), text(r)
    assert "Traceback" not in text(r) and "/home/" not in text(r) and "pydantic" not in text(r)


def test_an_unexpected_error_hides_the_details_and_warns_against_a_repeat(desk, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("secret path /home/someone/keys")

    monkeypatch.setattr(server.Register, "create", broken)
    r = desk("create_task", **TASK)
    assert r.is_error and "secret" not in text(r) and "call list_tasks to check before you try again" in text(r)


# ---- Internet ----------------------------------------------------------------------------------

def test_the_software_check_puts_ransomware_first_and_knows_the_register(desk):
    r = data(desk("check_clinic_software"))
    first = r["software"][0]
    assert first["software"].startswith("FortiGate") and first["ransomware"] == 1 and first["newest"][0]["advisory"] == "https://fortiguard.example/psirt/1"
    assert "possibly affected" in r["note"]
    data(desk("create_task", **TASK))
    after = data(desk("check_clinic_software"))["software"][0]
    assert after["newest"][0]["already_in_register"] == "T-001" and after["not_in_register"] == 0


def test_the_software_check_says_where_owners_come_from(desk, monkeypatch):
    assert "get_device_inventory" in data(desk("check_clinic_software"))["before_create_task"]   # the starter list names nobody
    items = [{**i, "owner": "Someone"} for i in server.software()]
    monkeypatch.setattr(server, "software", lambda: items)
    assert "before_create_task" not in data(desk("check_clinic_software"))


def test_one_task_can_cover_every_vulnerability_of_a_product(desk, monkeypatch):
    """The model sees details of the newest three only, but it must get every id, or the rest could never be covered."""
    many = [{"cve": f"CVE-2026-{n}", "vendor": "Google", "product": "Chromium", "name": "", "added": "2026-12-01", "what": "x", "ransomware": False, "advisory": ""} for n in range(5001, 5008)]
    monkeypatch.setattr(server.Catalogue, "for_software", lambda self, item, since: many if "Chrome" in item["name"] else [])
    row = data(desk("check_clinic_software"))["software"][0]
    assert (row["count"], len(row["newest"]), len(row["cve_ids_without_a_task"])) == (7, 3, 7)
    data(desk("create_task", title="Update Chrome", software="Google Chrome", cve_ids=row["cve_ids_without_a_task"]))
    assert data(desk("show_patch_dashboard"))["vulnerabilities_without_a_task"] == 0


def test_nothing_found_is_not_the_same_as_safe(desk):
    r = data(desk("search_exploited_vulnerabilities", query="Tally Prime"))
    assert r["found"] == 0 and "do not say the product is safe" in r["hint"]


# ---- The local file -----------------------------------------------------------------------------

def test_create_read_update_delete(desk):
    t = data(desk("create_task", **TASK, owner="Meena", note="After 7 pm"))["created"]
    assert (t["id"], t["status"], t["version"], t["days_left"]) == ("T-001", "open", 1, 2)
    assert data(desk("get_task", task_id="t-1"))["notes"][0]["text"] == "After 7 pm"
    u = data(desk("update_task", task_id="T-001", status="in_progress", expected_version=1))["updated"]
    assert (u["status"], u["version"], u["owner"]) == ("in_progress", 2, "Meena")
    stale = desk("update_task", task_id="T-001", status="done", expected_version=1)
    assert stale.is_error and "changed by somebody else" in text(stale)
    assert data(desk("delete_task", task_id="T-001", reason="Firewall replaced"))["deleted"] == "T-001"
    assert "It was deleted on" in text(desk("get_task", task_id="T-001"))
    assert data(desk("create_task", **TASK))["created"]["id"] == "T-002"   # an id is never used twice


def test_the_same_work_is_not_saved_twice(desk):
    data(desk("create_task", **TASK))
    r = desk("create_task", **{**TASK, "title": "Patch the firewall now"})
    assert r.is_error and "T-001" in text(r) and "Call update_task on T-001" in text(r)


# ---- The interface -------------------------------------------------------------------------------

def test_the_model_gets_a_summary_and_the_user_gets_the_page(desk):
    data(desk("create_task", **TASK))
    r = desk("show_patch_dashboard", title="Monday", tab="board")
    summary = data(r)
    assert (summary["tasks"], summary["critical"], summary["read_only"]) == (1, 1, False)
    assert len(text(r)) < 800 < len(json.dumps(r.structured_content))
    state = r.structured_content["state"]["d"]
    assert state["tasks"][0]["title"] == TASK["title"] and state["board"]["open"][0]["id"] == "T-001"


def test_text_from_a_file_is_never_part_of_the_template(desk):
    evil = "{{ d.total }} <script>alert(1)</script>"
    data(desk("create_task", title=evil, software="{{ 7 * 7 }}"))
    page = desk("show_patch_dashboard").structured_content
    assert page["state"]["d"]["tasks"][0]["title"] == evil
    assert "alert(1)" not in json.dumps(page["view"]) and "7 * 7" not in json.dumps(page["view"])


def test_the_dashboard_still_opens_without_internet(desk, monkeypatch):
    monkeypatch.setenv("DESK_KEV_URL", "http://127.0.0.1:9/none")
    server._catalogues.clear()
    r = desk("show_patch_dashboard")
    assert "could not be downloaded" in data(r)["problem"]
    server._catalogues.clear()


@pytest.mark.parametrize("cves, priority, days", [(["CVE-2026-1111", "CVE-2026-2222"], "critical", 2), (["cve-2026-2222"], "high", 7), (["CVE-2020-9999"], "medium", 30), ([], "medium", 30)])
def test_without_a_priority_the_catalogue_decides(desk, cves, priority, days):
    """A model that forgets the priority must not turn a ransomware hole into work for next month."""
    data(desk("check_clinic_software"))
    t = data(desk("create_task", title="Update something", software="Something", cve_ids=cves))["created"]
    assert (t["priority"], t["days_left"]) == (priority, days)


def test_the_given_priority_is_kept_and_no_catalogue_means_careful(desk):
    assert data(desk("create_task", title="Update one", software="One", cve_ids=["CVE-2026-1111"], priority="low"))["created"]["priority"] == "low"
    assert data(desk("create_task", title="Update two", software="Two", cve_ids=["CVE-2026-1111"]))["created"]["priority"] == "high"
