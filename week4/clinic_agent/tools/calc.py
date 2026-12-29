"""The pure tools: no network. Each gives a calculation or a legal fact the LLM would otherwise guess."""

from __future__ import annotations

import re

from ..rules import add_working_days, case_deadlines, hours_between, incident_deadlines, ist_text, parse_iso, to_ist
from . import ToolError, ok, tool

# ---- deadline_calculator -----------------------------------------------------------------

RULE_LABEL = {
    "cert_in_6h": "Report to CERT-In (6 hours)",
    "board_initial_24h": "Tell the Board and affected patients (target 24 hours)",
    "board_report_72h": "Detailed report to the Board (72 hours)",
    "rights_ack_2_working_days": "Acknowledge the privacy request (2 working days)",
    "rights_target_30_days": "Answer the privacy request",
}

_ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)$")


@tool(
    "deadline_calculator",
    "Calculates a DPDP legal deadline exactly, in India Standard Time, and the hours left from now. Use it for "
    "every deadline: never work one out yourself. Rules: cert_in_6h (report a cyber incident to CERT-In, 6 hours "
    "from when the clinic became aware), board_initial_24h (tell the Data Protection Board and affected patients, "
    "target 24 hours), board_report_72h (detailed report to the Board, 72 hours), rights_ack_2_working_days "
    "(acknowledge a privacy request in 2 working days; Sundays skipped), rights_target_30_days (answer a privacy "
    "request; 30 days, or the clinic's published period if shorter).",
    {
        "type": "object",
        "properties": {
            "rule": {"type": "string", "enum": list(RULE_LABEL), "description": "Which deadline to calculate."},
            "start": {
                "type": "string",
                "description": "When the clock started (the clinic became aware of the incident, or the request arrived), as an ISO 8601 date-time with an offset, e.g. 2026-12-19T09:40:00+05:30.",
            },
            "response_days": {
                "type": "integer",
                "description": "Only for rights_target_30_days: the clinic's published response period in days (1 to 90). Leave it out to use 30.",
            },
        },
        "required": ["rule", "start"],
    },
)
def deadline_calculator(args, env):
    rule = args.get("rule")
    if rule not in RULE_LABEL:
        raise ToolError(f'Unknown rule "{rule}". Use one of: {", ".join(RULE_LABEL)}.')
    start_text = args.get("start")
    if not isinstance(start_text, str) or not _ISO.match(start_text):
        raise ToolError("start must be an ISO 8601 date-time with an offset, e.g. 2026-12-19T09:40:00+05:30 (use +05:30 for Indian time).")
    try:
        start = parse_iso(start_text)
    except ValueError:
        raise ToolError(f'start "{start_text}" is not a real date and time. Check the day and month.') from None
    days = 30
    if args.get("response_days") is not None:
        if rule != "rights_target_30_days":
            raise ToolError("response_days is only for rights_target_30_days. Leave it out for this rule.")
        rd = args["response_days"]
        # Gemini can send whole numbers as 15.0.
        if isinstance(rd, float) and rd.is_integer():
            rd = int(rd)
        if isinstance(rd, bool) or not isinstance(rd, int) or not 1 <= rd <= 90:
            raise ToolError("response_days must be a whole number of days from 1 to 90.")
        days = rd
    inc = incident_deadlines(start)
    due = {
        "cert_in_6h": lambda: inc["cert_in_due"],
        "board_initial_24h": lambda: inc["board_initial_due"],
        "board_report_72h": lambda: inc["board_report_due"],
        "rights_ack_2_working_days": lambda: add_working_days(start, 2),
        "rights_target_30_days": lambda: case_deadlines(start, days)["target_at"],
    }[rule]()
    now = env.now()
    left = hours_between(now, due)
    data = {
        "rule": rule,
        "label": RULE_LABEL[rule],
        "start": to_ist(start),
        "due": to_ist(due),
        "due_text": ist_text(due),
        "now": to_ist(now),
        "hours_left": left,
        "overdue": left < 0,
    }
    if rule == "rights_ack_2_working_days":
        data["note"] = (
            "Working days are Monday to Saturday: Sundays are skipped. Public holidays are not skipped "
            "(they count as working days), so check the calendar if one falls in between."
        )
    return ok(data)


# ---- breach_applicability ----------------------------------------------------------------

