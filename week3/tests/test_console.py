"""The LLM console: the host in console mode (what the console window uses) and the terminal console."""

import json

import pytest

from clinic_agent.console import render
from clinic_agent.messaging import FIT_BYTES
from clinic_agent.trace import Tracer
from conftest import HostProcess


@pytest.fixture
def console(host_env):
    Tracer(host_env["CLINIC_AGENT_TRACE"], "earlier").question("an earlier question")
    h = HostProcess(host_env)
    yield h
    if h.p.poll() is None:
        h.p.kill()


def test_console_mode_replays_then_streams_new_entries(console, host_env):
    console.send({"type": "hello", "mode": "console", "from": "start"})
    assert console.recv()["type"] == "console_ready"
    first = console.recv()
    assert (first["type"], first["line"], first["entry"]["question"]) == ("llm_trace", 1, "an earlier question")
    tracer = Tracer(host_env["CLINIC_AGENT_TRACE"], "example-5")
    tracer.request(call=1, attempt=1, model="m", url="u", headers={"x-goog-api-key": "AIzaSECRET"}, body={"contents": [{"role": "user"}]})
    m = console.recv()
    assert m["line"] == 2 and m["entry"]["run"] == "example-5" and m["entry"]["phase"] == "request"
    assert m["entry"]["headers"]["x-goog-api-key"] == "AIza…redacted"


def test_console_from_now_skips_what_is_there(console, host_env):
    console.send({"type": "hello", "mode": "console", "from": "now"})
    assert console.recv()["type"] == "console_ready"
    Tracer(host_env["CLINIC_AGENT_TRACE"], "later").question("new")
    m = console.recv()
    assert (m["line"], m["entry"]["question"]) == (2, "new")


def test_a_huge_entry_is_cut_with_a_pointer_to_its_line(console, host_env):
    console.send({"type": "hello", "mode": "console", "from": "now"})
    console.recv()
    Tracer(host_env["CLINIC_AGENT_TRACE"]).request(call=1, attempt=1, model="m", url="u", headers={},
                                                   body={"contents": [{"text": "x" * (FIT_BYTES + 100)}]})
    m = console.recv()
    assert m["entry"]["body"]["truncated"] is True
    assert m["entry"]["body"]["note"] == "full entry in llm-trace.jsonl, line 2"


def test_clear_trace_empties_the_file_and_streaming_restarts(console, host_env):
    console.send({"type": "hello", "mode": "console", "from": "start"})
    console.recv(), console.recv()
    console.send({"type": "clear_trace"})
    assert console.until("trace_cleared")
    with open(host_env["CLINIC_AGENT_TRACE"]) as f:
        assert f.read() == ""
    Tracer(host_env["CLINIC_AGENT_TRACE"], "after").question("fresh")
    m = console.recv()
    assert (m["line"], m["entry"]["question"]) == (1, "fresh")


def test_the_console_host_exits_when_the_window_closes(console):
    console.send({"type": "hello", "mode": "console"})
    console.recv()
    console.close()
    assert console.p.returncode == 0


# ---- The terminal console (a snapshot of a fixed sample trace) ----------------------------

SAMPLE = [
    {"run": "example-5", "at": "2026-12-20T10:02:11.000+05:30", "phase": "question", "question": "Why are we not ready for Rule 6?"},
    {"run": "example-5", "at": "2026-12-20T10:02:11.100+05:30", "phase": "request", "call": 1, "attempt": 1, "model": "gemini-2.5-flash",
     "history_items": 1, "new_items": 1, "bytes": 5324,
     "body": {"contents": [{"role": "user", "parts": [{"text": "Why are we not ready for Rule 6?"}]}],
              "tools": [{"functionDeclarations": [{"name": "get_readiness_gaps"}, {"name": "get_security_checklist"}]}]}},
    {"run": "example-5", "at": "2026-12-20T10:02:13.240+05:30", "phase": "response", "call": 1, "attempt": 1, "status": 200, "ms": 2140,
     "finish_reason": "STOP", "usage": {"promptTokenCount": 3120, "candidatesTokenCount": 84, "thoughtsTokenCount": 210, "totalTokenCount": 3414},
     "body": {"candidates": [{"content": {"role": "model", "parts": [
         {"text": "I need the checklist.", "thought": True},
         {"text": "Reading the security checklist."},
         {"functionCall": {"name": "get_security_checklist", "args": {"only_open": True}}}]}}]}},
    {"run": "example-5", "at": "2026-12-20T10:02:14.000+05:30", "phase": "retry", "call": 2, "attempt": 2, "status": 429, "wait_s": 8},
    {"run": "example-5", "at": "2026-12-20T10:02:22.000+05:30", "phase": "request", "call": 2, "attempt": 2, "model": "gemini-2.5-flash",
     "history_items": 3, "new_items": 0, "bytes": 7000, "body": {"contents": [{}, {}, {}]}},
    {"run": "example-5", "at": "2026-12-20T10:02:23.000+05:30", "phase": "failure", "call": 2, "attempt": 2, "message": "Couldn't reach Gemini (timed out)."},
]

