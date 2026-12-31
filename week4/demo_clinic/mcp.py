"""The demo clinic's /mcp: a stand-in for the clinic app's own MCP server, with the same eight tools and fictional data.

Written out by hand, so it also shows how little MCP over HTTP is: one JSON-RPC message in, one out, nothing remembered in
between. The real one is in the clinic app (Go, dataprotection-onprem) and checks more: who made the token, which tools it has, how
often it is used, and it records every call. This one knows a single token, which is no secret.
"""

from __future__ import annotations

import json
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Callable

from clinic_agent.rules import to_ist
from clinic_agent.tools import TOOLS, run_tool
from clinic_agent.tools.clinic import clinic_json

DEMO_TOKEN = "cmt_DEMO_fictional_data_only"
HOUR, DAY = timedelta(hours=1), timedelta(days=1)

NEXT_ACTIONS = {
    "name": "get_next_actions",
    "description": "Reads from the clinic app what the clinic should fix first: one ordered list from incident reports, privacy requests, devices, vendors, training, the security checklist "
                   "and backups, each with why, how, and by when. The clinic app decides the order by fixed rules: keep it. Use it first for broad questions, such as what to do next, what is "
                   "urgent or what is overdue. An empty list means only that these checks found nothing, not that the clinic is safe or compliant.",
    "parameters": {"type": "object", "required": ["level"], "properties": {"level": {"type": "string", "enum": ["now", "this_week", "all"], "description":
                   "now: only what is needed now. this_week: that and what is needed this week. all: that and what is needed this month."}}},
}
BACKUPS = {
    "name": "get_backup_status",
    "description": "Reads from the clinic app whether the clinic's backups are in order: what is wrong and how to put it right, when the last good backup was made, and when a trial restore was "
                   "last confirmed. Use it for any question about backups, or whether the clinic could get its records back.",
    "parameters": {"type": "object", "properties": {}},
}
# The clinic app does not offer this one over MCP: requests and incidents wait for a privacy review.
SHARED = [t for t in TOOLS if t["name"] in ("get_device_inventory", "get_security_checklist", "get_readiness_gaps", "get_vendor_status", "get_notice_status", "get_training_status")]
OFFERED = {t["name"]: t for t in [NEXT_ACTIONS, BACKUPS, *SHARED]}
# What the real clinic app says about its answers: a copy of internal/mcpserver/testdata/output_schemas.json there.
RESULTS = json.loads((Path(__file__).parent / "output_schemas.json").read_text(encoding="utf-8"))


def _next_actions(started, level: str) -> dict:
    act = lambda level, what, why, steps, page, due=None, overdue=False, who=None, rule=None: {k: v for k, v in {  # noqa: E731
        "level": level, "what": what, "why": why, "steps": steps, "who": who, "due": to_ist(due) if due else None, "overdue": overdue or None, "rule": rule,
        "page_in_the_clinic_app": page}.items() if v is not None}
    actions = [
        act("now", "Send 1 incident report to CERT-In", "A cyber incident must be reported within 6 hours of noticing it.",
            ["Open the incident and check the facts", "Send the report form to CERT-In", "Write the time you sent it in the incident"], "Incidents", started + 1.5 * HOUR, rule="CERT-In directions, 2022"),
        act("now", "Update Fortinet FortiGate (FortiOS) on FW-01", "Attackers use a weakness in version 7.0.13 for ransomware, and the firewall is reached from the internet.",
            ["Make a copy of the firewall's settings", "Install version 7.0.14 or later, outside opening hours", "Write the new version in the inventory"], "Governance, Devices", who="Ravi Kumar", rule="Rule 6"),
        act("now", "Make a backup: the last good one is 9 days old", "If the computer fails today, nine days of records are gone.",
            ["Connect the backup disk", "Press Back up now", "Unplug the disk and keep it somewhere else"], "Governance, Backups", overdue=True, rule="Rule 6"),
        act("this_week", "Get a signed agreement from Sunrise Diagnostics Lab", "It gets patient data without a signed agreement, a security clause or a 24-hour breach notice.",
            ["Send the agreement from the Vendors page", "Ask for the three missing clauses", "File the signed copy"], "Vendors", started + 5 * DAY, rule="Rule 6"),
        act("this_week", "Finish 3 overdue training modules", "People who don't know the rules make the most common mistakes.", ["Open Training", "Give each person 20 minutes this week"],
            "Governance, Training", started - 20 * DAY, True),
        act("this_month", "Encrypt the laptops", "A lost laptop with patient data on it is a breach.", ["Turn on BitLocker or FileVault", "Keep the recovery keys in the safe"],
            "Governance, Security checklist", started + 25 * DAY, rule="Rule 6"),
        act("this_month", "Finish the privacy notice in Marathi", "Patients must be able to read the notice in their language.", ["Translate the 14 draft texts", "Publish the notice again"],
            "Governance", rule="Rule 3"),
    ]
    counts = {k: sum(a["level"] == k for a in actions) for k in ("now", "this_week", "this_month")}
    show = {"now": ("now",), "this_week": ("now", "this_week"), "all": tuple(counts)}[level]
    shown = [a for a in actions if a["level"] in show]
    notes = ["Which incidents and privacy requests these are is never shared with an AI program. The clinic app shows it."]
    if len(shown) < len(actions):
        notes.append("Less urgent actions were left out: counts has how many. Ask for level all to see them.")
    return {"checked_at": to_ist(started), "total": len(actions), "counts": counts, "actions": shown, "notes": notes, "could_not_be_checked": [],
            "checked": ["Incidents", "Privacy requests", "Devices", "Vendors", "Training", "Security checklist", "Backups"]}


