"""The LLM console in a terminal: every request sent to the LLM (Gemini or OpenRouter) and every response, live.

    python -m clinic_agent.console            follow the trace from now on
    python -m clinic_agent.console --all      show what is already there too
    python -m clinic_agent.console --full     print whole bodies instead of the new parts

It reads the same trace file as the console window (see trace.py).
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
import threading

from . import trace as tracing

_C = {"dim": "2", "bold": "1", "blue": "34", "green": "32", "yellow": "33", "red": "31", "magenta": "35", "cyan": "36"}


class Painter:
    def __init__(self, color: bool):
        self.color = color

    def __call__(self, text: str, *styles: str) -> str:
        if not self.color or not styles:
            return text
        return "\033[" + ";".join(_C[s] for s in styles) + "m" + text + "\033[0m"


def _json(value, limit: int | None) -> str:
    text = json.dumps(value, indent=2, ensure_ascii=False)
    lines = text.splitlines()
    if limit and len(lines) > limit:
        lines = lines[:limit] + [f"… {len(text.splitlines()) - limit} more lines (--full shows everything)"]
    return "\n".join(lines)


def _indent(text: str, prefix: str = "     ") -> str:
    return textwrap.indent(text, prefix)


def _time(entry: dict) -> str:
    return (entry.get("at") or "")[11:19]


def render(entry: dict, *, color: bool = False, full: bool = False) -> str:
    """One trace entry as terminal text."""
    p = Painter(color)
    phase = entry.get("phase")
    limit = None if full else 40
    if phase == "question":
        return p(f"\n── {entry.get('run')} · question ──", "bold", "cyan") + "\n" + _indent(entry.get("question", ""), "   ")
    if phase == "request":
        n, new = entry.get("history_items", 0), entry.get("new_items", 0)
        provider = f"{entry['provider']} · " if entry.get("provider") not in (None, "gemini") else ""
        head = (f"➡️  Request #{entry.get('call')} · {_time(entry)} · {n} history item{'s' if n != 1 else ''} "
                f"({new} new) · {entry.get('bytes', 0) / 1024:.1f} KB · {provider}{entry.get('model')}")
        if entry.get("attempt", 1) > 1:
            head += f" · attempt {entry['attempt']}"
        body = entry.get("body") or {}
        if isinstance(body.get("messages"), list):   # OpenRouter (OpenAI format): the system prompt is messages[0]
            contents = [m for m in body["messages"] if m.get("role") != "system"]
            tool_names = [(t.get("function") or {}).get("name") for t in body.get("tools") or []]
        else:                                         # Gemini
            contents = body.get("contents") or []
            tool_names = [t.get("name") for t in ((body.get("tools") or [{}])[0].get("functionDeclarations") or [])]
        if full:
            shown = _json(body, None)
        else:
            parts = []
            if entry.get("call") == 1 and entry.get("attempt", 1) == 1:
                parts.append(f"tools: {', '.join(str(t) for t in tool_names)}")
            older = len(contents) - new
            if older > 0:
                parts.append(f"… {older} earlier item{'s' if older != 1 else ''} (sent again, as every time)")
            for item in contents[len(contents) - new:] if new else []:
                parts.append("+ " + _json(item, limit).replace("\n", "\n  "))
            shown = "\n".join(parts)
        return p(head, "bold", "blue") + "\n" + _indent(shown)
    if phase == "response":
        status = entry.get("status")
        usage = entry.get("usage") or {}
        tokens = usage.get("total_tokens") or sum(v for k, v in usage.items() if k.endswith("TokenCount") and k != "totalTokenCount" and isinstance(v, int))
        head = (f"⬅️  Response #{entry.get('call')} · {status} · {entry.get('ms', 0) / 1000:.1f} s"
                f"{f' · {tokens:,} tokens' if tokens else ''}{f' · ' + entry['finish_reason'] if entry.get('finish_reason') else ''}")
        body = entry.get("body")
        if full or not isinstance(body, dict) or status != 200:
            return p(head, "bold", "green" if status == 200 else "red") + "\n" + _indent(_json(body, limit))
        lines = []
        msg = ((body.get("choices") or [{}])[0] or {}).get("message") or {}
        if isinstance(msg.get("reasoning"), str) and msg["reasoning"].strip():   # OpenRouter
            lines.append(p("💭 " + " ".join(msg["reasoning"].split())[:400], "magenta"))
        if isinstance(msg.get("content"), str) and msg["content"].strip():
            lines.append("🤖 " + msg["content"].strip())
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            lines.append(p(f"🔧 tool_call {fn.get('name')} {fn.get('arguments') or ''}", "yellow"))
        for part in (((body.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []):   # Gemini
            if part.get("thought") and part.get("text"):
                lines.append(p("💭 " + " ".join(part["text"].split())[:400], "magenta"))
            elif part.get("functionCall"):
                fc = part["functionCall"]
                lines.append(p(f"🔧 functionCall {fc.get('name')} {json.dumps(fc.get('args') or {}, ensure_ascii=False)}", "yellow"))
            elif part.get("text"):
                lines.append("🤖 " + part["text"].strip())
        return p(head, "bold", "green") + "\n" + _indent("\n".join(lines) or "(empty reply)")
    if phase == "retry":
        return p(f"⏳ {entry.get('status')} · waiting {entry.get('wait_s')} s · attempt {entry.get('attempt')}", "yellow")
    if phase == "failure":
        return p(f"❌ Failed (call {entry.get('call')}): {entry.get('message')}", "red", "bold")
    return p(json.dumps(entry, ensure_ascii=False)[:300], "dim")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The LLM console: raw LLM requests and responses, live.")
    ap.add_argument("--all", action="store_true", help="show what is already in the trace, then follow it")
    ap.add_argument("--full", action="store_true", help="print whole request and response bodies")
    ap.add_argument("--run", help="only this run (a log name such as example-5)")
    ap.add_argument("--trace", help="the trace file (default: %(default)s)", default=str(tracing.default_path()))
    ap.add_argument("--no-color", action="store_true")
    a = ap.parse_args(argv)
    color = sys.stdout.isatty() and not a.no_color
    print(Painter(color)(f"LLM console · trace: {a.trace} · Ctrl+C to stop", "dim"), flush=True)
    stop = threading.Event()
    try:
        for _, entry in tracing.follow(a.trace, from_start=a.all, stop=stop):
            if a.run and entry.get("run") != a.run:
                continue
            print(render(entry, color=color, full=a.full), flush=True)
    except KeyboardInterrupt:
        stop.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
