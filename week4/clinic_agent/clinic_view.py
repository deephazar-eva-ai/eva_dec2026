"""What the dashboard's Clinic tab shows, read from the clinic app's MCP server.

The dashboard belongs to the patch desk, which must not get the clinic app's token. So its data has an empty place, "clinic", and
this module, in the agent, fills it on the way to the page. No LLM is involved, and nothing here goes to one.
"""

from __future__ import annotations

import re
import textwrap
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable

from .rules import IST

KEEP_SECONDS = 20   # every button reloads the page's data; the clinic app allows 60 calls a minute and records each one
LEVELS = {"now": ("Now", "critical"), "this_week": ("This week", "high"), "this_month": ("This month", "medium")}
HOW = ("The agent has no token for the clinic app. The clinic's owner makes one there, under Governance, AI programs; it goes into week4/.env "
       "as CLINIC_MCP_TOKEN. The address in the panel's Settings must be that clinic app.")


def _text(value: Any, most: int = 400) -> str:
    return textwrap.shorten(" ".join(str(value or "").split()), most, placeholder=" …")


def _time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value).astimezone(IST)
    except (TypeError, ValueError):
        return None


def _due_text(at: datetime | None, today: date, overdue: bool) -> str:
    if at is None:
        return "Overdue" if overdue else ""
    due = at.date()
    days = (due - today).days
    when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days" if days > 0 else f"{-days} day{'' if days == -1 else 's'} ago"
    return f"{'Was due' if days < 0 else 'Due'} {due.strftime('%d %b')}, {when}" + (f" at {at.strftime('%H:%M')} IST" if abs(days) < 2 else "")


def _action(a: dict, today: date) -> dict:
    level = a["level"] if a.get("level") in LEVELS else "this_month"
    at = _time(a.get("due"))
    due = at.date() if at else None
    page, steps = _text(a.get("page_in_the_clinic_app"), 80) or "Clinic app", [_text(s) for s in a.get("steps") or []]
    what = _text(a["what"], 120)
    return {
        "level": level, "level_text": LEVELS[level][0], "what": what, "why": _text(a.get("why")), "points": [_text(p) for p in a.get("points") or []], "steps": steps,
        "due_text": _due_text(at, today, bool(a.get("overdue"))), "overdue": bool(a.get("overdue")), "page": page, "rule": _text(a.get("rule"), 60), "who": _text(a.get("who"), 60),
        # What "Create a task" sends. The register refuses a date in the past; without one it takes a date that fits the priority.
        "new_task": {"title": what, "software": page, "priority": LEVELS[level][1], "owner": _text(a.get("who"), 60),
                     "due_date": due.isoformat() if due and today <= due <= today + timedelta(days=700) else None,
                     "cve_ids": [], "note": _text(" ".join([str(a.get("why") or ""), "; ".join(steps)]), 480)},
    }


def _updates(inventory: dict) -> list[dict]:
    """One line per program and version to move to, with every device that needs it: the register wants one task per program."""
    rows: dict[tuple, dict] = {}
    for d in inventory.get("devices") or []:
        for s in d.get("software") or []:
            weak = [s[k] for k in ("affected", "possibly_affected") if isinstance(s.get(k), dict)]
            if not weak and not s.get("update_to_at_least") and not s.get("support_ended_on"):
                continue
            to = _text(s.get("update_to_at_least"), 40)
            r = rows.setdefault((s["name"], to), {"software": _text(s["name"], 80), "to": to, "sure": False, "ransomware": False, "ended": _text(s.get("support_ended_on"), 20),
                                                  "devices": [], "versions": [], "cves": [], "people": []})
            r["devices"].append(d["device"])
            r["versions"].append(_text(s.get("version"), 40) or "not known")
            r["people"].append(d.get("looked_after_by") or "")
            r["sure"] = r["sure"] or "affected" in s
            r["ransomware"] = r["ransomware"] or any(w.get("used_for_ransomware") for w in weak)
            r["cves"] += [c for w in weak for c in w.get("cves") or [] if c not in r["cves"]]
    out = []
    for r in rows.values():
        people = {"" if p == "nobody assigned" else p for p in r["people"]}
        owner = people.pop() if len(people) == 1 else ""
        where = ", ".join(r["devices"][:4]) + (f" and {len(r['devices']) - 4} more" if len(r["devices"]) > 4 else "")
        state = "Attackers use a weakness in this version" if r["sure"] else "Support has ended" if r["ended"] else "Find out the version" if r["cves"] else "Update"
        out.append({
            "software": r["software"], "where": where, "versions": ", ".join(dict.fromkeys(r["versions"])), "to": r["to"], "state": state, "sure": r["sure"], "ransomware": r["ransomware"],
            "cves": r["cves"][:20], "tags": r["devices"], "owner": owner or "Nobody",
            "new_task": {"title": _text(f"Update {r['software']} on {where}" + (f" to {r['to']} or later" if r["to"] else ""), 120), "software": r["software"],
                         "priority": "critical" if r["sure"] and r["ransomware"] else "high" if r["sure"] else "medium", "owner": _text(owner, 60), "cve_ids": r["cves"][:20],
                         "note": _text(f"Version now: {', '.join(dict.fromkeys(r['versions']))}. From the clinic app's inventory.", 480)},
        })
    return sorted(out, key=lambda r: (not (r["sure"] and r["ransomware"]), not r["sure"], r["software"]))


