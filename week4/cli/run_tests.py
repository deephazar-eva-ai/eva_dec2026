#!/usr/bin/env python3
"""Runs every test (no LLM, no key, no internet), in groups at the same time, and prints one report.

    uv run python cli/run_tests.py                     the report
    uv run python cli/run_tests.py --save              and docs/test-output.txt
"""

import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUPS = [
    ["tests/test_contract.py", "tests/test_register.py", "tests/test_web.py", "tests/test_ui_host.py", "tests/test_mcp_agent.py"],
    ["tests/test_dashboard_browser.py"],
    ["tests/test_host_desk.py", "tests/test_extension_browser.py"],
    ["tests/test_clinic_mcp.py", "tests/test_tool_search.py"],
    ["tests/test_clinic_view.py", "tests/test_addresses.py"],
    ["tests/test_facts.py"],
    ["tests/test_tool_names.py"],
    ["tests/test_console.py", "tests/test_host.py", "tests/test_watch.py", "tests/test_trace.py", "tests/test_install_host.py"],
]


def main() -> int:
    named = {f for g in GROUPS for f in g}
    rest = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "tests").glob("test_*.py") if str(p.relative_to(ROOT)) not in named)
    started, running = time.monotonic(), []
    for group in [*GROUPS, rest]:
        out = tempfile.TemporaryFile("w+")
        # Plugins of other programs on this computer (ROS, for example) must not be able to break the run.
        running.append((subprocess.Popen([sys.executable, "-m", "pytest", "-v", "--disable-plugin-autoload", *group], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT), out))
    report, passed, failed, skipped = [], 0, 0, 0
    for p, out in running:
        p.wait()
        out.seek(0)
        text = re.sub(r"\n(platform|cachedir|rootdir|configfile|testpaths|collecting)[^\n]*", "", out.read())
        report.append(text.strip())
        last = text.strip().splitlines()[-1]
        counts = {word: int(n) for n, word in re.findall(r"(\d+) (passed|failed|error|errors|skipped)", last)}
        passed += counts.get("passed", 0)
        skipped += counts.get("skipped", 0)
        failed += counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0) + (p.returncode != 0 and not counts)
    total = f"TOTAL: {passed} passed, {failed} failed, {skipped} skipped in {time.monotonic() - started:.0f} s"
    text = "\n\n".join([*report, total])
    print(text)
    if "--save" in sys.argv:
        (ROOT / "docs" / "test-output.txt").write_text(text.replace(str(ROOT), "week4").replace(str(Path.home()), "~") + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
