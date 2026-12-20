"""The exported logs: Markdown for every kind of step, JSON with the exact history, the raw trace."""

import json

from clinic_agent.logs import steps_to_markdown, tools_used, write_logs

STEPS = [
    {"kind": "question", "text": "Q?"},
    {"kind": "llm_call", "n": 1, "history_items": 1},
    {"kind": "thought", "n": 1, "text": "Think\n  about it"},
    {"kind": "reasoning", "n": 1, "text": "Checking."},
    {"kind": "tool_call", "n": 1, "name": "deadline_calculator", "args": {"rule": "cert_in_6h"}},
    {"kind": "tool_result", "n": 1, "name": "deadline_calculator", "result": {"ok": False, "error": "start must be…"}},
    {"kind": "llm_call", "n": 2, "history_items": 3},
    {"kind": "answer", "n": 2, "text": "Due at **15:40** IST."},
    {"kind": "stopped", "text": "Stopped after 10 LLM calls."},
    {"kind": "error", "text": "Gemini answered HTTP 400"},
]


def test_markdown_has_a_section_for_every_kind_of_step():
    md = steps_to_markdown(STEPS, {"title": "T", "model": "m", "at": "now", "clinic": "c", "trace": "x.trace.jsonl"})
    for expected in ["# T", "Model: `m`", "## 🧑 Question", "### LLM call 1 (sent the whole history: 1 item)",
                     "### LLM call 2 (sent the whole history: 3 items)", "💭 **Thinking:** Think about it", "🤖 **LLM:** Checking.",
                     "🔧 **Tool call:** `deadline_calculator`", '"rule": "cert_in_6h"', "📦 **Tool result** (`deadline_calculator`, error)",
                     "### ✅ Final answer", "Due at **15:40** IST.", "### ⚠️ Stopped after 10 LLM calls.", "### ⚠️ Gemini answered HTTP 400",
                     "[x.trace.jsonl](x.trace.jsonl)"]:
        assert expected in md, expected


def test_tools_used_keeps_order_and_repeats():
    steps = [{"kind": "tool_call", "name": n} for n in ["a", "b", "a"]] + [{"kind": "answer"}]
    assert tools_used(steps) == ["a", "b", "a"]


def test_write_logs(tmp_path):
    contents = [{"role": "user", "parts": [{"text": "Q?"}]}]
    trace = [{"phase": "request", "call": 1}, {"phase": "response", "call": 1}]
    paths = write_logs(tmp_path / "logs", "example-1", steps=STEPS, contents=contents, meta={"title": "T", "model": "m"}, trace_entries=trace)
    assert [p.name for p in paths] == ["example-1.md", "example-1.json", "example-1.trace.jsonl"]
    data = json.loads(paths[1].read_text())
    assert data["contents"] == contents and data["tools_used"] == ["deadline_calculator"] and data["model"] == "m"
    assert [json.loads(line) for line in paths[2].read_text().splitlines()] == trace
    assert "example-1.trace.jsonl" in paths[0].read_text()
