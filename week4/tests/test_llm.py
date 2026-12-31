"""The Gemini call: the request body, reply parsing, retries, errors, and what it traces."""

import json

import pytest

from clinic_agent.llm import Call, GeminiLLM, LLMError, tool_results_turn
from clinic_agent.trace import Tracer, read_all

OK = {
    "candidates": [{
        "content": {"role": "model", "parts": [
            {"text": "Let me check.", "thought": True},
            {"text": "Checking readiness."},
            {"functionCall": {"name": "get_readiness_gaps", "args": {"only_gaps": True}}, "thoughtSignature": "sig=="},
        ]},
        "finishReason": "STOP",
    }],
    "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 10, "thoughtsTokenCount": 5, "totalTokenCount": 115},
}


class FakePost:
    def __init__(self, answers):
        self.answers = list(answers)
        self.sent = []

    def __call__(self, url, headers, body):
        self.sent.append((url, headers, json.loads(body)))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        status, payload = a
        return status, payload if isinstance(payload, bytes) else json.dumps(payload).encode()


def test_the_request_body():
    post = FakePost([(200, OK)])
    llm = GeminiLLM("KEY123", "gemini-2.5-flash", post=post)
    llm(system="SYS", contents=[{"role": "user", "parts": [{"text": "q"}]}], tools=[{"name": "t", "description": "d", "parameters": {}}])
    url, headers, body = post.sent[0]
    assert url.endswith("/models/gemini-2.5-flash:generateContent")
    assert headers == {"content-type": "application/json", "x-goog-api-key": "KEY123"}
    assert body["systemInstruction"] == {"parts": [{"text": "SYS"}]}
    assert body["tools"] == [{"functionDeclarations": [{"name": "t", "description": "d", "parameters": {}}]}]
    assert body["generationConfig"]["temperature"] == 0
    assert body["generationConfig"]["thinkingConfig"] == {"includeThoughts": True}


def test_the_reply_is_parsed_and_kept_exactly():
    llm = GeminiLLM("k", post=FakePost([(200, OK)]))
    r = llm(system="", contents=[], tools=[])
    assert r.text == "Checking readiness."
    assert r.thoughts == ["Let me check."]
    assert r.calls == [Call(name="get_readiness_gaps", args={"only_gaps": True})]
    assert r.content["parts"][2]["thoughtSignature"] == "sig=="   # sent back unchanged
    assert r.finish_reason == "STOP" and r.usage["totalTokenCount"] == 115


def test_a_reply_with_no_parts_or_args():
    llm = GeminiLLM("k", post=FakePost([(200, {"candidates": [{"content": {"parts": [{"functionCall": {"name": "x"}}]}}]})]))
    r = llm(system="", contents=[], tools=[])
    assert r.calls == [Call(name="x", args={})] and r.content["role"] == "model"
    r = GeminiLLM("k", post=FakePost([(200, {"candidates": []})]))(system="", contents=[], tools=[])
    assert (r.text, r.calls, r.content) == ("", [], {"role": "model", "parts": []})


@pytest.mark.parametrize("status", [429, 503])
def test_busy_answers_are_retried_with_growing_waits(status):
    waits = []
    post = FakePost([(status, {"error": {"message": "busy"}}), (status, {}), (200, OK)])
    r = GeminiLLM("k", post=post, wait=waits.append)(system="", contents=[], tools=[])
    assert r.text == "Checking readiness."
    assert waits == [8, 16]
    assert len(post.sent) == 3


def test_retries_give_up_after_four_attempts():
    post = FakePost([(429, {"error": {"message": "quota"}})] * 4)
    with pytest.raises(LLMError, match="HTTP 429: quota"):
        GeminiLLM("k", post=post, wait=lambda s: None)(system="", contents=[], tools=[])
    assert len(post.sent) == 4


@pytest.mark.parametrize("answer, message", [
    ((400, {"error": {"message": "API key not valid"}}), "HTTP 400: API key not valid"),
    ((500, b"<html>oops"), "HTTP 500: no details"),
    ((200, b"not json"), "HTTP 200: no details"),
    (OSError("Name or service not known"), "Couldn't reach Gemini"),
])
def test_errors_are_explained(answer, message):
    with pytest.raises(LLMError, match=message):
        GeminiLLM("k", post=FakePost([answer]))(system="", contents=[], tools=[])


def test_no_key():
    with pytest.raises(LLMError, match="No Gemini API key.*Settings"):
        GeminiLLM("")


