#!/usr/bin/env python3
"""The deadline watch from the command line: continuous monitoring, the same as the side panel's.

Every few seconds it reads the clinic's open requests and incidents (list_open_deadlines, no LLM
call). When a clock crosses the alert line, it asks the agent what to do, prints every step,
saves the log and stops.

    python3 cli/watch.py --demo --threshold next --log example-10-deadline-watch
    python3 cli/watch.py --threshold 1.5 --every 60

Options:
    --threshold H     alert when a clock has H hours or less left (default 2). "next" puts the line
                      36 seconds below the next running deadline, so it crosses within a minute or two
    --every S         seconds between checks (default 30, at least 5)
    --max-checks N    give up after N checks without a crossing (default 120)
    --clinic URL      the clinic app (default http://127.0.0.1:8795, the demo clinic)
    --demo            start a demo clinic for this run instead (on a free port)
    --log NAME        save logs/NAME.md, .json and .trace.jsonl
    --provider, --model   as in cli/run.py
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "cli"))

from clinic_agent.agent import run_agent  # noqa: E402
from clinic_agent.config import PROVIDERS, llm_settings  # noqa: E402
from clinic_agent.env import CliEnv  # noqa: E402
from clinic_agent.examples import sign_in  # noqa: E402
from clinic_agent.llm import LLMError, make_llm  # noqa: E402
from clinic_agent.logs import tools_used, write_logs  # noqa: E402
from clinic_agent.rules import IST  # noqa: E402
from clinic_agent.tools import run_tool  # noqa: E402
from clinic_agent.trace import Tracer  # noqa: E402
from clinic_agent.watch import DeadlineWatch, open_clocks, summary  # noqa: E402
from run import print_step  # noqa: E402


def threshold_for(value: str, env) -> float:
    if value != "next":
        return float(value)
    r = run_tool("list_open_deadlines", {"kind": "both"}, env)
    if not r["ok"]:
        raise SystemExit(f"⚠️ {r['error']}")
    ahead = [c for c in open_clocks(r["data"], env.now()) if c["hours_left"] > 0.02]
    if not ahead:
        raise SystemExit("⚠️ No clock is still running, so there is nothing to watch.")
    return round(ahead[0]["hours_left"] - 0.01, 2)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--threshold", default="2")
    ap.add_argument("--every", type=float, default=30)
    ap.add_argument("--max-checks", type=int, default=120)
    ap.add_argument("--clinic", default="http://127.0.0.1:8795")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--log")
    ap.add_argument("--provider", choices=PROVIDERS)
    ap.add_argument("--model")
    a = ap.parse_args(argv)
    try:
        chosen = llm_settings(a.provider, None, a.model)
    except ValueError as e:
        ap.error(str(e))

    clinic = a.clinic.rstrip("/")
    if a.demo:
        from demo_clinic.server import make_server
        srv = make_server(0, quiet=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        clinic = f"http://127.0.0.1:{srv.server_address[1]}"
        print(f"Demo clinic on {clinic}")
    env = CliEnv(clinic, sign_in(clinic, "owner"), reports_dir=ROOT / "logs" / "reports")

    try:
        watch = DeadlineWatch(threshold_for(a.threshold, env))
    except ValueError as e:
        ap.error(str(e) if "alert line" in str(e) else "--threshold must be a number of hours, or next")
    every = max(5.0, a.every)
    print(f"⏱ Watching {clinic}: alert below {watch.threshold:g} h, a check every {every:g} s (no LLM call per check)\n", flush=True)

    steps: list[dict] = []

    def record(s):
        s = {**s, "at": datetime.now(IST).isoformat(timespec="seconds")}
        steps.append(s)
        print_step(s)

    for n in range(a.max_checks):
        if n:
            time.sleep(every)
        r = watch.check(env)
        line = summary(r)
        if r["check"] == 1 or r["crossed"] or not r["ok"]:
            record({"kind": "watch", "text": line})
        else:
            print(f"⏱ {line}", flush=True)
        if r["crossed"]:
            break
    else:
        print(f"No clock crossed {watch.threshold:g} h in {a.max_checks} checks.")
        return 1

    run = a.log or "watch"
    tracer = Tracer(run=run)
    contents: list = []
    try:
        run_agent(r["question"], contents, make_llm(chosen, tracer=tracer), env, on_step=record)
    except LLMError as e:
        print(f"⚠️ {e}", file=sys.stderr)
        return 1
    print(f"Tools used: {', '.join(tools_used(steps)) or 'none'}")
    if a.log:
        meta = {"title": f"Log: {a.log} (Deadline watch: continuous monitoring)", "model": f"{chosen.label}: {chosen.model}",
                "at": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"), "clinic": clinic + " (signed in as the owner)"}
        for p in write_logs(ROOT / "logs", a.log, steps=steps, contents=contents, meta=meta, trace_entries=tracer.entries):
            print(f"Saved {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
