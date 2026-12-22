"""The example runs (the test cases for the logs and the video), and how to run one.

cli/run.py --example N runs one and saves its logs; tests/test_tool_choice_live.py runs them all
against Gemini and checks that the expected tools were called.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .agent import run_agent
from .env import CliEnv
from .logs import tools_used, write_logs
from .rules import IST
from .trace import Tracer


@dataclass(frozen=True)
class Example:
    number: int
    name: str                       # the log's file name
    title: str
    questions: tuple[str, ...]
    expected_tools: frozenset[str]  # must all be called (any order, repeats allowed)
    may_also_use: frozenset[str] = frozenset()
    role: str | None = "owner"      # demo clinic sign-in; None = signed out
    answer_mentions: tuple[str, ...] = ()  # words the final answer must contain (case ignored), e.g. for errors
    shows: str = ""


EXAMPLES: list[Example] = [
    Example(1, "example-1-readiness", "Readiness gaps",
            ("Which DPDP rules are we not ready for, and who owns each?",),
            frozenset({"get_readiness_gaps"}),
            shows="the simplest loop: one tool, then an answer"),
    Example(2, "example-2-breach-deadlines", "Breach deadlines, then a follow-up",
            ("We found a ransomware attack at 09:40 today. Which clocks apply, when are they due, and how many hours are left?",
             "A patient also asked for a copy of their data at 10:15 today. By when must we acknowledge and answer it?"),
            frozenset({"breach_applicability", "deadline_calculator"}),
            shows="calculation; a follow-up carrying the whole history"),
    Example(3, "example-3-todo-list", "To-do list",
            ("Is any privacy request or incident close to a deadline? Make me a to-do list, most urgent first, and save it as dpdp-todo.md.",),
            frozenset({"list_open_deadlines", "save_report"}),
            shows="read, then write; patient names stripped"),
    Example(4, "example-4-signed-out", "Error handling: signed out",
            ("Which DPDP rules are we not ready for?",),
            frozenset({"get_readiness_gaps"}), role=None, answer_mentions=("sign in",),
            shows="the agent relays the fix instead of inventing an answer"),
    Example(5, "example-5-rule6-deep-dive", "Rule 6 deep dive",
            ("Why are we not ready for Rule 6, and how serious is that?",),
            frozenset({"get_security_checklist", "dpdp_penalty_lookup"}),
            may_also_use=frozenset({"get_readiness_gaps", "get_vendor_status"}),
            shows="multi-step research: a clinic read, then a legal fact from a tool"),
    Example(6, "example-6-notice-languages", "Privacy notice languages, then a follow-up",
            ("Is our privacy notice ready in every language we need?", "Who owns fixing that?"),
            frozenset({"get_notice_status", "get_readiness_gaps"}),
            shows="a follow-up that needs a second source"),
    Example(7, "example-7-stolen-laptop", "Stolen laptop, personal data unknown",
            ("A staff laptop was stolen this morning at 08:15; we don't know yet whether patient files were on it. What do we do, and by when?",),
            frozenset({"breach_applicability", "deadline_calculator"}),
            may_also_use=frozenset({"list_open_deadlines", "get_security_checklist"}),
            shows='reasoning under uncertainty: "unknown" means the Board clocks apply'),
    Example(8, "example-8-weekly-report", "Weekly compliance report",
            ("Write this week's DPDP compliance report: gaps, deadlines, security, vendors, training. Save it as weekly-report.md.",),
            frozenset({"get_readiness_gaps", "list_open_deadlines", "get_security_checklist", "get_vendor_status",
                       "get_training_status", "save_report"}),
            may_also_use=frozenset({"get_notice_status", "dpdp_penalty_lookup"}),
            shows="the longest chain: six tools"),
    Example(9, "example-9-wrong-role", "Error handling: the wrong role",
            ("Which vendors are missing a security clause?",),
            frozenset({"get_vendor_status"}), role="receptionist", answer_mentions=("owner", "privacy contact"),
            shows="a second error path: 403 for the receptionist"),
]


def by_number(n: int) -> Example:
    for e in EXAMPLES:
        if e.number == n:
            return e
    raise KeyError(f"No example {n}: they are 1 to {len(EXAMPLES)}.")


def sign_in(clinic_url: str, role: str) -> str:
    """Signs in to the demo clinic the way the browser does, and returns the session cookie."""

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(f"{clinic_url.rstrip('/')}/signin", data=f"role={role}".encode(), method="POST")
    try:
        r = opener.open(req, timeout=10)
        header = r.headers.get("set-cookie", "")
    except urllib.error.HTTPError as e:  # the 303 arrives as an "error" without redirects
        header = e.headers.get("set-cookie", "")
    return header.split(";")[0]


@dataclass
class RunResult:
    example: Example | None
    answers: list[str]
    steps: list[dict]
    contents: list
    tools: list[str]
    log_paths: list[Path] = field(default_factory=list)

    def check(self) -> list[str]:
        """What doesn't match the example's expectations (empty when it all does)."""
        if not self.example:
            return []
        problems = []
        missing = self.example.expected_tools - set(self.tools)
        if missing:
            problems.append(f"expected tools not called: {', '.join(sorted(missing))}")
        final = (self.answers[-1] if self.answers else "").lower()
        for word in self.example.answer_mentions:
            if word.lower() not in final:
                problems.append(f'the final answer does not mention "{word}"')
        return problems


def run_questions(questions, *, llm, clinic_url: str, role: str | None, logs_dir: Path | str | None,
                  log_name: str | None, reports_dir: Path | str, model: str, example: Example | None = None,
                  on_step=None, reports_label: str = "logs/reports") -> RunResult:
    """Runs the questions one after another in one conversation (one history)."""
    cookie = sign_in(clinic_url, role) if role else ""
    env = CliEnv(clinic_url, cookie, reports_dir=reports_dir, reports_label=reports_label)
    steps: list[dict] = []
    contents: list = []

    def record(s):
        s = {**s, "at": datetime.now(IST).isoformat(timespec="seconds")}
        steps.append(s)
        if on_step:
            on_step(s)

    answers = [run_agent(q, contents, llm, env, on_step=record)["answer"] for q in questions]
    result = RunResult(example, answers, steps, contents, tools_used(steps))
    if logs_dir and log_name:
        tracer: Tracer | None = getattr(llm, "tracer", None)
        who = {None: " (not signed in)", "owner": " (signed in as the owner)"}.get(role, f" (signed in as the {role})")
        meta = {
            "title": f"Log: {log_name}" + (f" ({example.title})" if example else ""),
            "model": model,
            "at": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
            "clinic": clinic_url + who,
        }
        result.log_paths = write_logs(logs_dir, log_name, steps=steps, contents=contents, meta=meta,
                                      trace_entries=tracer.entries if tracer else [])
    return result
