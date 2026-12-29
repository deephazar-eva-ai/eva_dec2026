"""The Prefab dashboard in a real Chrome: every button that changes something, and text that tries to be code."""

import time

import pytest

from chrome import CHROME, Chrome
from clinic_agent.mcp_tools import McpToolbox
from clinic_agent.ui_host import UiHost

pytestmark = pytest.mark.skipif(not CHROME, reason="needs Chrome or Chromium")
EVIL = "{{ d.total }} <script>window.EVIL = 1</script><img src=x onerror='window.EVIL = 1'>"


class Desk:
    def __init__(self, folder, kev_url, chrome):
        self.changes, self.messages, self.pages = [], [], []
        self.mcp = McpToolbox(data_dir=folder, env={"DESK_KEV_URL": kev_url})
        self.ui = UiHost(self.mcp, on_change=lambda *a: self.changes.append(a), on_message=self.messages.append)
        self.chrome = chrome

    def add(self, title, software, **k):
        r = self.mcp.call("create_task", {"title": title, "software": software, **k})
        assert not r.is_error, r

    def open(self, **args):
        page = self.chrome.open(self.ui.show("show_patch_dashboard", args, self.mcp.call("show_patch_dashboard", args)))
        self.pages.append(page)
        page.says("Without a task", True, 30)
        return page

    def task(self, task_id="T-001"):
        return self.mcp.call("get_task", {"task_id": task_id}).structured_content


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    c = Chrome(tmp_path_factory.mktemp("profile"))
    yield c
    c.close()


@pytest.fixture
def desk(tmp_path, kev_url, chrome):
    d = Desk(tmp_path / "data", kev_url, chrome)
    yield d
    for page in d.pages:
        page.close()
    d.ui.close()
    d.mcp.stop()


def test_an_empty_register(desk):
    page = desk.open()
    page.says("The register is empty", True)
    page.click("Tasks", True)
    page.says("New task", True)


def test_the_board_moves_a_task_and_shows_the_new_numbers(desk):
    desk.add("Update Chrome", "Google Chrome")
    page = desk.open(tab="board")
    page.click("Start", True, near="Update Chrome")
    page.says("Moved to In progress", True)
    page.wait("[...document.querySelectorAll('button')].some((b) => b.innerText.trim() === 'Blocked')", True)
    page.click("Done", True, near="Update Chrome")
    page.says("Open again", True)
    assert desk.task()["status"] == "done" and [c[2] for c in desk.changes] == [True, True]


def test_a_threat_becomes_a_task(desk):
    page = desk.open(tab="threats")
    page.says("Used for ransomware", True)
    page.click("Create a task", True, near="FortiOS lets an attacker in")
    page.says("Has a task", True)
    t = desk.task()
    assert (t["priority"], t["cves"], t["source_url"]) == ("critical", ["CVE-2026-1111"], "https://fortiguard.example/psirt/1")


def test_edit_and_delete_one_task(desk):
    desk.add("Update Chrome", "Google Chrome")
    page = desk.open(tab="tasks")
    row = "(() => { const r = [...document.querySelectorAll('tbody tr')].find((r) => r.innerText.includes('T-001')); if (!r) return false; r.click(); return true; })()"
    page.wait(row, True)
    page.says("T-001: Update Chrome", True)
    page.type("textarea", "Ravi has the parts {{ d.total }}", True)
    page.click("Save", True)
    page.says("Saved", True)
    page.wait(row, True)   # the same row opens again after Save, and after closing it
    page.click("Back to the list", True)
    assert desk.task()["notes"][0]["text"] == "Ravi has the parts {{ d.total }}" and desk.task()["priority"] == "medium"
    page.wait(row, True)
    page.says("Ravi has the parts {{ d.total }}", True)
    page.click("Delete…", True)
    page.says("Delete T-001 for ever?", True)
    assert page.js("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Delete').disabled", True)   # no reason yet
    page.type("input[placeholder='Why? (needed)']", "Not used any more", True)
    page.click("Delete", True)
    page.says("Deleted", True)
    assert desk.mcp.call("list_tasks").structured_content["tasks_in_register"] == 0


