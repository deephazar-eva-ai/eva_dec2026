#!/usr/bin/env python3
"""Runs the same agent as the Chrome extension (same loop, tools, MCP server and LLM call) from the command line, and saves the logs.

    uv run python cli/run.py --example 1 --open          one prompt, and the dashboard in your browser
    uv run python cli/run.py --example all --fresh       all examples, on an empty register that is thrown away
    uv run python cli/run.py "Which tasks are overdue?"
    uv run python cli/run.py --log my-run "First question" ["Follow-up question" ...]

The LLM and its key come from week4/.env, or from week3/.env if week 4 has none (LLM_PROVIDER, GEMINI_API_KEY, OPENROUTER_API_KEY, ...).
With CLINIC_MCP_TOKEN there, --clinic http://127.0.0.1:8790 reads the real clinic app over MCP.
Without it, week 3's clinic tools need the clinic app: start `uv run python -m demo_clinic.server`, or add --demo, which has an MCP server of its own.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clinic_agent.clinic_mcp import ClinicMcp  # noqa: E402
from clinic_agent.clinic_view import ClinicView  # noqa: E402
from clinic_agent.config import PROVIDERS, clinic_mcp, llm_settings, tool_loading, why_not_connected  # noqa: E402
from clinic_agent.examples import EXAMPLES, by_number, run_questions  # noqa: E402
from clinic_agent.llm import LLMError, make_llm  # noqa: E402
from clinic_agent.mcp_tools import McpToolbox  # noqa: E402
from clinic_agent.trace import Tracer  # noqa: E402
from clinic_agent.ui_host import UiHost  # noqa: E402

SHOW = {"question": "🧑", "llm_call": "──", "thought": "💭", "reasoning": "🤖", "tool_call": "🔧", "tool_result": "📦", "answer": "✅", "stopped": "⚠️", "error": "⚠️",
        "approval": "👍", "waiting": "⏳", "ui": "📊", "ui_change": "🖱"}


def print_step(s: dict) -> None:
    k = s["kind"]
    if k == "llm_call":
        body = f"LLM call {s['n']} (history: {s['history_items']} items)"
    elif k == "tool_call":
        body = f"{s['name']} {json.dumps(s['args'], ensure_ascii=False)}"
    elif k == "tool_result":
        body = f"{s['name']} → {json.dumps(s['result'], ensure_ascii=False)[:300]}"
    else:
        body = s.get("text", "")
    print(f"{SHOW.get(k, '·')} {body}\n", flush=True)


def wait(seconds: float) -> None:
    print(f"⏳ The LLM is busy or its limit per minute is reached. Trying again in {seconds:.0f} seconds.\n", flush=True)
    time.sleep(seconds)


def ask_here(request: dict) -> dict:
    print(f"\n❓ The agent wants to run {request['tool']}" + (f" on {request['about']}" if request["about"] else ""))
    for k, v in request["args"].items():
        print(f"     {k}: {v}")
    try:
        answer = input("   Allow it? [y]es / [n]o" + ("" if request["destructive"] else " / [a]ll new tasks in this answer") + ": ").strip().lower()
    except EOFError:
        answer = "n"
    return {"ok": answer in ("y", "yes", "a", "all"), "all": answer in ("a", "all"), "reason": ""}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("questions", nargs="*")
    ap.add_argument("--example", help=f"example numbers (1-{len(EXAMPLES)}), such as 1 or 1,3, or all")
    ap.add_argument("--log", help="save logs/NAME.md, .json and .trace.jsonl")
    ap.add_argument("--approve", choices=["ask", "yes", "no"], help="what to answer when the agent wants to change something (default: ask; examples have their own answer)")
    ap.add_argument("--read-only", action="store_true", help="connect without the right to change anything")
    ap.add_argument("--open", action="store_true", help="open the dashboard in your browser and keep it running until Enter")
    ap.add_argument("--fresh", action="store_true", help="use an empty register in a temporary folder")
    ap.add_argument("--clinic", default="http://127.0.0.1:8795", help="the clinic app")
    ap.add_argument("--demo", action="store_true", help="start a demo clinic for this run, and read it over MCP")
    ap.add_argument("--all-tools", action="store_true", help="send every tool with every LLM call, instead of loading them when needed")
    ap.add_argument("--provider", choices=PROVIDERS)
    ap.add_argument("--model")
    a = ap.parse_args(argv)

    if bool(a.example) == bool(a.questions):
        ap.error("give --example N, or at least one question")
    try:
        chosen = llm_settings(a.provider, None, a.model)
        loading = "all" if a.all_tools else tool_loading()
        token = None if a.demo else clinic_mcp(a.clinic)
        todo = [] if not a.example else EXAMPLES if a.example == "all" else [by_number(int(n)) for n in a.example.split(",")]
    except (ValueError, KeyError) as e:
        ap.error(str(e))
    model = f"{chosen.label}: {chosen.model}"

    clinic = a.clinic.rstrip("/")
    if a.demo:
        from demo_clinic.mcp import DEMO_TOKEN
        from demo_clinic.server import make_server
        srv = make_server(0, quiet=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        clinic = f"http://127.0.0.1:{srv.server_address[1]}"
        token = (f"{clinic}/mcp", DEMO_TOKEN)

    folder = tempfile.TemporaryDirectory() if a.fresh else None
    failed = 0
    runs = [(e, e.questions, e.role, e.name) for e in todo] or [(None, tuple(a.questions), "owner", a.log)]
    for example, questions, role, name in runs:
        run = name or "cli"
        clinic_app = ClinicMcp(*token) if token else None
        mcp = McpToolbox(read_only=a.read_only or bool(example and example.read_only), data_dir=folder.name if folder else None)
        ui = UiHost(mcp, on_change=lambda n, args, ok, text: print(f"🖱 On the dashboard: {n} {json.dumps(args, ensure_ascii=False)} → {'ok' if ok else text}", flush=True),
                    on_message=lambda text: print(f"💬 From the dashboard: {text}", flush=True), fill=ClinicView(lambda c=clinic_app: c, lambda: why_not_connected(clinic)).fill)

        def show(tool, args, result):
            url = ui.show(tool, args, result)
            if a.open:
                webbrowser.open(url)

        how = a.approve or (example.approve if example else "ask")
        approve = ask_here if how == "ask" else lambda request: {"ok": how == "yes", "all": False, "reason": ""}
        tracer = Tracer(run=run)
        print(f"\n===== {run} · {model} · trace → {tracer.path} =====\n", flush=True)
        try:
            result = run_questions(questions, llm=make_llm(chosen, tracer=tracer, wait=wait), clinic_url=clinic, role=role, logs_dir=ROOT / "logs" if name else None, log_name=name,
                                   model=model, mcp=mcp, approve=approve, on_page=show, example=example, on_step=print_step,
                                   clinic=clinic_app, loading=loading)
            print(f"Tools used: {', '.join(result.tools) or 'none'}")
            for p in result.log_paths:
                print(f"Saved {p.relative_to(ROOT)}")
            problems = result.check()
            if problems:
                failed += 1
                print("Did not go as the example expects: " + "; ".join(problems))
            if a.open and ui.view:
                input("The dashboard is live. Press Enter to stop. ")
        except LLMError as e:
            print(f"⚠️ {e}", file=sys.stderr)
            return 1
        except (KeyboardInterrupt, EOFError):
            print()
        finally:
            ui.close()
            mcp.stop()
            if clinic_app:
                clinic_app.stop()
    if folder:
        folder.cleanup()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
