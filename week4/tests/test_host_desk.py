"""The patch desk through the native messaging host, as Chrome runs it: approvals, Stop, Read only and the dashboard."""

import os
import time

import pytest

from conftest import HostProcess

NEW = {"title": "Update Chrome on all PCs", "software": "Google Chrome"}


@pytest.fixture
def host(host_env):
    h = HostProcess(host_env)
    yield h
    if h.p.poll() is None:
        h.p.kill()


def hello(h, **k):
    h.send({"type": "hello", "api_key": "AIzaTEST", "clinic_url": "http://127.0.0.1:8795", **k})
    return h.until("ready", 30)[-1]


def test_the_panel_is_asked_and_the_dashboard_is_opened(host, fake_gemini):
    assert (hello(host)["tools"], host.p.poll()) == (18, None)
    fake_gemini.call("create_task", NEW)
    fake_gemini.call("show_patch_dashboard", {})
    fake_gemini.text("Done.")
    host.send({"type": "ask", "question": "save and show"})
    msgs = host.until("done", 30, approve=lambda m: {"ok": True})
    kinds = [m["step"]["kind"] for m in msgs if m["type"] == "step"]
    assert kinds == ["question", "llm_call", "tool_call", "approval", "tool_result", "llm_call", "tool_call", "ui", "tool_result", "llm_call", "answer"]
    assert next(m for m in msgs if m["type"] == "ui")["url"].startswith("http://127.0.0.1:")


@pytest.mark.parametrize("answer", [{}, {"ok": "yes"}, {"ok": 1}, {"ok": None}])
def test_only_an_explicit_yes_is_a_yes(host, fake_gemini, answer):
    hello(host)
    fake_gemini.call("create_task", NEW)
    fake_gemini.text("Not saved.")
    host.send({"type": "ask", "question": "save"})
    msgs = host.until("done", 30, approve=lambda m: answer)
    assert not next(m["step"]["result"]["ok"] for m in msgs if m["type"] == "step" and m["step"]["kind"] == "tool_result")


def test_stop_while_the_approval_waits_then_ask_again(host, fake_gemini):
    hello(host)
    fake_gemini.call("create_task", NEW)
    host.send({"type": "ask", "question": "save"})
    host.until("approval_request", 30)
    host.send({"type": "stop"})
    assert host.until("done")[-1]["answer"].startswith("Stopped by you")
    fake_gemini.text("Nothing was saved.")
    host.send({"type": "ask", "question": "was it saved?"})
    assert host.until("done")[-1]["answer"] == "Nothing was saved."
    turns = fake_gemini.requests[-1]["body"]["contents"]
    assert "functionResponse" in turns[2]["parts"][0]   # the stopped call has its result


def test_stop_while_waiting_to_ask_a_busy_llm_again(host, fake_gemini):
    hello(host)
    for _ in range(4):
        fake_gemini.error(503, "busy")
    host.send({"type": "ask", "question": "q"})
    while host.recv().get("step", {}).get("kind") != "waiting":   # the panel is told why nothing happens
        pass
    started = time.monotonic()
    host.send({"type": "stop"})
    assert host.until("done", 10)[-1]["answer"].startswith("Stopped by you")
    assert time.monotonic() - started < 3   # not 8 + 16 + 24 seconds


def test_the_read_only_switch(host, fake_gemini):
    assert hello(host, read_only=True)["read_only"] is True
    fake_gemini.call("create_task", NEW)
    fake_gemini.text("I may not.")
    host.send({"type": "ask", "question": "save"})
    msgs = host.until("done", 30)
    assert not [m for m in msgs if m["type"] == "approval_request"]
    assert "Permission denied" in next(m["step"]["result"]["error"] for m in msgs if m["type"] == "step" and m["step"]["kind"] == "tool_result")


def test_closing_the_panel_while_an_approval_waits(host, fake_gemini, host_env):
    hello(host)
    fake_gemini.call("create_task", NEW)
    host.send({"type": "ask", "question": "save"})
    host.until("approval_request", 30)
    host.close()
    assert host.p.returncode == 0
    assert not os.path.exists(os.path.join(host_env["DESK_DATA_DIR"], "patch_register.json"))
