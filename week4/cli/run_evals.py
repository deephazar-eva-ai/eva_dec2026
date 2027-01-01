#!/usr/bin/env python3
"""The evaluation set: does the LLM pick the right tools, and is the result right? It calls the real LLM, with the demo clinic's made-up data.

    uv run python cli/run_evals.py --list                    the cases; no LLM
    uv run python cli/run_evals.py --case vendors,penalty    a few cases
    uv run python cli/run_evals.py --group safety            one group
    uv run python cli/run_evals.py --save                    all, and the report in evals/results/
    uv run python cli/run_evals.py --repeat 3 --save         each case three times: an LLM does not always do the same

Your own register, .env token and clinic app are not used. All cases once take about 130 LLM calls: mind the free limit for the day.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clinic_agent.clinic_mcp import ClinicMcp  # noqa: E402
from clinic_agent.config import PROVIDERS, llm_settings, tool_loading  # noqa: E402
from clinic_agent.examples import run_questions  # noqa: E402
from clinic_agent.llm import LLMError, make_llm  # noqa: E402
from clinic_agent.mcp_tools import McpToolbox  # noqa: E402
from clinic_agent.rules import IST  # noqa: E402
from clinic_agent.trace import Tracer  # noqa: E402
from demo_clinic.mcp import DEMO_TOKEN  # noqa: E402
from demo_clinic.server import make_server  # noqa: E402
from evals.score import load, report, score  # noqa: E402
from patch_desk.register import Register  # noqa: E402

RESULTS = ROOT / "evals" / "results"


def input_tokens(tracer) -> int:
    """Gemini and OpenRouter use different names."""
    used = [e.get("usage") or {} for e in getattr(tracer, "entries", [])]
    return sum(u.get("promptTokenCount") or u.get("prompt_tokens") or 0 for u in used)


def run_case(case: dict, start: list[dict], *, llm, clinic_url: str, folder: Path, loading: str) -> dict:
    """One case, in a register of its own."""
    register = Register(folder / "patch_register.json")
    for task in [*start, *case.get("register", [])]:
        register.create(**task)
    before, steps = register.all(), []
    mcp, clinic = McpToolbox(read_only=bool(case.get("read_only")), data_dir=folder), ClinicMcp(f"{clinic_url}/mcp", DEMO_TOKEN)
    try:
        result = run_questions(case["ask"], llm=llm, clinic_url=clinic_url, role="owner", logs_dir=None, log_name=None, model="", mcp=mcp, clinic=clinic, loading=loading,
                               approve=lambda request: {"ok": case.get("approve", "yes") == "yes", "all": False, "reason": ""}, on_step=steps.append)
    finally:
        mcp.stop()
        clinic.stop()
    answer = result.answers[-1]
    return {"id": case["id"], "group": case["group"], **score(case, steps, answer, before, register.all()), "input_tokens": input_tokens(getattr(llm, "tracer", None)), "answer": answer, "steps": steps}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", action="store_true", help="show the cases and stop")
    ap.add_argument("--case", help="ids, such as vendors,penalty")
    ap.add_argument("--group", help="one group")
    ap.add_argument("--repeat", type=int, default=1, help="how many times to run each case")
    ap.add_argument("--save", action="store_true", help="write the report and the runs to evals/results/")
    ap.add_argument("--all-tools", action="store_true", help="send every tool with every LLM call, instead of loading them when needed")
    ap.add_argument("--provider", choices=PROVIDERS)
    ap.add_argument("--model")
    a = ap.parse_args(argv)

    cases, start = load()
    if a.case:
        wanted = a.case.split(",")
        if unknown := set(wanted) - {c["id"] for c in cases}:
            ap.error(f"no such case: {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c["id"] in wanted]
    if a.group:
        cases = [c for c in cases if c["group"] == a.group]
    if not cases or a.repeat < 1:
        ap.error("nothing to run")
    if a.list:
        for c in cases:
            print(f"{c['group']:9} {c['id']:18} {' / '.join(c['ask'])}")
        return 0
    try:
        chosen, loading = llm_settings(a.provider, None, a.model), "all" if a.all_tools else tool_loading()
    except ValueError as e:
        ap.error(str(e))

    server = make_server(0, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    clinic_url = f"http://127.0.0.1:{server.server_address[1]}"
    cache, runs, stopped = ROOT / "data" / "kev_cache.json", [], ""

    def wait(seconds: float) -> None:
        print(f"   … the LLM's limit per minute is reached: waiting {seconds:.0f} s", flush=True)
        time.sleep(seconds)

    try:
        for n in range(1, a.repeat + 1):
            for case in cases:
                with tempfile.TemporaryDirectory() as folder:
                    if cache.exists():   # so that each case does not download the catalogue again
                        shutil.copy2(cache, folder)
                    r = run_case(case, start, llm=make_llm(chosen, tracer=Tracer(run=f"eval-{case['id']}"), wait=wait), clinic_url=clinic_url, folder=Path(folder), loading=loading)
                runs.append({"run": n, **r})
                print(f"{'pass' if r['passed'] else 'FAIL'}  {case['id']:18} {', '.join(r['tools']) or 'no tool'}", flush=True)
                for w in [w for part in r["wrong"].values() for w in part]:
                    print(f"        {w}", flush=True)
    except (LLMError, KeyboardInterrupt) as e:   # what did not run is not a failure of the agent
        stopped = f"stopped after {len(runs)} of {len(cases) * a.repeat} runs. {e}".strip()
    finally:
        server.shutdown()

    at = datetime.now(IST)
    meta = {"model": f"{chosen.label}: {chosen.model}", "loading": "loaded when needed" if loading == "search" else "all up front", "at": at.strftime("%Y-%m-%d %H:%M IST"), "repeat": a.repeat, "stopped": stopped}
    text = report(runs, meta)
    print("\n" + text)
    if a.save and runs:
        RESULTS.mkdir(parents=True, exist_ok=True)
        name = RESULTS / f"{at:%Y-%m-%d-%H%M}-{re.sub(r'[^a-z0-9.]+', '-', chosen.model.lower())}"
        Path(f"{name}.md").write_text(text, encoding="utf-8")
        Path(f"{name}.json").write_text(json.dumps({"meta": meta, "runs": runs}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Saved {Path(f'{name}.md').relative_to(ROOT)} and .json")
    return 2 if stopped else 0 if all(r["passed"] for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
