"""The native messaging host, run as Chrome runs it (a subprocess, frames over stdin/stdout),
against a fake Gemini and a fake side panel."""

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from clinic_agent.messaging import encode
from clinic_agent.trace import read_all
from conftest import ROOT, HostProcess

READINESS = [{"rule": "rule6", "label": "Rule 6", "ready": False, "gaps": ["3 items"], "owner": {"id": "s1", "name": "Dr Rao"}}]


def clinic(path):
    """The fake side panel's answer to clinic_get."""
    if path == "/api/governance/readiness":
        return {"status": 200, "body": json.dumps(READINESS)}
    return {"status": 404, "body": "{}"}


@pytest.fixture
def host(host_env):
    h = HostProcess(host_env)
    yield h
    if h.p.poll() is None:
        h.p.kill()


def hello(h, key="AIzaTESTKEY"):
    h.send({"type": "hello", "api_key": key, "model": "gemini-2.5-flash", "clinic_url": "http://127.0.0.1:8795"})
    return h.until("ready")[-1]


def test_a_whole_question_with_a_clinic_round_trip(host, fake_gemini, host_env):
    ready = hello(host)
    assert ready["run"].startswith("chat-")
    assert [e["number"] for e in ready["examples"]] == list(range(1, 10))
    fake_gemini.call("get_readiness_gaps", {"only_gaps": True}, text="Reading the checklist.")
    fake_gemini.text("Rule 6 is not ready; Dr Rao owns it.")
    host.send({"type": "ask", "question": "Which rules are not ready?"})
    msgs = host.until("done", answer=clinic)

    gets = [m for m in msgs if m["type"] == "clinic_get"]
    assert [g["path"] for g in gets] == ["/api/governance/readiness"]
    steps = [m["step"] for m in msgs if m["type"] == "step"]
    assert [s["kind"] for s in steps] == ["question", "llm_call", "reasoning", "tool_call", "tool_result", "llm_call", "answer"]
    assert steps[4]["result"]["data"]["rules"][0]["owner"] == "Dr Rao"
    assert msgs[-1] == {"type": "done", "answer": "Rule 6 is not ready; Dr Rao owns it.", "llm_calls": 2, "run": ready["run"]}

    # Gemini got the whole history, and the key.
    assert fake_gemini.requests[0]["key"] == "AIzaTESTKEY"
    assert len(fake_gemini.requests[1]["body"]["contents"]) == 3
    # The trace has it all, with the key redacted.
    trace = read_all(host_env["CLINIC_AGENT_TRACE"])
    assert [e["phase"] for e in trace] == ["question", "request", "response", "request", "response"]
    assert "AIzaTESTKEY" not in Path(host_env["CLINIC_AGENT_TRACE"]).read_text()

    rest, err = host.close()
    assert rest == [] and host.p.returncode == 0


def test_a_follow_up_keeps_the_history_and_new_chat_clears_it(host, fake_gemini):
    hello(host)
    fake_gemini.text("one")
    host.send({"type": "ask", "question": "q1"})
    host.until("done")
    fake_gemini.text("two")
    host.send({"type": "ask", "question": "q2"})
    host.until("done")
    assert len(fake_gemini.requests[1]["body"]["contents"]) == 3
    host.send({"type": "new_chat"})
    assert host.until("cleared")[-1]["run"].startswith("chat-")
    fake_gemini.text("three")
    host.send({"type": "ask", "question": "q3"})
    host.until("done")
    assert len(fake_gemini.requests[2]["body"]["contents"]) == 1


def test_asking_before_the_key_is_set(host):
    host.send({"type": "ask", "question": "q"})
    assert host.until("error")[-1]["message"] == "Add your Gemini key: GEMINI_API_KEY in week3/.env, or in Settings. Then ask again."
    hello(host, key="")
    host.send({"type": "ask", "question": "q"})
    assert "Gemini key" in host.until("error")[-1]["message"]