class ClinicView:
    """fill(d) puts the clinic app's answers into the dashboard's data. `clinic` gives the ClinicMcp of this moment, or None."""

    def __init__(self, clinic: Callable[[], Any], *, now: Callable[[], datetime] = lambda: datetime.now(IST)):
        self.clinic, self.now = clinic, now
        self._lock = threading.Lock()
        self._kept: tuple[Any, float, dict] | None = None

    def fill(self, d: dict) -> None:
        source = self.clinic()
        if source is None:
            d["clinic"] = {"connected": False, "problem": HOW}
            return
        with self._lock:
            if not self._kept or self._kept[0] is not source or time.monotonic() - self._kept[1] > KEEP_SECONDS:
                self._kept = (source, time.monotonic(), self._read(source))
            view = self._kept[2]
        d["clinic"] = self._with_tasks(view, d.get("tasks") or [])

    def _read(self, source) -> dict:
        today, view = self.now().date(), {"connected": True, "problem": "", "checked": self.now().strftime("%d %b %Y, %H:%M"), "now": 0, "week": 0, "month": 0, "actions": [],
                                          "updates": [], "devices_checked": 0, "backup": "", "backup_ok": False, "notes": []}
        problems = []
        for tool, args, use in (("get_next_actions", {"level": "all"}, self._use_actions), ("get_device_inventory", {"only_problems": True}, self._use_devices),
                                ("get_backup_status", {}, self._use_backup)):
            r = source.ask(tool, args)
            if r["ok"]:
                try:
                    use(view, r["data"], today)
                except (KeyError, TypeError, ValueError, AttributeError):
                    problems.append(f"The clinic app's answer to {tool} was not understood.")
            elif source.tools and tool not in source.for_model():
                view["notes"].append(f"{tool} is not included in the agent's token, so it is not shown.")
            else:
                # Written for the LLM: the person needs the first part only.
                problems.append(r["error"].split(" Tell the user")[0])
                break   # the other tools would only fail in the same way, after the same wait
        view["problem"] = " ".join(problems)
        # "Update FortiOS on FW-01" is in both lists. Both buttons must make the same task, or the work is in the register twice.
        for a in view["actions"]:
            words = a["what"].casefold()
            for u in view["updates"]:
                if u["software"].casefold() in words and any(re.search(rf"(?<!\w){re.escape(tag.casefold())}(?!\w)", words) for tag in u["tags"]):
                    a["new_task"] = {"due_date": a["new_task"]["due_date"], **u["new_task"]}
                    break
        return view

    @staticmethod
    def _use_actions(view, data, today) -> None:
        view["actions"] = [_action(a, today) for a in data["actions"]]
        counts = data.get("counts") or {}
        view.update(now=int(counts.get("now", 0)), week=int(counts.get("this_week", 0)), month=int(counts.get("this_month", 0)))
        if data.get("could_not_be_checked"):
            view["notes"].append("Could not be checked: " + ", ".join(map(str, data["could_not_be_checked"])) + ".")

    @staticmethod
    def _use_devices(view, data, today) -> None:
        view["updates"], view["devices_checked"] = _updates(data), int(data.get("devices_checked") or 0)
        view["notes"] += [_text(n) for n in data.get("notes") or []]

    @staticmethod
    def _use_backup(view, data, today) -> None:
        problems = data.get("problems") or []
        view["backup_ok"] = not problems
        view["backup"] = _text(problems[0]["problem"]) if problems else "No problem found"

    @staticmethod
    def _with_tasks(view: dict, tasks: list[dict]) -> dict:
        """Which of these already have a task that is not done, by the register's own rule: the same software, and the same title or CVE. Numbers in a
        title are not compared: "9 days old" is "10 days old" tomorrow."""
        todo = [t for t in tasks if t.get("status") != "done"]

        def same(a: str, b: str) -> bool:
            return re.sub(r"\d+", "#", a.casefold()) == re.sub(r"\d+", "#", b.casefold())

        def saved(new: dict) -> str:
            for t in todo:
                if t["software"].casefold() == new["software"].casefold() and (same(t["title"], new["title"])
                                                                               or set(new.get("cve_ids") or []) & set(t["cve_text"].split(", "))):
                    return t["id"]
            return ""

        return {**view, **{k: [{**x, "task": saved(x["new_task"])} for x in view[k]] for k in ("actions", "updates")}}