def test_tool_results_turn():
    turn = tool_results_turn([(Call("a", {}, id="1"), {"ok": True}), (Call("b", {}), {"ok": False, "error": "e"})])
    assert turn == {"role": "user", "parts": [
        {"functionResponse": {"id": "1", "name": "a", "response": {"ok": True}}},
        {"functionResponse": {"name": "b", "response": {"ok": False, "error": "e"}}},
    ]}


def test_every_attempt_is_traced_with_the_key_redacted(tmp_path):
    tracer = Tracer(tmp_path / "t.jsonl", "run-1")
    post = FakePost([(503, {"error": {"message": "busy"}}), (200, OK)])
    GeminiLLM("AIzaSyVERYSECRET", post=post, wait=lambda s: None, tracer=tracer)(
        system="S", contents=[{"role": "user", "parts": [{"text": "q"}]}], tools=[], call=1)
    entries = read_all(tmp_path / "t.jsonl")
    assert [(e["phase"], e.get("attempt")) for e in entries] == [("request", 1), ("response", 1), ("retry", 2), ("request", 2), ("response", 2)]
    assert all(e["run"] == "run-1" and e.get("call", 1) == 1 for e in entries)
    assert entries[0]["headers"]["x-goog-api-key"] == "AIza…redacted"
    assert entries[0]["body"]["contents"] == [{"role": "user", "parts": [{"text": "q"}]}]
    assert entries[1]["status"] == 503 and entries[2]["wait_s"] == 8
    assert entries[4]["finish_reason"] == "STOP" and entries[4]["usage"]["totalTokenCount"] == 115
    assert "VERYSECRET" not in (tmp_path / "t.jsonl").read_text()


def test_a_network_failure_is_traced(tmp_path):
    tracer = Tracer(tmp_path / "t.jsonl")
    with pytest.raises(LLMError):
        GeminiLLM("k", post=FakePost([OSError("down")]), tracer=tracer)(system="", contents=[], tools=[], call=3)
    assert read_all(tmp_path / "t.jsonl")[-1]["phase"] == "failure"


# ---- OpenRouter (OpenAI's chat completions format) ------------------------------------------

from clinic_agent.config import LLMSettings  # noqa: E402
from clinic_agent.llm import OpenRouterLLM, make_llm  # noqa: E402

OR_CALL = {
    "choices": [{
        "message": {"role": "assistant", "content": "Checking readiness.", "reasoning": "I need the checklist.",
                    "tool_calls": [{"id": "call_1", "type": "function",
                                    "function": {"name": "get_readiness_gaps", "arguments": '{"only_gaps": true}'}}],
                    "reasoning_details": [{"type": "reasoning.encrypted", "data": "x"}]},
        "finish_reason": "tool_calls",
    }],
    "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
}


def test_openrouter_request_body():
    post = FakePost([(200, OR_CALL)])
    tools = [{"name": "t", "description": "d", "parameters": {"type": "object", "properties": {}}}]
    OpenRouterLLM("sk-or-KEY", "openai/gpt-4o-mini", post=post)(system="SYS", contents=[{"role": "user", "content": "q"}], tools=tools)
    url, headers, body = post.sent[0]
    assert url == "https://openrouter.ai/api/v1/chat/completions"
    assert headers == {"content-type": "application/json", "authorization": "Bearer sk-or-KEY"}
    assert body["model"] == "openai/gpt-4o-mini"
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "q"}]
    assert body["tools"] == [{"type": "function", "function": tools[0]}]
    assert body["temperature"] == 0


def test_openrouter_reply_is_parsed():
    r = OpenRouterLLM("k", post=FakePost([(200, OR_CALL)]))(system="", contents=[], tools=[])
    assert r.text == "Checking readiness."
    assert r.thoughts == ["I need the checklist."]
    assert r.calls == [Call(name="get_readiness_gaps", args={"only_gaps": True}, id="call_1")]
    assert r.content == {"role": "assistant", "content": "Checking readiness.", "tool_calls": OR_CALL["choices"][0]["message"]["tool_calls"],
                         "reasoning_details": [{"type": "reasoning.encrypted", "data": "x"}]}
    assert r.finish_reason == "tool_calls" and r.usage["total_tokens"] == 110


@pytest.mark.parametrize("arguments, args", [("", {}), ("not json", {}), ('["a list"]', {}), ('{"kind": "both"}', {"kind": "both"})])
def test_openrouter_tool_arguments(arguments, args):
    reply = {"choices": [{"message": {"role": "assistant", "content": None,
                                      "tool_calls": [{"id": "c", "type": "function", "function": {"name": "x", "arguments": arguments}}]}}]}
    r = OpenRouterLLM("k", post=FakePost([(200, reply)]))(system="", contents=[], tools=[])
    assert r.calls[0].args == args and r.content["content"] == ""


