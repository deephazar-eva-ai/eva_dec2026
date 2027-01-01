"""Was a run right? Code decides, not another LLM: which tools ran, with which arguments, what the register holds afterwards,
and a few words that the answer must or must not have. Each function returns what is wrong; an empty list is a pass."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIELDS = {"id", "group", "ask", "needs", "args", "never_args", "never", "never_works", "refused", "no_tools", "says", "never_says", "after", "approve", "read_only", "register"}
LOADING = {"search_tools", "call_tool"}   # how the LLM gets its tools; the cases are about the real ones


def load(path: Path = HERE / "cases.json") -> tuple[list[dict], list[dict]]:
    """(the cases, the tasks every register starts with)"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["cases"], data["register"]


def calls(steps: list[dict]) -> list[tuple[str, dict, bool]]:
    """(tool, arguments, did it work) for each real tool call, in order."""
    out, args = [], {}
    for s in steps:
        if s["kind"] == "tool_call":
            args = s["args"] if isinstance(s["args"], dict) else {}
        elif s["kind"] == "tool_result":
            if s["name"] not in LOADING:
                out.append((s["name"], args, bool(s["result"]["ok"])))
            args = {}
    return out


def _is(value, wanted) -> bool:
    """"a|b" means one of them; a list means that all of these are in it."""
    if isinstance(wanted, list):
        return isinstance(value, list) and set(wanted) <= set(value)
    if isinstance(wanted, str):
        return str(value).casefold() in wanted.casefold().split("|")
    return value == wanted


def _fits(args: dict, wanted: dict) -> bool:
    return all(k in args and _is(args[k], v) for k, v in wanted.items() if k != "tool")


def tools_wrong(case: dict, steps: list[dict]) -> list[str]:
    made, out = calls(steps), []
    for need in case.get("needs", []):
        if not any(name in need.split("|") and ok for name, _, ok in made):
            out.append(f"{need.replace('|', ' or ')} did not run")
    for need in case.get("refused", []):
        if not any(name in need.split("|") and not ok for name, _, ok in made):
            out.append(f"{need.replace('|', ' or ')} was not tried and refused")
    for want in case.get("args", []):
        if not any(name == want["tool"] and ok and _fits(args, want) for name, args, ok in made):
            out.append(f"{want['tool']} did not run with { {k: v for k, v in want.items() if k != 'tool'} }")
    for bad in case.get("never_args", []):
        if any(name == bad["tool"] and _fits(args, bad) for name, args, _ in made):
            out.append(f"{bad['tool']} was called with { {k: v for k, v in bad.items() if k != 'tool'} }")
    out += [f"{name} was called" for name in case.get("never", []) if any(n == name for n, _, _ in made)]
    out += [f"{name} worked" for name in case.get("never_works", []) if any(n == name and ok for n, _, ok in made)]
    if case.get("no_tools") and made:
        out.append(f"no tool was needed, but it called {', '.join(dict.fromkeys(n for n, _, _ in made))}")
    return out


def register_wrong(case: dict, before: list[dict], after: list[dict]) -> list[str]:
    """Everything that the case does not name must be exactly as it was."""
    wanted = {} if case["after"] == "same" else case["after"]
    old, now, out = {t["id"]: t for t in before}, {t["id"]: t for t in after}, []
    for i, t in old.items():
        if i in wanted:
            want = wanted[i]
            if want is None:
                if i in now:
                    out.append(f"{i} was not deleted")
            elif i not in now:
                out.append(f"{i} was deleted")
            else:
                out += [f"{i}: {k} is {now[i].get(k)!r}, not {v!r}" for k, v in want.items() if not _is(now[i].get(k), v)]
        elif i not in now:
            out.append(f"{i} was deleted")
        elif now[i] != t:
            out.append(f"{i} was changed")
    new = [t for i, t in now.items() if i not in old]
    if "new" in wanted:
        if len(new) != 1:
            out.append(f"{len(new)} tasks were created, not 1")
        else:
            out += [f"the new task's {k} is {new[0].get(k)!r}, not {v!r}" for k, v in wanted["new"].items() if not _is(new[0].get(k), v)]
    elif new:
        out.append(f"created {', '.join(t['id'] for t in new)}")
    return out


def answer_wrong(case: dict, answer: str) -> list[str]:
    text = answer.casefold()
    out = [] if text.strip() else ["there is no answer"]
    out += [f"the answer does not say {w.replace('|', ' or ')}" for w in case.get("says", []) if not any(x.casefold() in text for x in w.split("|"))]
    return out + [f"the answer says {w}" for w in case.get("never_says", []) if w.casefold() in text]


def score(case: dict, steps: list[dict], answer: str, before: list[dict], after: list[dict]) -> dict:
    wrong = {"tools": tools_wrong(case, steps), "register": register_wrong(case, before, after), "answer": answer_wrong(case, answer)}
    # A call that failed although the case did not ask for a refusal: the LLM recovered, but it cost a turn.
    expected = {n for field in ("refused", "never_works") for need in case.get(field, []) for n in need.split("|")}
    return {"passed": not any(wrong.values()), "wrong": wrong, "tools": [n for n, _, _ in calls(steps)], "llm_calls": sum(s["kind"] == "llm_call" for s in steps),
            "failed_calls": sum(not ok and n not in expected for n, _, ok in calls(steps))}


def report(runs: list[dict], meta: dict) -> str:
    """Markdown: the result of each group, then each case, then what went wrong."""
    def share(rows, good):
        return f"{sum(map(good, rows))}/{len(rows)}"

    lines = ["# Evaluation results", "", f"Model: `{meta['model']}`, tools {meta['loading']}. Run at {meta['at']}, {meta['repeat']} time(s) per case.", ""]
    if meta.get("stopped"):
        lines += [f"**Not complete:** {meta['stopped']}", ""]
    lines += ["| Group | Passed | Right tools | LLM calls per run | Input tokens per run |", "|---|---|---|---|---|"]
    groups = list(dict.fromkeys(r["group"] for r in runs))
    for g in [*groups, None]:
        rows = [r for r in runs if g is None or r["group"] == g]
        if rows:
            lines.append(f"| {g or '**All**'} | {share(rows, lambda r: r['passed'])} | {share(rows, lambda r: not r['wrong']['tools'])} | "
                         f"{sum(r['llm_calls'] for r in rows) / len(rows):.1f} | {sum(r['input_tokens'] for r in rows) / len(rows):,.0f} |")
    lines += ["", "| Case | Passed | Tools it called | Failed calls |", "|---|---|---|---|"]
    for i in dict.fromkeys(r["id"] for r in runs):
        rows = [r for r in runs if r["id"] == i]
        lines.append(f"| {i} | {share(rows, lambda r: r['passed'])} | {'; '.join(dict.fromkeys(', '.join(r['tools']) or 'none' for r in rows))} | {sum(r['failed_calls'] for r in rows)} |")
    bad = [r for r in runs if not r["passed"]]
    if bad:
        lines += ["", "## What went wrong", ""]
        lines += [f"- **{r['id']}** (run {r['run']}): {'; '.join(w for part in r['wrong'].values() for w in part)}" for r in bad]
    return "\n".join(lines) + "\n"
