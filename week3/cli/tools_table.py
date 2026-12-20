#!/usr/bin/env python3
"""Builds the README's "which tools the agent used in each example" table from the saved logs,
so the table always matches the real runs.

    python3 cli/tools_table.py           print the table
    python3 cli/tools_table.py --write   replace it in README.md (between the tools-table markers)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clinic_agent.examples import EXAMPLES  # noqa: E402

START, END = "<!-- tools-table:start -->", "<!-- tools-table:end -->"


def tools_cell(tools: list[str]) -> str:
    """In order of first use, with ×n for repeats: `a`, `b` ×3."""
    counts = Counter(tools)
    seen = []
    for t in tools:
        if t not in seen:
            seen.append(t)
    return ", ".join(f"`{t}`" + (f" ×{counts[t]}" if counts[t] > 1 else "") for t in seen) or "none"


def table(logs: Path = ROOT / "logs") -> str:
    rows = ["| Example | Question(s) | Tools the agent used | LLM calls | Log |", "|---|---|---|---|---|"]
    for e in EXAMPLES:
        f = logs / f"{e.name}.json"
        if not f.exists():
            rows.append(f"| {e.number}. {e.title} | {' / '.join(e.questions)} | not run yet | | |")
            continue
        data = json.loads(f.read_text())
        steps = data.get("steps", [])
        tools = [s["name"] for s in steps if s["kind"] == "tool_call"]
        calls = sum(1 for s in steps if s["kind"] == "llm_call")
        questions = " then ".join(f'"{s["text"]}"' for s in steps if s["kind"] == "question")
        links = [f"[md](logs/{e.name}.md)", f"[json](logs/{e.name}.json)"]
        if (logs / f"{e.name}.trace.jsonl").exists():
            links.append(f"[raw LLM trace](logs/{e.name}.trace.jsonl)")
        rows.append(f"| {e.number}. {e.title} | {questions} | {tools_cell(tools)} | {calls} | {' · '.join(links)} |")
    return "\n".join(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    t = table()
    if not a.write:
        print(t)
        return 0
    readme = ROOT / "README.md"
    text = readme.read_text()
    new, n = re.subn(re.escape(START) + r".*?" + re.escape(END), f"{START}\n{t}\n{END}", text, flags=re.S)
    if n != 1:
        print(f"README.md needs exactly one {START} … {END} block.", file=sys.stderr)
        return 1
    readme.write_text(new)
    print("Updated the table in README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
