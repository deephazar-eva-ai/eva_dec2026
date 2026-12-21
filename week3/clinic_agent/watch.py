"""The deadline watch: continuous monitoring of the clinic's legal clocks.

An LLM can't watch anything: it only answers when asked. So the watching is plain code. Every
check reads the open requests and incidents with the list_open_deadlines tool (the same one the
agent uses, so patient names are already removed), and no LLM is called. Only when a clock
crosses the alert line, for example "less than 1.5 hours left", is the agent asked what to do,
and that run is an ordinary agent run with every tool call shown.

"Crosses" means: above the line at the last check, at or below it now. Clocks that are already
below the line when the watch starts are listed once, but don't raise an alert.
"""

from __future__ import annotations

from .rules import ist_text, parse_iso, to_ist
from .tools import run_tool


def _hours(now, due_text: str) -> float:
    """Hours left to two decimals (negative when past): finer than the tool's one decimal, so a
    crossing shows up within a minute rather than within six."""
    return round((parse_iso(due_text) - now).total_seconds() / 3600, 2)


def open_clocks(data: dict, now) -> list[dict]:
    """Every clock still running, from list_open_deadlines' data, soonest first."""
    clocks = []
    for r in data.get("requests", []):
        if not r["acknowledged"]:
            clocks.append({"key": f"{r['number']} acknowledge", "item": r["number"], "clock": f"acknowledge the {r['type']} request",
                           "due": r["acknowledge_by"]})
        clocks.append({"key": f"{r['number']} target", "item": r["number"], "clock": f"answer the {r['type']} request (30-day target)",
                       "due": r["target"]})
    for i in data.get("incidents", []):
        for k in i["clocks"]:
            if k["hours_left"] is not None:  # None: already done
                clocks.append({"key": f"{i['number']} {k['clock']}", "item": i["number"], "clock": k["clock"], "due": k["due"]})
    for c in clocks:
        c["hours_left"] = _hours(now, c["due"])
    return sorted(clocks, key=lambda c: c["hours_left"])


def describe(c: dict) -> str:
    left = f"{c['hours_left']:.2f} hours left" if c["hours_left"] >= 0 else f"{-c['hours_left']:.2f} hours overdue"
    return f"{c['item']}: {c['clock']}, due {ist_text(parse_iso(c['due']))} ({left})"


class DeadlineWatch:
    """Remembers which clocks were already below the line, so each crossing alerts once."""

    def __init__(self, threshold_hours: float):
        if not isinstance(threshold_hours, (int, float)) or isinstance(threshold_hours, bool) or not 0 < threshold_hours <= 24 * 60:
            raise ValueError("The alert line must be a number of hours above 0, e.g. 1.5.")
        self.threshold = float(threshold_hours)
        self.below: set[str] | None = None  # None until the first check
        self.checks = 0

    def check(self, env) -> dict:
        """One check: reads the clinic, never calls the LLM. Returns what the panel and the CLI show."""
        now = env.now()
        result = run_tool("list_open_deadlines", {"kind": "both"}, env)
        self.checks += 1
        base = {"checked_at": to_ist(now), "check": self.checks, "threshold_hours": self.threshold}
        if not result["ok"]:
            return {**base, "ok": False, "error": result["error"]}
        clocks = open_clocks(result["data"], now)
        below_now = [c for c in clocks if c["hours_left"] <= self.threshold]
        first = self.below is None
        crossed = [] if first else [c for c in below_now if c["key"] not in self.below]
        self.below = {c["key"] for c in below_now}
        running = [c for c in clocks if c["hours_left"] > 0]
        return {**base, "ok": True, "clocks": len(clocks), "overdue": len(clocks) - len(running),
                "next": running[0] if running else None,
                "already_below": below_now if first else [], "crossed": crossed,
                "question": alert_question(crossed, self.threshold) if crossed else None}


def alert_question(crossed: list[dict], threshold: float) -> str:
    """What the agent is asked when clocks cross the line."""
    which = "; ".join(describe(c) for c in crossed)
    return (f"Deadline watch alert: {'a clock has' if len(crossed) == 1 else f'{len(crossed)} clocks have'} just gone below "
            f"{threshold:g} hours left. {which}. What must we do now, and by when?")


def summary(r: dict) -> str:
    """One line for a check, e.g. for the CLI and the log."""
    if not r["ok"]:
        return f"check {r['check']} at {r['checked_at'][11:19]}: {r['error']}"
    nxt = describe(r["next"]) if r["next"] else "none still running"
    text = (f"check {r['check']} at {r['checked_at'][11:19]} IST: {r['clocks']} open clocks ({r['overdue']} overdue), "
            f"alert line {r['threshold_hours']:g} h. Next deadline: {nxt}.")
    if r["already_below"]:
        text += " Already below the line when the watch started (no alert): " + "; ".join(describe(c) for c in r["already_below"]) + "."
    if r["crossed"]:
        text += " CROSSED: " + "; ".join(describe(c) for c in r["crossed"]) + "."
    return text