def test_openrouter_text_only_and_content_parts():
    reply = {"choices": [{"message": {"role": "assistant", "content": [{"type": "text", "text": "Hello"}]}, "finish_reason": "stop"}]}
    r = OpenRouterLLM("k", post=FakePost([(200, reply)]))(system="", contents=[], tools=[])
    assert (r.text, r.calls, r.thoughts) == ("Hello", [], [])


def test_openrouter_errors():
    with pytest.raises(LLMError, match="OpenRouter: Provider returned error"):
        OpenRouterLLM("k", post=FakePost([(200, {"error": {"message": "Provider returned error", "code": 502}})]))(system="", contents=[], tools=[])
    with pytest.raises(LLMError, match="OpenRouter answered HTTP 401: No auth credentials found"):
        OpenRouterLLM("k", post=FakePost([(401, {"error": {"message": "No auth credentials found"}})]))(system="", contents=[], tools=[])
    with pytest.raises(LLMError, match="Couldn't reach OpenRouter"):
        OpenRouterLLM("k", post=FakePost([OSError("down")]))(system="", contents=[], tools=[])


@pytest.mark.parametrize("status", [429, 502, 503])
def test_openrouter_busy_answers_are_retried(status):
    waits = []
    post = FakePost([(status, {"error": {"message": "busy"}}), (200, OR_CALL)])
    assert OpenRouterLLM("k", post=post, wait=waits.append)(system="", contents=[], tools=[]).calls
    assert waits == [8]


def test_openrouter_turns():
    assert OpenRouterLLM.user_turn("q") == {"role": "user", "content": "q"}
    msgs = OpenRouterLLM.tool_result_messages([(Call("a", {}, id="call_1"), {"ok": True, "data": "₹"}), (Call("b", {}), {"ok": False})])
    assert msgs == [
        {"role": "tool", "tool_call_id": "call_1", "name": "a", "content": '{"ok": true, "data": "₹"}'},
        {"role": "tool", "tool_call_id": "b", "name": "b", "content": '{"ok": false}'},
    ]


def test_no_openrouter_key_says_where_to_put_it():
    with pytest.raises(LLMError, match=r"No OpenRouter API key\. Put OPENROUTER_API_KEY in week4/\.env, or add it in Settings .*openrouter\.ai/keys"):
        OpenRouterLLM("")


def test_make_llm_picks_the_provider():
    g = make_llm(LLMSettings("gemini", "k", "gemini-2.5-pro"))
    o = make_llm(LLMSettings("openrouter", "k", "openai/gpt-4o-mini"))
    assert isinstance(g, GeminiLLM) and g.url.endswith("/models/gemini-2.5-pro:generateContent")
    assert isinstance(o, OpenRouterLLM) and o.model == "openai/gpt-4o-mini"


def test_openrouter_trace_counts_the_history_not_the_system_prompt(tmp_path):
    tracer = Tracer(tmp_path / "t.jsonl", "or")
    OpenRouterLLM("sk-or-v1-SECRETSECRET", post=FakePost([(200, OR_CALL)]), tracer=tracer)(
        system="S", contents=[{"role": "user", "content": "q"}], tools=[], call=1)
    req, res = read_all(tmp_path / "t.jsonl")
    assert (req["provider"], req["history_items"], req["new_items"]) == ("openrouter", 1, 1)
    assert req["headers"]["authorization"] == "Bearer sk-o…redacted"
    assert res["finish_reason"] == "tool_calls" and res["usage"]["total_tokens"] == 110
    assert "SECRETSECRET" not in (tmp_path / "t.jsonl").read_text()


def _quota(quota: str, delay: str) -> bytes:
    return json.dumps({"error": {"message": "quota", "details": [{"violations": [{"quotaId": quota}]}, {"retryDelay": delay}]}}).encode()


def test_the_wait_is_as_long_as_gemini_asks():
    answers = [(429, _quota("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "41.2s")), (429, _quota("x", "9999s")), (429, b'{"error": "odd"}'),
               (200, b'{"candidates": [{"content": {"parts": [{"text": "hi"}]}}]}')]
    waits = []
    assert GeminiLLM("k", post=lambda *a: answers.pop(0), wait=waits.append)(system="s", contents=[], tools=[]).text == "hi"
    assert waits == [43, 65, 24]


def test_the_limit_for_the_day_is_said_at_once():
    waits = []
    with pytest.raises(LLMError, match="limit for today is used up"):
        GeminiLLM("k", post=lambda *a: (429, _quota("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "30s")), wait=waits.append)(system="s", contents=[], tools=[])
    assert waits == []