def test_choosing_a_date_and_a_priority(desk):
    from datetime import date, timedelta

    desk.add("Update Chrome", "Google Chrome")
    day = (date.today() + timedelta(days=16)).isoformat()
    page = desk.open(tab="tasks")
    page.wait("(() => { const r = document.querySelector('tbody tr'); r?.click(); return !!r; })()", True)
    page.wait("""(() => { const e = document.querySelector('input[type=date]'); if (!e) return false;
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, '%s');
        e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); return true; })()""" % day, True)
    page.wait("(() => { const b = [...document.querySelectorAll('[role=combobox]')].find((b) => b.innerText.trim() === 'Medium'); if (!b) return false; b.focus(); return true; })()", True)
    session = page._frame_session()
    for key, code in (("Enter", 13), ("ArrowUp", 38), ("Enter", 13)):   # with the keyboard: up from nothing is the last one, Low
        for kind in ("rawKeyDown", "keyUp"):
            page.c.send("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code}, session)
        time.sleep(0.3)
    page.wait("[...document.querySelectorAll('[role=combobox]')].some((b) => b.innerText.trim() === 'Low')", True)
    page.click("Save", True)
    page.says("Saved", True)
    assert (desk.task()["due_date"], desk.task()["priority"]) == (day, "low")   # the day that was chosen, not the day before


def test_a_task_that_changed_elsewhere_is_not_overwritten(desk):
    desk.add("Update Chrome", "Google Chrome")
    page = desk.open(tab="board")
    desk.mcp.call("update_task", {"task_id": "T-001", "owner": "Meena"})
    page.click("Done", True, near="Update Chrome")
    page.says("changed by somebody else", True)
    page.says("Meena", True)   # and the page shows the new state
    assert desk.task()["status"] == "open"


def test_text_from_a_file_is_only_text(desk):
    desk.add(EVIL, "{{ 7 * 7 }}", note=EVIL)
    for tab in ("board", "tasks", "history", "overview"):
        page = desk.open(tab=tab, title="{{ 6 * 7 }} <b>x</b>")
        if tab != "overview":
            page.says("{{ d.total }} <script>", True)
        page.says("{{ 6 * 7 }} <b>x</b>", True)
        assert page.js("window.EVIL === undefined", True)


def test_the_page_can_not_reach_the_network_or_our_page(desk):
    page = desk.open()
    assert page.js("fetch('https://example.com').then(() => 'sent', () => 'blocked')", True) == "blocked"
    assert page.js(f"fetch({desk.ui.url!r} + 'view').then(() => 'read', () => 'blocked')", True) == "blocked"
    assert page.js("(() => { try { return parent.document.title; } catch { return 'blocked'; } })()", True) == "blocked"


def test_read_only_has_no_buttons_that_change(desk):
    desk.add("Update Chrome", "Google Chrome")
    desk.mcp.set_read_only(True)
    page = desk.open(tab="board")
    page.says("You can look at everything and change nothing", True)
    labels = page.js("[...document.querySelectorAll('button')].map((b) => b.innerText.trim())", True)
    assert not {"Start", "Done", "Create a task", "Save"} & set(labels)


def test_a_page_opened_before_read_only_is_still_refused(desk):
    desk.add("Update Chrome", "Google Chrome")
    page = desk.open(tab="board")
    desk.mcp.set_read_only(True)
    page.click("Done", True, near="Update Chrome")
    page.says("Permission denied", True)
    assert desk.task()["status"] == "open"


def test_a_question_goes_to_the_panel_and_a_closed_agent_is_said(desk):
    page = desk.open()
    page.click("Ask the agent what to do first", True)
    page.says("The question is in the side panel", True)
    assert "which three tasks to do first" in desk.messages[0]
    desk.ui.close()
    page.says("The agent has stopped", timeout=10)


def test_five_hundred_tasks(desk):
    import json
    from patch_desk.register import Register

    r = Register(desk.mcp.data_dir / "patch_register.json")
    r.create(title="Task number 1", software="Thing 1")
    data = json.loads(r.path.read_text())
    data["tasks"] = [{**data["tasks"][0], "id": f"T-{i:03d}", "title": f"Task number {i}", "software": f"Thing {i}"} for i in range(1, 501)]
    r.path.write_text(json.dumps(data))
    page = desk.open(tab="tasks")
    page.says("Page 1 of 50", True)
    page.says("of 500 tasks", True)
