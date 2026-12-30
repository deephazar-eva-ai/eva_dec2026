"""The whole thing as the user has it: the extension in Chrome, the Python host through native messaging, the MCP server and the dashboard. Only the LLM is a fake."""

import importlib.util
import json
import time

import pytest

from chrome import CHROME, Chrome, Page
from conftest import ROOT

pytestmark = pytest.mark.skipif(not CHROME, reason="needs Chrome or Chromium")
spec = importlib.util.spec_from_file_location("install_host", ROOT / "host" / "install_host.py")
install_host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install_host)
NEW = {"title": "Update FortiOS <b>now</b>", "software": "FortiGate firewall", "cve_ids": ["CVE-2026-1111"], "priority": "critical"}


@pytest.fixture
def panel(tmp_path, host_env):
    profile = tmp_path / "profile"
    (profile / "NativeMessagingHosts").mkdir(parents=True)
    launcher = tmp_path / "host.sh"
    install_host.write_launcher(launcher=launcher)
    ext = install_host.extension_id()
    (profile / "NativeMessagingHosts" / "com.eva.clinic_desk.json").write_text(json.dumps(install_host.host_manifest(ext, launcher)))
    c = Chrome(profile, {**host_env, "GEMINI_API_KEY": "AIzaFAKE"}, extension=True)
    try:
        assert c.send("Extensions.loadUnpacked", {"path": str(ROOT / "extension")})["id"] == ext
        page = c.open(f"chrome-extension://{ext}/sidepanel.html")
        page.says("19 tools", timeout=30)
        yield page
    finally:
        c.close()


def ask(page, text):
    page.type("#question", text)
    page.click("Ask")


def dashboard(page) -> Page:
    end = time.monotonic() + 15
    while time.monotonic() < end:
        for t in page.c.targets():
            if t["type"] == "page" and t["url"].startswith("http://127.0.0.1:"):
                return Page(page.c, t["targetId"])
        time.sleep(0.1)
    raise AssertionError("no dashboard tab")


def test_one_prompt_approve_then_the_dashboard(panel, fake_gemini):
    fake_gemini.call("check_clinic_software", {})
    fake_gemini.call("create_task", NEW)
    fake_gemini.call("show_patch_dashboard", {})
    fake_gemini.text("One task is saved.")
    ask(panel, "Check, save and show")
    panel.says("The agent wants to save a new task", timeout=30)
    panel.says("Update FortiOS <b>now</b>")      # as text, not as HTML
    assert "<script" not in panel.js("document.querySelector('.approval').innerHTML")
    panel.click("Approve")
    panel.says("Approved by you: create_task")
    panel.says("One task is saved.", timeout=30)
    tab = dashboard(panel)
    tab.click("Board", True)
    tab.says("Update FortiOS <b>now</b>", True)
    # A change on the dashboard appears in the panel, and the LLM hears of it with the next question.
    tab.click("Done", True, near="Update FortiOS")
    panel.says("CHANGED ON THE DASHBOARD")
    fake_gemini.text("You finished it.")
    ask(panel, "What did I just do?")
    panel.says("You finished it.")
    assert "update_task task_id=T-001, status=done" in json.dumps(fake_gemini.requests[-1]["body"]["contents"][-1])
    # The dashboard's question lands in the question box; it is not sent by itself.
    n = len(fake_gemini.requests)
    tab.click("Ask the agent what to do first", True)
    panel.wait("document.querySelector('#question').value.includes('three tasks')")
    assert len(fake_gemini.requests) == n
    # The Dashboard button uses the same tab again.
    panel.click("📊 Dashboard")
    time.sleep(1.5)
    assert len([t for t in panel.c.targets() if t["type"] == "page" and t["url"].startswith("http://127.0.0.1:")]) == 1


def test_decline_with_a_reason_then_read_only_then_stop(panel, fake_gemini):
    fake_gemini.call("create_task", NEW)
    fake_gemini.text("I did not save it.")
    ask(panel, "Save it")
    panel.says("Your approval is needed".upper(), timeout=30)
    panel.type(".approval .reason", "Ravi does this")
    panel.click("Decline")
    panel.says("I did not save it.")
    assert "Ravi does this" in json.dumps(fake_gemini.requests[-1]["body"]["contents"][-1])

    panel.js("document.querySelector('#read-only').click()")
    panel.says("read only", timeout=30)
    fake_gemini.call("create_task", NEW)
    fake_gemini.text("This connection is read only.")
    ask(panel, "Save it now")
    panel.says("This connection is read only.", timeout=30)
    panel.says("Permission denied")

    panel.js("document.querySelector('#read-only').click()")
    panel.wait("!document.querySelector('#status').innerText.includes('read only') && document.querySelector('#status').innerText.includes('19 tools')", timeout=30)
    fake_gemini.call("create_task", NEW)
    ask(panel, "Again")
    panel.says("The agent wants to save a new task", timeout=30)
    panel.click("Stop")
    panel.says("Stopped by you")
    assert panel.js("document.querySelector('.approval button') === null && document.querySelector('#stop').hidden")