def _backups(started) -> dict:
    return {"state": "act_now", "what_to_do": "act now: the clinic may not be able to get its records back", "last_good_backup": to_ist(started - 9 * DAY), "last_good_backup_hours_ago": 216,
            "on_the_same_disk_as_the_app": False, "last_unplugged_copy_confirmed": to_ist(started - 40 * DAY), "last_trial_restore_confirmed": None,
            "problems": [{"problem": "The last good backup is 9 days old", "urgency": "act_now", "why": "If the computer fails today, nine days of records are gone.",
                          "steps": ["Connect the backup disk", "Press Back up now", "Unplug the disk and keep it somewhere else"]},
                         {"problem": "Nobody has tried to restore a backup", "urgency": "act_this_month", "why": "A backup that was never tried may not work.", "steps": ["Restore one on a spare computer"]}],
            "notes": []}


def _training(env, only_overdue: bool) -> dict:
    """Counts only, never who."""
    r = run_tool("get_training_status", {"only_overdue": False}, env)
    if not r["ok"]:
        return r
    staff, roles, modules = r["data"]["staff"], r["data"]["by_role"], {}
    for m in (m for s in staff for m in s["modules"]):
        n = modules.setdefault(m["module"], {"assigned": 0, "completed": 0, "overdue": 0})
        n["assigned"] += 1
        n["completed"] += m["completed"] is not None
        n["overdue"] += m["overdue"]
    if only_overdue:
        roles = {k: n for k, n in roles.items() if n["overdue_modules"] or n["not_acknowledged"]}
        modules = {k: n for k, n in modules.items() if n["overdue"]}
    return {"ok": True, "data": {"staff_checked": len(staff), "staff_with_no_module_assigned": sum(not s["modules"] for s in staff), "by_role": roles, "by_module": modules,
                                 "notes": ["Who it is about is never shared with an AI program."]}}


def _answer(name: str, args: dict, env, started) -> dict:
    """The tool's answer in the agent's shape, {"ok", "data" or "error"}, without what the real MCP server leaves out."""
    if name == "get_next_actions":
        if args.get("level") not in ("now", "this_week", "all"):
            return {"ok": False, "error": "level must be one of: now, this_week, all."}
        return {"ok": True, "data": _next_actions(started, args["level"])}
    if name == "get_backup_status":
        return {"ok": True, "data": _backups(started)}
    r = run_tool(name, args, env)
    if r["ok"] and name == "get_training_status":
        return _training(env, args["only_overdue"])
    if r["ok"] and name == "get_vendor_status":
        r["data"]["offboarded_erasure_not_confirmed"] = sum(bool(v.get("offboardedAt") and v.get("receivesPatientData") and not v.get("erasureConfirmedAt"))
                                                            for v in clinic_json(env, "/api/governance/vendors"))
    if r["ok"] and name == "get_device_inventory":
        for d in r["data"]["devices"]:
            if d["maintained_by_vendor"] is None:   # the clinic app leaves out what it doesn't know
                del d["maintained_by_vendor"]
            if d["name"] == "personal device of a staff member":
                del d["location"], d["looked_after_by"]   # they would say whose phone it is
    return r


def handle(authorization: str, body: bytes, env, started) -> tuple[int, dict | None]:
    """One POST /mcp: (HTTP status, JSON answer or None)."""
    if not secrets.compare_digest(authorization.encode(), f"Bearer {DEMO_TOKEN}".encode()):
        return 401, {"message": "This token is not valid. The demo clinic's is in demo_clinic/mcp.py."}
    try:
        m = json.loads(body)
        method, rid, params = m["method"], m.get("id"), m.get("params") or {}
        if not isinstance(params, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return 400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "This is not a JSON-RPC request."}}
    if rid is None:
        return 202, None   # a notification wants no answer
    known: dict[str, Callable[[], dict]] = {
        "initialize": lambda: {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "demo-clinic", "version": "1"},
                               "instructions": "Fictional facts of a demo clinic. Read-only."},
        "ping": dict,
        "tools/list": lambda: {"tools": [{"name": t["name"], "description": t["description"], "inputSchema": t["parameters"], "outputSchema": RESULTS[t["name"]], "annotations": {"readOnlyHint": True, "destructiveHint": False}}
                                         for t in OFFERED.values()]},
        "tools/call": lambda: _call(params, env, started),
    }
    if method not in known or (method == "tools/call" and params.get("name") not in OFFERED):
        message = f"Unknown method: {method}" if method not in known else "this token doesn't include that tool"
        return 200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601 if method not in known else -32602, "message": message}}
    return 200, {"jsonrpc": "2.0", "id": rid, "result": known[method]()}


def _call(params: dict, env, started) -> dict:
    args = params.get("arguments") or {}
    r = _answer(params["name"], args, env, started) if isinstance(args, dict) else {"ok": False, "error": "arguments must be an object."}
    if not r["ok"]:
        return {"content": [{"type": "text", "text": r["error"]}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(r["data"], ensure_ascii=False)}], "structuredContent": r["data"], "isError": False}
