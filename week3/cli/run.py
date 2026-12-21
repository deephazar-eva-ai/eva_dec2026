#!/usr/bin/env python3
"""Runs the same agent as the Chrome extension (same loop, tools and LLM call) from the command
line, and saves the logs. Only the Chrome parts differ: the clinic API is fetched directly with
the demo clinic's session cookie, and save_report writes to logs/reports/.

Every LLM request and response also goes to the LLM trace, so the console window (or
`python3 -m clinic_agent.console`) shows this run live.

The LLM and its key come from week3/.env (LLM_PROVIDER, GEMINI_API_KEY, OPENROUTER_API_KEY, ...);
a real environment variable or --provider/--model wins over it.

    python3 cli/run.py --example 5
    python3 cli/run.py --example all
    python3 cli/run.py --provider openrouter --example 5
    python3 cli/run.py --log my-run "First question" ["Follow-up question" ...]

Options:
    --clinic URL      the clinic app (default http://127.0.0.1:8795, the demo clinic)
    --demo            start a demo clinic for this run instead (on a free port)
    --role ROLE       owner (default) or receptionist; --signed-out to not sign in
    --provider NAME   gemini or openrouter (default LLM_PROVIDER, else gemini)
    --model NAME      the model (default GEMINI_MODEL / OPENROUTER_MODEL, else gemini-2.5-flash /
                      google/gemini-2.5-flash)
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clinic_agent.examples import EXAMPLES, by_number, run_questions  # noqa: E402
from clinic_agent.config import PROVIDERS, llm_settings  # noqa: E402
from clinic_agent.llm import LLMError, make_llm  # noqa: E402
from clinic_agent.trace import Tracer  # noqa: E402

SHOW = {"question": "🧑", "llm_call": "──", "thought": "💭", "reasoning": "🤖", "tool_call": "🔧",
        "tool_result": "📦", "answer": "✅", "stopped": "⚠️", "error": "⚠️", "watch": "⏱"}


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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("questions", nargs="*")
    ap.add_argument("--example", help="an example number (1-9), or all")
    ap.add_argument("--log", help="save logs/NAME.md, .json and .trace.jsonl")
    ap.add_argument("--clinic", default="http://127.0.0.1:8795")
    ap.add_argument("--demo", action="store_true", help="start a demo clinic for this run")
    ap.add_argument("--role", default="owner", choices=["owner", "receptionist"])
    ap.add_argument("--signed-out", action="store_true")
    ap.add_argument("--provider", choices=PROVIDERS)
    ap.add_argument("--model")
    a = ap.parse_args(argv)

    if not a.example and not a.questions:
        ap.error("give --example N, or at least one question")
    try:
        chosen = llm_settings(a.provider, None, a.model)
    except ValueError as e:
        ap.error(str(e))
    model = f"{chosen.label}: {chosen.model}"

    clinic = a.clinic.rstrip("/")
    if a.demo:
        from demo_clinic.server import make_server
        srv = make_server(0, quiet=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        clinic = f"http://127.0.0.1:{srv.server_address[1]}"
        print(f"Demo clinic on {clinic}")

    if a.example:
        todo = EXAMPLES if a.example == "all" else [by_number(int(a.example))]
        runs = [(e, e.questions, e.role, e.name) for e in todo]
    else:
        runs = [(None, tuple(a.questions), None if a.signed_out else a.role, a.log)]

    failed = 0
    for example, questions, role, name in runs:
        run = name or "cli"
        tracer = Tracer(run=run)
        print(f"\n===== {run} · {model} · trace → {tracer.path} =====\n", flush=True)
        try:
            llm = make_llm(chosen, tracer=tracer)
            result = run_questions(questions, llm=llm, clinic_url=clinic, role=role,
                                   logs_dir=ROOT / "logs" if name else None, log_name=name,
                                   reports_dir=ROOT / "logs" / "reports", model=model, example=example,
                                   on_step=print_step)
        except LLMError as e:
            print(f"⚠️ {e}", file=sys.stderr)
            return 1
        print(f"Tools used: {', '.join(result.tools) or 'none'}")
        for p in result.log_paths:
            print(f"Saved {p.relative_to(ROOT)}")
        problems = result.check()
        if problems:
            failed += 1
            print("Did not go as the example expects: " + "; ".join(problems))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
