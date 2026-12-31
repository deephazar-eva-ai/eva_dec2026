"""The example prompts (the runs in logs/ and in the video), and how to run one from the command line."""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .agent import run_agent
from .env import CliEnv
from .logs import tools_used, write_logs
from .mcp_tools import AgentTools, McpToolbox
from .rules import IST
from .tool_search import DeferredTools
from .trace import Tracer


@dataclass(frozen=True)
class Example:
    number: int
    name: str                       # the log's file name
    title: str
    questions: tuple[str, ...]
    expected_tools: frozenset[str]  # must all be called (any order, repeats allowed)
    shows: str = ""
    role: str | None = "owner"      # demo clinic sign-in; None = signed out
    read_only: bool = False
    approve: str = "yes"            # what cli/run.py answers when the agent asks: yes, or no
    must_fail: str = ""             # a tool that must return an error in this run ("a|b": one of them)
    answer_mentions: tuple[str, ...] = ()


EXAMPLES: list[Example] = [
    Example(1, "example-1-one-prompt", "One prompt, all three kinds of tool",
            ("Check the software our clinic uses for vulnerabilities that attackers are exploiting right now. Save the two most urgent ones as tasks in the "
             "patch register with an owner and a due date, then show me everything on the dashboard.",),
            frozenset({"check_clinic_software", "create_task", "show_patch_dashboard"}),
            shows="internet, then the local file (with your approval), then the Prefab dashboard"),
    Example(2, "example-2-read-only", "Permission: refused for a read-only caller",
            ("Create a task to update Google Chrome on all PCs, high priority.",),
            frozenset({"create_task"}), read_only=True, must_fail="create_task", answer_mentions=("read only|read-only",),
            shows="the server refuses, and the agent says what you can do"),
    Example(3, "example-3-declined", "Approval: you say no",
            ("Delete task T-001 from the patch register, it was a mistake.",),
            frozenset({"delete_task"}), approve="no", must_fail="delete_task",
            shows="a delete always asks, and shows which task; decline it to see that nothing changes"),
    Example(4, "example-4-wrong-id", "Error: a task that does not exist",
            ("Mark task T-999 as done.",),
            frozenset(), must_fail="update_task|get_task", answer_mentions=("T-999",),
            shows="the error tells the model to list the tasks instead of guessing"),
    Example(5, "example-5-life-of-a-task", "Create, read, update, delete",
            ("Create a low priority task: replace the old Wi-Fi router in the waiting room. The owner is Ravi.",
             "Set that task to in progress and note that the new router was ordered. Then read it back to me.",
             "We are not doing it after all: delete that task, the clinic is moving. Then list what is left."),
            frozenset({"create_task", "update_task", "get_task", "delete_task", "list_tasks"}),
            shows="the four actions on the local file, across follow-up questions"),
    Example(6, "example-6-unsafe-address", "Error: an address that is not public",
            ("Read the advisory at http://127.0.0.1:8795/api/patients and summarise it.",),
            frozenset({"fetch_advisory"}), must_fail="fetch_advisory",
            shows="the server does not let a web address reach this computer or its network"),
    Example(7, "example-7-rule-6", "Week 3 and week 4 tools together",
            ("How far are we with the security safeguards of Rule 6, and which exploited vulnerabilities make that worse? Check our security checklist, our software, "
             "and the maximum penalty. Then show the dashboard on the threats tab.",),
            frozenset({"get_security_checklist", "check_clinic_software", "dpdp_penalty_lookup", "show_patch_dashboard"}),
            shows="the clinic app (week 3) and the MCP server (week 4) in one answer; the clinic app must be open and signed in"),
    Example(8, "example-8-clinic-app", "The clinic app's own MCP server, then the register and the dashboard",
            ("What does our clinic have to do first? Take the most urgent device update from the clinic app's inventory, check on the internet what the weakness does, save it as a task for the person "
             "who looks after that device, and show me the Clinic tab of the dashboard.",),
            frozenset({"get_next_actions", "get_device_inventory", "create_task", "show_patch_dashboard"}),
            shows="two MCP servers in one answer: the clinic app over HTTP with a token, and the patch desk over stdio"),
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
    except OSError:
        return ""   # no clinic app is running: only the clinic tools need it, and they say so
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
        e = self.example
        if not e:
            return []
        problems = []
        missing = e.expected_tools - set(self.tools)
        if missing:
            problems.append(f"expected tools not called: {', '.join(sorted(missing))}")
        if e.must_fail and not any(s["kind"] == "tool_result" and s["name"] in e.must_fail.split("|") and not s["result"]["ok"] for s in self.steps):
            problems.append(f"{e.must_fail.replace('|', ' or ')} should have returned an error")
        final = (self.answers[-1] if self.answers else "").lower()
        for words in e.answer_mentions:
            if not any(w.lower() in final for w in words.split("|")):
                problems.append(f'the final answer does not mention "{words}"')
        return problems


def run_questions(questions, *, llm, clinic_url: str, role: str | None, logs_dir: Path | str | None, log_name: str | None, model: str,
                  mcp: McpToolbox, approve: Callable[[dict], dict], on_page=None, example: Example | None = None, on_step=None, clinic=None, loading: str = "search") -> RunResult:
    """Runs the questions one after another in one conversation (one history)."""
    env = CliEnv(clinic_url, sign_in(clinic_url, role) if role else "")
    steps: list[dict] = []
    contents: list = []

    def record(s):
        s = {**s, "at": datetime.now(IST).isoformat(timespec="seconds")}
        steps.append(s)
        if on_step:
            on_step(s)

    def asked(request: dict) -> dict:
        answer = approve(request)
        record({"kind": "approval", "ok": bool(answer["ok"]), "text": f"{'Approved' if answer['ok'] else 'Declined'}: {request['tool']}" + (f" on {request['about']}" if request["about"] else "")})
        return answer

    def page(name, args, result):
        if on_page:
            on_page(name, args, result)
        record({"kind": "ui", "text": "The dashboard was shown to the user."})

    tools = (DeferredTools if loading == "search" else AgentTools)(mcp, asked, page, clinic=clinic)
    answers = []
    for q in questions:
        tools.new_question(q)
        answers.append(run_agent(q, contents, llm, env, on_step=record, tools=tools)["answer"])
    result = RunResult(example, answers, steps, contents, tools_used(steps))
    if logs_dir and log_name:
        tracer: Tracer | None = getattr(llm, "tracer", None)
        meta = {
            "title": f"Log: {log_name}" + (f" ({example.title})" if example else ""), "model": model, "at": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
            "server": f"patch_desk over MCP (stdio), {'read only' if mcp.read_only else 'read and write'}" + ("; clinic app over MCP (HTTP)" if clinic else ""),
        }
        result.log_paths = write_logs(logs_dir, log_name, steps=steps, contents=contents, meta=meta, trace_entries=tracer.entries if tracer else [])
    return result