def test_a_clinic_error_from_the_panel_goes_to_the_llm(host, fake_gemini):
    hello(host)
    fake_gemini.call("get_readiness_gaps", {"only_gaps": True})
    fake_gemini.text("Please open the clinic app.")
    host.send({"type": "ask", "question": "gaps?"})
    msgs = host.until("done", answer=lambda p: {"error": "The clinic app isn't open. Ask the user to open it."})
    result = [m["step"] for m in msgs if m["type"] == "step" and m["step"]["kind"] == "tool_result"][0]["result"]
    assert result == {"ok": False, "error": "The clinic app isn't open. Ask the user to open it."}
    sent = fake_gemini.requests[1]["body"]["contents"][2]["parts"][0]["functionResponse"]["response"]
    assert sent == result


def test_a_gemini_error_is_reported_and_the_host_keeps_going(host, fake_gemini):
    hello(host)
    fake_gemini.error(400, "API key not valid")
    host.send({"type": "ask", "question": "q"})
    msgs = host.until("error")
    assert msgs[-1]["message"] == "Gemini answered HTTP 400: API key not valid"
    assert [m["step"]["kind"] for m in msgs if m["type"] == "step"][-1] == "error"
    fake_gemini.text("fine now")
    host.send({"type": "ask", "question": "q again"})
    assert host.until("done")[-1]["answer"] == "fine now"


def test_messages_sent_while_a_clinic_request_waits_are_kept_for_later(host, fake_gemini):
    hello(host)
    fake_gemini.call("get_readiness_gaps", {"only_gaps": True})
    fake_gemini.text("done 1")
    host.send({"type": "ask", "question": "q"})
    get = host.until("clinic_get")[-1]
    host.send({"type": "new_chat"})                           # arrives while the tool waits
    host.send({"type": "clinic_result", "id": get["id"], **clinic(get["path"])})
    msgs = host.until("cleared")
    assert [m["type"] for m in msgs].index("done") < len(msgs) - 1   # the question finished first


def test_export_log_writes_three_files(host, fake_gemini, host_env):
    hello(host)
    host.send({"type": "export_log"})
    assert "Nothing to export" in host.until("error")[-1]["message"]
    fake_gemini.text("answer")
    host.send({"type": "ask", "question": "q"})
    host.until("done")
    host.send({"type": "export_log", "name": "my run/../x"})
    saved = host.until("saved")[-1]
    assert saved["paths"] == [f"Downloads/clinic-agent/logs/myrun..x.{ext}" for ext in ("md", "json", "trace.jsonl")]
    folder = Path(host_env["HOME"]) / "Downloads" / "clinic-agent" / "logs"
    assert "✅ Final answer" in (folder / "myrun..x.md").read_text()
    assert len((folder / "myrun..x.trace.jsonl").read_text().splitlines()) == 3


def test_unknown_messages_are_answered_not_fatal(host):
    host.send({"type": "dance"})
    assert host.until("error")[-1]["message"] == "Unknown message type 'dance'."
    hello(host)


def test_nothing_but_frames_ever_reaches_stdout(host_env, fake_gemini):
    """A stray print() in the host goes to stderr, not into the protocol."""
    code = (
        "from clinic_agent import host\n"
        "orig = host.Host.dispatch\n"
        "def noisy(self, m):\n"
        "    print('STRAY PRINT')\n"
        "    return orig(self, m)\n"
        "host.Host.dispatch = noisy\n"
        "host.main()\n"
    )
    fake_gemini.text("hi")
    frames = encode({"type": "hello", "api_key": "k"}) + encode({"type": "ask", "question": "q"})
    import os
    r = subprocess.run([sys.executable, "-c", code], input=frames, capture_output=True, cwd=ROOT, env={**os.environ, **host_env}, timeout=20)
    out = r.stdout
    kinds = []
    while out:
        (n,) = struct.unpack("=I", out[:4])
        kinds.append(json.loads(out[4:4 + n])["type"])
        out = out[4 + n:]
    assert kinds[0] == "ready" and kinds[-1] == "done"
    assert b"STRAY PRINT" in r.stderr
    assert r.returncode == 0
    assert (Path(host_env["CLINIC_AGENT_TRACE"]).parent / "host.log").exists()   # logging goes next to the trace


