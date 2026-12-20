"""The nine example runs are well formed, and cli/run.py runs one end to end (fake Gemini, demo clinic)."""

import json
import os
import subprocess
import sys

from clinic_agent.examples import EXAMPLES, Example, RunResult, by_number
from clinic_agent.tools import TOOLS
from conftest import ROOT

NAMES = {t["name"] for t in TOOLS}


def test_nine_examples_that_use_every_tool():
    assert [e.number for e in EXAMPLES] == list(range(1, 10))
    used = set().union(*(e.expected_tools | e.may_also_use for e in EXAMPLES))
    assert used == NAMES
    for e in EXAMPLES:
        assert e.expected_tools <= NAMES and e.may_also_use <= NAMES
        assert e.name.startswith(f"example-{e.number}-")
        assert e.questions and e.shows
    assert by_number(5).role == "owner" and by_number(4).role is None and by_number(9).role == "receptionist"


def test_most_new_examples_use_three_or_more_tools():
    assert sum(1 for e in EXAMPLES if e.number >= 5 and len(e.expected_tools) >= 3) >= 2
    assert len(by_number(8).expected_tools) == 6


def test_check_reports_missing_tools_and_words():
    ex = Example(0, "example-0-x", "x", ("q",), frozenset({"a", "b"}), answer_mentions=("sign in",))
    assert RunResult(ex, ["Please sign in."], [], [], ["a", "b", "a"]).check() == []
    assert RunResult(ex, ["No."], [], [], ["a"]).check() == ["expected tools not called: b", 'the final answer does not mention "sign in"']


def test_the_cli_runs_an_example_and_saves_three_logs(tmp_path, fake_gemini, host_env):
    fake_gemini.call("get_readiness_gaps", {"only_gaps": True}, text="Reading the checklist.")
    fake_gemini.text("Five Rules are not ready. Ravi Kumar owns Rule 3.")
    logs = ROOT / "logs"
    before = {p.name for p in logs.iterdir()} if logs.exists() else set()
    env = {**os.environ, **host_env, "GEMINI_API_KEY": "AIzaFAKE"}
    try:
        r = subprocess.run([sys.executable, "cli/run.py", "--demo", "--log", "pytest-cli-run", "Which DPDP rules are we not ready for?"],
                           cwd=ROOT, capture_output=True, text=True, env=env, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "🔧 get_readiness_gaps" in r.stdout and "Tools used: get_readiness_gaps" in r.stdout
        data = json.loads((logs / "pytest-cli-run.json").read_text())
        assert data["tools_used"] == ["get_readiness_gaps"]
        assert "signed in as the owner" in data["clinic"]
        trace = [json.loads(line) for line in (logs / "pytest-cli-run.trace.jsonl").read_text().splitlines()]
        assert [e["phase"] for e in trace] == ["question", "request", "response", "request", "response"]
        assert "AIzaFAKE" not in (logs / "pytest-cli-run.trace.jsonl").read_text()
    finally:
        for p in logs.glob("pytest-cli-run.*"):
            if p.name not in before:
                p.unlink()


def test_the_cli_reports_an_example_that_went_differently(fake_gemini, host_env):
    fake_gemini.text("I won't use any tools.")
    env = {**os.environ, **host_env, "GEMINI_API_KEY": "AIzaFAKE"}
    r = subprocess.run([sys.executable, "cli/run.py", "--demo", "--signed-out", "Which DPDP rules are we not ready for?"],
                       cwd=ROOT, capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0 and "Tools used: none" in r.stdout


def test_the_cli_needs_a_key(host_env):
    env = {**os.environ, **host_env, "GEMINI_API_KEY": ""}
    r = subprocess.run([sys.executable, "cli/run.py", "--demo", "q"], cwd=ROOT, capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 1 and "No Gemini API key" in r.stderr


def test_the_cli_runs_through_openrouter_with_keys_from_dot_env(tmp_path, fake_gemini, host_env):
    env_file = tmp_path / "keys.env"
    env_file.write_text("LLM_PROVIDER=openrouter\nOPENROUTER_API_KEY=sk-or-FROMFILE\nOPENROUTER_MODEL=openai/gpt-4o-mini\n")
    fake_gemini.call("dpdp_penalty_lookup", {"obligation": "security_safeguards"})
    fake_gemini.text("Up to ₹250 crore.")
    env = {**os.environ, **host_env, "CLINIC_AGENT_ENV_FILE": str(env_file)}
    for name in ("LLM_PROVIDER", "OPENROUTER_API_KEY", "OPENROUTER_MODEL"):
        env.pop(name)   # unset, so the file's values are used
    r = subprocess.run([sys.executable, "cli/run.py", "--demo", "How big is the Rule 6 penalty?"],
                       cwd=ROOT, capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OpenRouter: openai/gpt-4o-mini" in r.stdout and "Tools used: dpdp_penalty_lookup" in r.stdout
    assert fake_gemini.requests[0]["authorization"] == "Bearer sk-or-FROMFILE"
