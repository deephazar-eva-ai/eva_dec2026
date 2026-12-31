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
    assert (hello(host)["tools"], host.p.poll()) == (19, None)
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


def test_stop_does_not_wait_for_a_slow_llm(host_env):
    """The LLM has the question and says nothing. Stop must work now, not after its time limit."""
    import socket

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    h = HostProcess({**host_env, "CLINIC_AGENT_GEMINI_BASE": f"http://127.0.0.1:{s.getsockname()[1]}"})
    try:
        hello(h)
        h.send({"type": "ask", "question": "q"})
        while h.recv().get("step", {}).get("kind") != "llm_call":
            pass
        time.sleep(0.3)
        started = time.monotonic()
        h.send({"type": "stop"})
        assert h.until("done", 10)[-1]["answer"].startswith("Stopped by you") and time.monotonic() - started < 3
    finally:
        h.p.kill()
        s.close()


def test_stop_does_not_wait_for_a_slow_tool(host_env, fake_gemini):
    h = HostProcess({**host_env, "DESK_KEV_URL": "http://10.255.255.1/"})   # an address that never answers
    try:
        hello(h)
        fake_gemini.call("check_clinic_software", {})
        h.send({"type": "ask", "question": "q"})
        h.until("step")
        while h.recv().get("step", {}).get("kind") != "tool_call":
            pass
        time.sleep(0.5)
        started = time.monotonic()
        h.send({"type": "stop"})
        assert h.until("done", 20)[-1]["answer"].startswith("Stopped by you") and time.monotonic() - started < 3
        fake_gemini.text("Fine.")
        h.send({"type": "ask", "question": "still there?"})
        assert h.until("done", 20)[-1]["answer"] == "Fine."   # the history is still valid
    finally:
        h.p.kill()


def test_a_question_that_is_far_too_long(host):
    hello(host)
    host.send({"type": "ask", "question": "x" * 30_000})
    assert "the limit is 20,000" in host.until("error")[-1]["message"]


def test_only_addresses_from_this_chats_questions_are_passed_on(host, host_env, fake_gemini):
    """The server refuses this address too, but for another reason: so the error tells who refused."""
    mine, other = "http://127.0.0.1:8795/mine", "http://127.0.0.1:8795/other"

    def error(url, question):
        fake_gemini.call("fetch_advisory", {"url": url})
        fake_gemini.text("No.")
        host.send({"type": "ask", "question": question})
        return next(m["step"]["result"]["error"] for m in host.until("done", 30) if m["type"] == "step" and m["step"]["kind"] == "tool_result")

    hello(host)
    assert "normal web ports" in error(mine, f"Read {mine}") and "The page was not opened" in error(other, "Go on")
    with open(host_env["CLINIC_AGENT_ENV_FILE"], "a") as f:   # another way of loading tools, in the middle of the chat
        f.write("\nTOOL_LOADING=all\n")
    assert hello(host)["tool_loading"] == "all"
    assert "normal web ports" in error(mine, "Read it again")
    host.send({"type": "new_chat"})
    host.until("cleared")
    assert "The page was not opened" in error(mine, "And now?")


def test_who_the_user_named_is_known_until_the_next_chat(host, host_env, fake_gemini):
    def owner(question):
        fake_gemini.call("create_task", {"title": "Replace the router", "software": "Router", "priority": "low", "owner": "Ravi"})
        fake_gemini.text("Done.")
        host.send({"type": "ask", "question": question})
        request = host.until("approval_request", 30)[-1]
        host.send({"type": "approval_result", "id": request["id"], "ok": False})
        host.until("done", 30)
        return request["args"]["owner"]

    hello(host)
    assert owner("Ravi looks after the router. Make a task") == "Ravi"
    with open(host_env["CLINIC_AGENT_ENV_FILE"], "a") as f:   # another way of loading tools, in the middle of the chat
        f.write("\nTOOL_LOADING=all\n")
    assert hello(host)["tool_loading"] == "all"
    assert owner("Make it again") == "Ravi"
    host.send({"type": "new_chat"})
    host.until("cleared")
    assert owner("Make a task for the router") == ""


def test_the_panel_gets_the_servers_prompts(host, fake_gemini):
    ready = hello(host)
    assert [(p["title"], len(p["arguments"])) for p in ready["prompts"]] == [("Weekly patch review", 0), ("Plan an update", 1), ("Explain a vulnerability", 1)]
    host.send({"type": "get_prompt", "name": "plan_update", "arguments": {"software": "Chrome"}})
    assert "this software: Chrome." in host.until("prefill")[-1]["text"]
    for bad in ({"name": "explain_vulnerability", "arguments": {"cve_id": "x1"}}, {"name": "nope"}, {"name": "plan_update", "arguments": [1]}, {}):
        host.send({"type": "get_prompt", **bad})
        assert host.until("notice")[-1]["text"]
    assert fake_gemini.requests == []   # the person has not pressed Ask


def test_the_rules_are_in_every_llm_call(host, fake_gemini):
    hello(host)
    fake_gemini.text("Two days.")
    host.send({"type": "ask", "question": "How fast?"})
    host.until("done")
    assert "critical 2, high 7, medium 30, low 90" in str(fake_gemini.requests[0]["body"])
