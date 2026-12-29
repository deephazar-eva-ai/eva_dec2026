"""The local web server behind the dashboard tab: who may talk to it, and what they may ask."""

import http.client
import json

from urllib.parse import urlsplit

import pytest

from clinic_agent.mcp_tools import McpToolbox
from clinic_agent.ui_host import MAX_BODY, UiHost


@pytest.fixture(scope="module")
def ui(tmp_path_factory, kev_url):
    changes, messages = [], []
    m = McpToolbox(data_dir=tmp_path_factory.mktemp("ui"), env={"DESK_KEV_URL": kev_url})
    u = UiHost(m, on_change=lambda *a: changes.append(a), on_message=messages.append)
    u.changes, u.messages = changes, messages
    u.show("show_patch_dashboard", {}, m.call("show_patch_dashboard"))
    yield u
    u.close()
    m.stop()


def ask(ui, path="", body=None, headers=None, raw=None):
    at = urlsplit(ui.url)
    c = http.client.HTTPConnection(at.hostname, at.port, timeout=30)
    data = raw if raw is not None else json.dumps(body) if body is not None else None
    c.request("POST" if data is not None else "GET", (at.path + path) if not path.startswith("/") else path, data, headers or {})
    r = c.getresponse()
    return r.status, r.read(), dict((k.lower(), v) for k, v in r.getheaders())


def test_the_page_and_its_frame(ui):
    status, body, headers = ask(ui)
    assert status == 200 and b"sandbox', 'allow-scripts allow-forms'" in body and headers["x-frame-options"] == "DENY"
    status, body, headers = ask(ui, "page")
    assert status == 200 and len(body) > 1_000_000
    assert "connect-src 'none'" in headers["content-security-policy"]   # the page can't send anything anywhere


@pytest.mark.parametrize("path, headers", [
    ("/", {}), ("/wrong-secret/", {}), ("/wrong-secret/view", {}), ("view", {"host": "evil.example"}), ("view", {"origin": "https://evil.example"}), ("view", {"origin": "null"}), ("../view", {})])
def test_nobody_else_gets_in(ui, path, headers):
    assert ask(ui, path, headers=headers)[0] == 404
    assert ask(ui, path, {"name": "list_tasks"}, headers)[0] == 404


def test_a_button_works_and_is_reported(ui):
    status, body, _ = ask(ui, "call", {"name": "create_task", "arguments": {"title": "From a button", "software": "Printer"}})
    assert status == 200 and not json.loads(body).get("isError")
    assert ui.changes[-1][0] == "create_task" and ui.changes[-1][2] is True
    _, body, _ = ask(ui, "call", {"name": "delete_task", "arguments": {"task_id": "T-77", "reason": "because"}})
    assert json.loads(body)["isError"] and ui.changes[-1][2] is False


@pytest.mark.parametrize("name", ["show_patch_dashboard", "fetch_advisory", "check_clinic_software", "get_readiness_gaps", "nope", None, 5, ["x"]])
def test_a_page_may_only_use_the_tools_meant_for_pages(ui, name):
    assert ask(ui, "call", {"name": name, "arguments": {}})[0] == 403


@pytest.mark.parametrize("raw", [b"", b"{", b"[]", b"null", b"\xff", b'{"text": 1', b"[" * 5000])
def test_nonsense_is_refused_politely(ui, raw):
    for path in ("call", "message"):
        status, body, _ = ask(ui, path, raw=raw)
        assert status in (400, 403, 500) and "error" in json.loads(body)


def test_too_much_text(ui):
    at = urlsplit(ui.url)
    c = http.client.HTTPConnection(at.hostname, at.port, timeout=10)
    c.putrequest("POST", at.path + "call")
    c.putheader("content-length", str(MAX_BODY + 1))
    c.endheaders()
    assert c.getresponse().status == 413


def test_a_new_view_replaces_the_old_one(ui):
    first = json.loads(ask(ui, "view?have=0")[1])
    assert json.loads(ask(ui, f"view?have={first['id']}")[1]) == {"id": first["id"]}
    ui.refresh()
    assert json.loads(ask(ui, f"view?have={first['id']}")[1])["id"] == first["id"] + 1


def test_a_message_is_passed_on(ui):
    ask(ui, "message", {"text": "What first?" + "x" * 5000})
    assert ui.messages[-1].startswith("What first?") and len(ui.messages[-1]) == 2000