EXPECTED = """
── example-5 · question ──
   Why are we not ready for Rule 6?
➡️  Request #1 · 10:02:11 · 1 history item (1 new) · 5.2 KB · gemini-2.5-flash
     tools: get_readiness_gaps, get_security_checklist
     + {
         "role": "user",
         "parts": [
           {
             "text": "Why are we not ready for Rule 6?"
           }
         ]
       }
⬅️  Response #1 · 200 · 2.1 s · 3,414 tokens · STOP
     💭 I need the checklist.
     🤖 Reading the security checklist.
     🔧 functionCall get_security_checklist {"only_open": true}
⏳ 429 · waiting 8 s · attempt 2
➡️  Request #2 · 10:02:22 · 3 history items (0 new) · 6.8 KB · gemini-2.5-flash · attempt 2
     … 3 earlier items (sent again, as every time)
❌ Failed (call 2): Couldn't reach Gemini (timed out)."""


def test_terminal_console_snapshot():
    assert "\n".join(render(e) for e in SAMPLE) == EXPECTED


def test_terminal_console_full_and_colour():
    full = render(SAMPLE[1], full=True)
    assert '"functionDeclarations"' in full
    assert render(SAMPLE[2], color=True).startswith("\033[1;32m⬅️  Response #1")
    bad = render({"phase": "response", "call": 1, "status": 400, "ms": 10, "body": {"error": {"message": "bad key"}}})
    assert "bad key" in bad and json.dumps("bad key") in bad


OPENROUTER_SAMPLE = [
    {"run": "or-run", "at": "2026-12-20T10:05:00.000+05:30", "phase": "request", "call": 2, "attempt": 1, "provider": "openrouter",
     "model": "openai/gpt-4o-mini", "history_items": 3, "new_items": 2, "bytes": 2048,
     "body": {"model": "openai/gpt-4o-mini", "messages": [
         {"role": "system", "content": "S"}, {"role": "user", "content": "q"},
         {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "get_readiness_gaps", "arguments": "{}"}}]},
         {"role": "tool", "tool_call_id": "c1", "name": "get_readiness_gaps", "content": "{\"ok\": true}"}],
         "tools": [{"type": "function", "function": {"name": "get_readiness_gaps"}}]}},
    {"run": "or-run", "at": "2026-12-20T10:05:01.500+05:30", "phase": "response", "call": 2, "attempt": 1, "status": 200, "ms": 1500,
     "finish_reason": "tool_calls", "usage": {"prompt_tokens": 900, "completion_tokens": 20, "total_tokens": 920},
     "body": {"choices": [{"message": {"role": "assistant", "content": "Now the penalty.", "reasoning": "Need the cap.",
                                       "tool_calls": [{"id": "c2", "type": "function", "function": {"name": "dpdp_penalty_lookup", "arguments": "{\"obligation\": \"other\"}"}}]},
                           "finish_reason": "tool_calls"}]}},
]

OPENROUTER_EXPECTED = """➡️  Request #2 · 10:05:00 · 3 history items (2 new) · 2.0 KB · openrouter · openai/gpt-4o-mini
     … 1 earlier item (sent again, as every time)
     + {
         "role": "assistant",
         "content": "",
         "tool_calls": [
           {
             "id": "c1",
             "type": "function",
             "function": {
               "name": "get_readiness_gaps",
               "arguments": "{}"
             }
           }
         ]
       }
     + {
         "role": "tool",
         "tool_call_id": "c1",
         "name": "get_readiness_gaps",
         "content": "{\\"ok\\": true}"
       }
⬅️  Response #2 · 200 · 1.5 s · 920 tokens · tool_calls
     💭 Need the cap.
     🤖 Now the penalty.
     🔧 tool_call dpdp_penalty_lookup {"obligation": "other"}"""


def test_terminal_console_openrouter_snapshot():
    assert "\n".join(render(e) for e in OPENROUTER_SAMPLE) == OPENROUTER_EXPECTED