def test_the_host_exits_when_chrome_closes_the_connection(host):
    rest, _ = host.close()
    assert host.p.returncode == 0


def test_the_key_can_come_from_dot_env(host_env, fake_gemini, tmp_path):
    env_file = tmp_path / "keys.env"
    env_file.write_text("GEMINI_API_KEY=AIzaFROMDOTENV\nGEMINI_MODEL=gemini-2.5-pro\n")
    h = HostProcess({**host_env, "CLINIC_AGENT_ENV_FILE": str(env_file)})
    try:
        h.send({"type": "hello", "api_key": "", "model": "", "clinic_url": "http://127.0.0.1:8795"})
        ready = h.until("ready")[-1]
        assert (ready["key_from"], ready["model"], ready["keys_in_env"]) == (".env", "gemini-2.5-pro", {"gemini": True, "openrouter": False})
        assert "AIzaFROMDOTENV" not in json.dumps(ready)   # the panel learns where the key is, never the key
        fake_gemini.text("ok")
        h.send({"type": "ask", "question": "q"})
        assert h.until("done")[-1]["answer"] == "ok"
        assert fake_gemini.requests[0]["key"] == "AIzaFROMDOTENV"
        assert fake_gemini.requests[0]["path"].endswith("/models/gemini-2.5-pro:generateContent")
    finally:
        h.close()


def test_a_whole_question_through_openrouter(host, fake_gemini, host_env):
    host.send({"type": "hello", "provider": "openrouter", "api_key": "sk-or-v1-TESTKEY", "model": "openai/gpt-4o-mini",
               "clinic_url": "http://127.0.0.1:8795"})
    ready = host.until("ready")[-1]
    assert (ready["provider"], ready["provider_label"], ready["key_from"]) == ("openrouter", "OpenRouter", "Settings")
    fake_gemini.call("get_readiness_gaps", {"only_gaps": True}, text="Reading the checklist.")
    fake_gemini.text("Rule 6 is not ready.")
    host.send({"type": "ask", "question": "Which rules are not ready?"})
    msgs = host.until("done", answer=clinic)
    tools = [m["step"]["name"] for m in msgs if m["type"] == "step" and m["step"]["kind"] == "tool_call"]
    assert tools == ["get_readiness_gaps"] and msgs[-1]["answer"] == "Rule 6 is not ready."
    first, second = fake_gemini.requests
    assert first["path"] == "/api/v1/chat/completions" and first["authorization"] == "Bearer sk-or-v1-TESTKEY"
    assert first["body"]["model"] == "openai/gpt-4o-mini"
    assert [m["role"] for m in second["body"]["messages"]] == ["system", "user", "assistant", "tool"]
    assert json.loads(second["body"]["messages"][3]["content"])["data"]["rules"][0]["owner"] == "Dr Rao"
    trace = read_all(host_env["CLINIC_AGENT_TRACE"])
    assert {e.get("provider") for e in trace if e["phase"] == "request"} == {"openrouter"}
    assert "TESTKEY" not in Path(host_env["CLINIC_AGENT_TRACE"]).read_text()


def test_switching_provider_starts_a_new_chat(host, fake_gemini):
    hello(host)
    fake_gemini.text("one")
    host.send({"type": "ask", "question": "q1"})
    host.until("done")
    host.send({"type": "hello", "provider": "openrouter", "api_key": "sk-or-x", "clinic_url": "http://127.0.0.1:8795"})
    msgs = host.until("ready")
    assert msgs[0]["type"] == "cleared" and msgs[0]["why"] == "Switched to OpenRouter: new chat."
    fake_gemini.text("two")
    host.send({"type": "ask", "question": "q2"})
    host.until("done")
    assert len(fake_gemini.requests[1]["body"]["messages"]) == 2   # system + q2: the Gemini history is gone


def test_an_unknown_provider_is_reported(host):
    host.send({"type": "hello", "provider": "claude"})
    assert "Unknown LLM provider" in host.until("error")[-1]["message"]
