"""Conversation logs: Markdown to read, JSON with the exact history, and the raw LLM trace."""

from __future__ import annotations

import json
from pathlib import Path


def _json_block(value) -> str:
    return "```json\n" + json.dumps(value, indent=2, ensure_ascii=False) + "\n```"


def steps_to_markdown(steps: list[dict], meta: dict | None = None) -> str:
    """Every question, LLM call, thought, reasoning step, tool call, result and answer, in order."""
    meta = meta or {}
    out: list[str] = []
    if meta.get("title"):
        out += [f"# {meta['title']}", ""]
    if meta.get("model"):
        out.append(f"Model: `{meta['model']}`  ")
    if meta.get("at"):
        out.append(f"Run at: {meta['at']}  ")
    if meta.get("clinic"):
        out.append(f"Clinic app: {meta['clinic']}  ")
    if meta.get("server"):
        out.append(f"MCP server: {meta['server']}  ")
    if meta.get("trace"):
        out.append(f"Raw LLM requests and responses: [{meta['trace']}]({meta['trace']})")
    out.append("")
    for s in steps:
        k = s["kind"]
        if k == "question":
            out += ["## 🧑 Question", "", s["text"], ""]
        elif k == "llm_call":
            n = s["history_items"]
            out += [f"### LLM call {s['n']} (sent the whole history: {n} {'item' if n == 1 else 'items'})", ""]
        elif k == "thought":
            out += [f"💭 **Thinking:** {' '.join(s['text'].split())}", ""]
        elif k == "reasoning":
            out += [f"🤖 **LLM:** {s['text']}", ""]
        elif k == "tool_call":
            out += [f"🔧 **Tool call:** `{s['name']}`", "", _json_block(s["args"]), ""]
        elif k == "tool_result":
            state = "ok" if s["result"].get("ok") else "error"
            out += [f"📦 **Tool result** (`{s['name']}`, {state})", "", _json_block(s["result"]), ""]
        elif k == "watch":
            out += [f"⏱ **Deadline watch** (no LLM call): {s['text']}", ""]
        elif k == "approval":
            out += [f"{'👍' if s.get('ok') else '✋'} **Approval:** {s['text']}", ""]
        elif k == "waiting":
            out += [f"⏳ {s['text']}", ""]
        elif k == "ui":
            out += [f"📊 **Dashboard:** {s['text']}", ""]
        elif k == "ui_change":
            out += [f"🖱 **Changed on the dashboard** (no LLM call): {s['text']}", ""]
        elif k == "answer":
            out += ["### ✅ Final answer", "", s["text"], ""]
        elif k in ("stopped", "error"):
            out += [f"### ⚠️ {s['text']}", ""]
    return "\n".join(out)


def tools_used(steps: list[dict]) -> list[str]:
    """The tools called, in order (with repeats), for the README's table."""
    return [s["name"] for s in steps if s["kind"] == "tool_call"]


def write_logs(folder: Path | str, name: str, *, steps: list[dict], contents: list, meta: dict,
               trace_entries: list[dict]) -> list[Path]:
    """Writes NAME.md, NAME.json and NAME.trace.jsonl; returns the paths."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    md, js, tr = folder / f"{name}.md", folder / f"{name}.json", folder / f"{name}.trace.jsonl"
    md.write_text(steps_to_markdown(steps, {**meta, "trace": tr.name}), encoding="utf-8")
    js.write_text(json.dumps({**meta, "tools_used": tools_used(steps), "steps": steps, "contents": contents},
                             indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tr.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in trace_entries), encoding="utf-8")
    return [md, js, tr]