@tool(
    "breach_applicability",
    "Works out which breach clocks apply to an incident, using the same rule as the clinic app: CERT-In if it is "
    "a cyber incident; the Data Protection Board and the affected patients if personal data is affected or it is "
    "not yet known. Call it for any incident before deadline_calculator; it says which deadline_calculator rules "
    "to use next.",
    {
        "type": "object",
        "properties": {
            "is_cyber": {"type": "boolean", "description": "true if it is a cyber security incident (ransomware, hacking, a stolen or lost device, a phishing compromise, a suspicious login); false for a purely physical or human slip such as a letter or report sent to the wrong person."},
            "personal_data": {"type": "string", "enum": ["yes", "no", "unknown"], "description": "Whether patients' personal data is affected: yes, no, or unknown if the clinic doesn't know yet."},
            "children_affected": {"type": "boolean", "description": "Optional: true if any affected patients are children (under 18)."},
        },
        "required": ["is_cyber", "personal_data"],
    },
)
def breach_applicability(args, env):
    is_cyber = args.get("is_cyber")
    personal = args.get("personal_data")
    children = args.get("children_affected")
    if not isinstance(is_cyber, bool):
        raise ToolError("is_cyber must be true or false: true for ransomware, hacking, a lost or stolen device or a suspicious login; false for a purely physical or human slip.")
    if personal not in ("yes", "no", "unknown"):
        raise ToolError("personal_data must be yes, no or unknown: if the clinic doesn't know yet, use unknown (the Board clocks then apply).")
    if children is not None and not isinstance(children, bool):
        raise ToolError("children_affected must be true or false, or left out.")
    board = personal != "no"
    clocks = [
        {
            "clock": "Report to CERT-In",
            "applies": is_cyber,
            "why": "CERT-In's Directions of 28 April 2022: cyber incidents must be reported within 6 hours of noticing them."
            if is_cyber else "Not a cyber incident, so CERT-In's 6-hour reporting does not apply.",
            "next": {"tool": "deadline_calculator", "rule": "cert_in_6h"} if is_cyber else None,
        },
        {
            "clock": "Tell the Data Protection Board and each affected patient",
            "applies": board,
            "why": ("DPDP Rule 7(1): a personal data breach must be intimated to the Board and to each affected patient without delay (the clinic's target is 24 hours)."
                    + (" Personal data may be affected: until the clinic knows, treat it as a personal data breach. The clock runs from when the clinic became aware, not from when it is confirmed." if personal == "unknown" else ""))
            if board else "No personal data is affected, so there is no personal data breach to intimate.",
            "next": {"tool": "deadline_calculator", "rule": "board_initial_24h"} if board else None,
        },
        {
            "clock": "Detailed report to the Board",
            "applies": board,
            "why": "DPDP Rule 7(2): a detailed report to the Board within 72 hours of becoming aware (what happened, the likely impact, the remedial steps)."
            if board else "No personal data breach, so no report to the Board is due.",
            "next": {"tool": "deadline_calculator", "rule": "board_report_72h"} if board else None,
        },
    ]
    notes = []
    if children and board:
        notes.append("Affected patients include children: send their intimation to the parent or lawful guardian.")
    if not is_cyber and not board:
        notes.append("No legal clock applies. Still record the incident in the clinic app and the steps taken.")
    return ok({
        "applies": [c["clock"] for c in clocks if c["applies"]],
        "clocks": clocks,
        "next_calls": [c["next"] for c in clocks if c["next"]],
        **({"notes": notes} if notes else {}),
    })


# ---- dpdp_penalty_lookup -----------------------------------------------------------------

# The Schedule to the Digital Personal Data Protection Act, 2023 (section 33).
PENALTIES = {
    "security_safeguards": (1, "Section 8(5)", "Failing to take reasonable security safeguards to prevent a personal data breach", 250_00_00_000, "up to ₹250 crore"),
    "breach_notification": (2, "Section 8(6)", "Failing to tell the Board or the affected Data Principals about a personal data breach", 200_00_00_000, "up to ₹200 crore"),
    "children": (3, "Section 9", "Breaking the additional obligations for children's personal data", 200_00_00_000, "up to ₹200 crore"),
    "significant_data_fiduciary": (4, "Section 10", "Breaking the additional obligations of a Significant Data Fiduciary", 150_00_00_000, "up to ₹150 crore"),
    "data_principal_duties": (5, "Section 15", "A Data Principal breaking their own duties (for example, a false complaint)", 10_000, "up to ₹10,000"),
    "voluntary_undertaking": (6, "Section 32", "Breaking a voluntary undertaking accepted by the Board", None, "up to the penalty for the breach the undertaking was about"),
    "other": (7, "Any other provision", "Breaking any other provision of the Act or the Rules (for example notice, consent, rights requests or retention)", 50_00_00_000, "up to ₹50 crore"),
}

_RULE_TO_OBLIGATION = "Rule 6 → security_safeguards; Rule 7 → breach_notification; Rules 10–12 → children; Rule 13 → significant_data_fiduciary; Rules 3, 8, 9 and 14 → other"


@tool(
    "dpdp_penalty_lookup",
    "Looks up the maximum penalty in the DPDP Act's Schedule for a kind of breach, so no amount is ever guessed. "
    "Use it whenever the user asks how serious a gap is or what a penalty could be. Map a Rule first: "
    + _RULE_TO_OBLIGATION + ".",
    {
        "type": "object",
        "properties": {
            "obligation": {"type": "string", "enum": list(PENALTIES), "description": "Which obligation was broken. " + _RULE_TO_OBLIGATION + "."},
        },
        "required": ["obligation"],
    },
)
def dpdp_penalty_lookup(args, env):
    key = args.get("obligation")
    if key not in PENALTIES:
        raise ToolError(f'Unknown obligation "{key}". Use one of: {", ".join(PENALTIES)}. Map a Rule to an obligation first: {_RULE_TO_OBLIGATION}.')
    item, section, what, cap, cap_text = PENALTIES[key]
    return ok({
        "obligation": key,
        "schedule_item": item,
        "section": section,
        "breach": what,
        "maximum_penalty": cap_text,
        "maximum_penalty_rupees": cap,
        "note": "This is the maximum. The Board sets the amount case by case (section 33(2)): the nature, gravity and "
                "duration of the breach, the harm, whether it was repeated, and what the clinic did to limit it.",
        "source": "Digital Personal Data Protection Act, 2023, the Schedule (section 33).",
    })
